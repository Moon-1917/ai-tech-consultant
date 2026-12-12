"""Run deterministic suites in separate processes so the services keep independent modules."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
PY=ROOT/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
NPM=shutil.which("npm.cmd" if os.name=="nt" else "npm")
if not PY.is_file() or not NPM:
    sys.exit("Run python start.py --setup-only first.")
env={**os.environ,"PYTHONPATH":str(ROOT),"KNOWLEDGE_DAILY_SYNC":"0","KNOWLEDGE_VISION":"0","LLM_PROVIDER":"gemini"}
for key in ("ANTHROPIC_API_KEY","GOOGLE_API_KEY","GEMINI_API_KEY","GEMINI_MODEL","ANTHROPIC_MODEL",
            "KNOWLEDGE_MODEL","MEETING_MODEL","INBOX_MODEL","GOOGLE_GENAI_USE_VERTEXAI"):
    env.pop(key,None)
for folder,command in [
    # The integration suite imports the compiled inbox. Never test a stale dist/.
    (ROOT/"task2-inbox-agent",[NPM,"run","build"]),
    (ROOT,[str(PY),"-m","pytest","-q","tests"]),
    (ROOT/"task1-knowledge-brain",[str(PY),"-m","pytest","-q","tests"]),
    (ROOT/"task2-inbox-agent",[NPM,"test"]),
    (ROOT/"task3-meeting-to-scope",[str(PY),"-m","pytest","-q","tests"]),
    (ROOT/"frontend",[NPM,"run","build"]),
]:
    print(f"Running in {folder.name}",flush=True)
    subprocess.run(command,cwd=folder,env=env,check=True)

