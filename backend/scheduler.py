"""Decoupled collection scheduler.

Run in its own process:
    python -m backend.scheduler              # poll every INGEST_INTERVAL_SECONDS
    python -m backend.scheduler --once       # one live run, then exit
The web UI never blocks on this loop; it reads the stored alerts.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time

from .config import INGEST_INTERVAL_SECONDS
from .ingest import run_live_ingest
from .normalize import to_iso, utcnow

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)sZ %(levelname)s %(name)s %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger("lattice.scheduler")


async def run_once() -> dict:
    started = time.monotonic()
    summary = await asyncio.to_thread(run_live_ingest)
    log.info(
        "ingest finished in %.1fs: events=%s alerts=%s multi=%s",
        time.monotonic() - started,
        summary["events_24h"],
        summary["alerts"],
        summary["multi_source_alerts"],
    )
    for connector in summary["connectors"]:
        log.info(
            "  %-12s %-7s stored=%s %s",
            connector["source"],
            connector["status"],
            connector["stored"],
            connector["message"][:140],
        )
    return summary


async def loop(interval: int) -> None:
    log.info("scheduler started at %s; interval=%ss", to_iso(utcnow()), interval)
    while True:
        try:
            await run_once()
        except Exception:
            log.exception("scheduled ingest failed; will retry next interval")
        await asyncio.sleep(max(30, interval))


def main() -> None:
    parser = argparse.ArgumentParser(description="LATTICE live collection scheduler")
    parser.add_argument("--once", action="store_true", help="run one collection cycle and exit")
    parser.add_argument(
        "--interval",
        type=int,
        default=INGEST_INTERVAL_SECONDS,
        help="seconds between collection cycles",
    )
    args = parser.parse_args()
    if args.once:
        asyncio.run(run_once())
    else:
        asyncio.run(loop(args.interval))


if __name__ == "__main__":
    main()
