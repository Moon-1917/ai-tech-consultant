"""CPU-only pixel inference, isolated from the API process. Never fetch weights."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from pydantic import BaseModel, Field, ConfigDict

MODEL = "SmolVLM-500M-Instruct-Q8_0.gguf"
WEIGHTS = {
    MODEL: "9d4612de6a42214499e301494a3ecc2be0abdd9de44e663bda63f1152fad1bf4",
    "mmproj-" + MODEL: "d1eb8b6b23979205fdf63703ed10f788131a3f812c7b1f72e0119d5d81295150",
}
PROMPT = ("Look at this software screenshot. Describe the layout in one short sentence. "
          "Read its main heading and some clearly legible field labels. "
          "Do not infer actions or values that are not visible.")


class Visual(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    model: str = Field(min_length=1, max_length=140)
    description: str = Field(min_length=5, max_length=1200)
    visible_text: str = Field(min_length=3, max_length=24000)
    buttons: list[str] = []
    menus: list[str] = []
    settings: list[str] = []
    fields: list[str] = []
    errors: list[str] = []
    observations: list[str] = []
    uncertainty: list[str] = []
    # Raw caption is for review only. Never feed it to the answer model or the search index.
    unverified_caption: str = Field(default="", max_length=2000)


class VisionFailure(Exception):
    """A safe error code, without shell output, paths or signed URLs."""


def run(command, timeout, **extra):
    # Do not hand server API keys to either child process.
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"WINDIR", "SYSTEMROOT", "PATH", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMFILES"}}
    try:
        result = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL,
                                env={**env, **extra}, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise VisionFailure("INFERENCE_TIMEOUT") from None
    except OSError:
        raise VisionFailure("RUNTIME_UNAVAILABLE") from None
    if result.returncode:
        err = result.stderr.lower()
        if b"out of memory" in err or b"cuda" in err or b"allocation failed" in err:
            raise VisionFailure("INSUFFICIENT_MEMORY")
        raise VisionFailure("DECODE_OR_MODEL_FAILED")
    return result.stdout.decode("utf-8-sig", errors="replace").strip()


def caption(path, timeout):
    base = Path(os.getenv("KB_VISION_HOME", Path.home() / ".businesslabs" / "vision"))
    for name, checksum in WEIGHTS.items():
        if not (base / name).is_file():
            raise VisionFailure("WEIGHTS_UNAVAILABLE")
        with (base / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != checksum:
                raise VisionFailure("MODEL_CHECKSUM_FAILED")
    text = run([str(base / "bin/llama-mtmd-cli.exe"), "--offline", "-m", str(base / MODEL),
                "--mmproj", str(base / ("mmproj-" + MODEL)), "--image", str(path), "-p", PROMPT,
                "-ngl", "0", "--no-mmproj-offload", "-t", "5", "-c", "4096", "-n", "95", "--temp", "0"],
               timeout)
    if len(text) < 5 or len(text) > 2000:
        raise VisionFailure("CAPTION_UNAVAILABLE")
    return text


def analyze(data: bytes, mime: str, provider: str, timeout: float) -> dict:
    """Only pixel bytes enter these workers. Use WinRT decoding before native inference."""
    extension = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(mime)
    if not extension or provider not in ("windows-ocr", "smolvlm"):
        raise VisionFailure("UNSUPPORTED_FORMAT_OR_PROVIDER")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / ("pixels" + extension)
        path.write_bytes(data)
        raw = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                   str(Path(__file__).with_name("read_screen.ps1"))], min(30, timeout), KB_IMAGE_PATH=str(path))
        ocr = json.loads(raw)
        lines = []
        for row in sorted(ocr["lines"], key=lambda r: (r["y"] // 8, r["x"])):
            text = row["text"].strip(" \t•|")
            if len(text) < 3 or not re.search(r"[a-z]{2}", text, re.I):
                continue
            if re.search(r"@|https?://|[A-Za-z0-9_-]{28,}", text):
                continue
            lines.append(text)
        if not lines:
            raise VisionFailure("NO_READABLE_TEXT")
        model = "Windows.Media.Ocr/" + ocr["language"]
        answer = ""
        if provider == "smolvlm":
            answer = caption(path, timeout)
            model = MODEL + " + " + model
        return Visual(
            model=model,
            description="Visible text, in screen order: " + " · ".join(lines[:6])[:650],
            visible_text="\n".join(lines)[:24000],
            observations=[f'{ocr["width"]} × {ocr["height"]} pixels, {len(lines)} recognized text regions'],
            uncertainty=["Small text and control states need visual confirmation."],
            unverified_caption=answer,
        ).model_dump()
