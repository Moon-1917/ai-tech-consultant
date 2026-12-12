"""Run a resumable sync from this service directory, with the repo on PYTHONPATH."""
import argparse
import asyncio
import json

import httpx

from crawler import synchronize
from store import initialize


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="Maximum due articles this run")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    initialize()
    async with httpx.AsyncClient(timeout=20) as client:
        result = await synchronize(args.limit, client=client)
    print(json.dumps(result))
    # A bounded pilot can be successful while more URLs remain queued.
    return 0 if result["state"] in ("complete", "partial") and not result["failed"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

