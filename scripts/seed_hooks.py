"""Seed and refresh the hook pattern corpus.

The corpus is what the planner conditions its opening scene on. Without it the
planner improvises the hook, which is the single highest-leverage thing in a
short-form video, so this should be run once at setup and then periodically.

Usage:
    # Seed the curated baseline. No API key needed, safe to re-run (upserts).
    python -m scripts.seed_hooks

    # Additionally mine live long-running ads from Meta's Ad Library.
    # Needs META_ACCESS_TOKEN and an LLM key. See MetaAdLibraryHookSource for
    # what this can and cannot tell you — it yields LONGEVITY, not virality.
    python -m scripts.seed_hooks --meta "car insurance" "home insurance"
"""
import argparse
import asyncio
import logging
import sys

from backend.app.core.database import SessionLocal
from backend.app.models.hook import HookPattern, HookSourceType
from backend.app.providers.curated_hooks import CuratedHookSource
from backend.app.providers.hook_source import HookSourceRequest
from backend.app.services.hook_library import HookLibraryService

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("seed_hooks")


async def main() -> int:
    parser = argparse.ArgumentParser(description="Seed the hook pattern corpus.")
    parser.add_argument(
        "--meta",
        nargs="+",
        metavar="TERM",
        help="Also mine Meta's Ad Library for long-running ads matching these search terms.",
    )
    parser.add_argument("--niche", help="Tag mined patterns with this niche.")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        service = HookLibraryService(db)

        inserted = await service.seed_from_source(CuratedHookSource(), niche=args.niche)
        logger.info(f"curated: +{inserted} new patterns")

        if args.meta:
            from backend.app.api.dependencies import get_llm_provider
            from backend.app.providers.meta_ad_library import MetaAdLibraryHookSource

            source = MetaAdLibraryHookSource(llm=get_llm_provider())
            mined = await source.fetch_patterns(
                HookSourceRequest(search_terms=args.meta, niche=args.niche, limit=50)
            )
            if not mined.patterns:
                logger.warning(
                    "meta: no patterns mined. Either no ads cleared the "
                    "META_MIN_DAYS_RUNNING bar, or META_AD_LIBRARY_COUNTRIES is not "
                    "EU/UK — commercial ads are only returned for EU/UK countries."
                )
            else:
                # seed_from_source re-queries the source, so hand it the already-mined
                # result via a passthrough rather than paying for the API call twice.
                class _Mined(CuratedHookSource):
                    async def fetch_patterns(self, request):
                        return mined

                inserted = await service.seed_from_source(_Mined(), niche=args.niche)
                logger.info(f"meta: +{inserted} new patterns from {len(mined.patterns)} mined")

        total = db.query(HookPattern).count()
        by_source = {
            s.value: db.query(HookPattern).filter_by(source=s).count() for s in HookSourceType
        }
        logger.info(f"corpus now holds {total} patterns: {by_source}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
