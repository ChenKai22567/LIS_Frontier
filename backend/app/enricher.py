from __future__ import annotations

import argparse
import logging
import time

from app.config import get_settings
from app.logging_config import configure_logging
from app.services.enrichment import run_enrichment_batch

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Enrich LIS Frontier papers")
    parser.add_argument("--once", action="store_true", help="Process one bounded batch")
    parser.add_argument("--drain", action="store_true", help="Exit after the current backlog is complete")
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings)

    while True:
        try:
            processed = run_enrichment_batch(settings)
        except Exception as exc:
            logger.error("Enrichment batch failed error=%s", type(exc).__name__)
            processed = 0
        if args.once or (args.drain and processed == 0):
            return
        time.sleep(1 if processed else settings.enrichment_idle_seconds)


if __name__ == "__main__":
    main()
