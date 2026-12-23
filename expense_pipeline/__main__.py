"""Command line: python -m expense_pipeline"""

import argparse
import logging
import sys
from collections import Counter
from pathlib import Path

from expense_pipeline.config import load_settings
from expense_pipeline.extraction import FactExtractor
from expense_pipeline.gemini import GeminiClient
from expense_pipeline.loader import load_claims, load_policy
from expense_pipeline.pipeline import PipelineError, run, save_results


def main() -> int:
    parser = argparse.ArgumentParser(prog="expense_pipeline", description="Review employee expense claims with AI.")
    parser.add_argument("--data", type=Path, default=Path("data"),
                        help="folder with claims.csv, policy.json and documents/ (default: data)")
    parser.add_argument("--output", type=Path, default=Path("results.csv"), help="default: results.csv")
    parser.add_argument("--no-cache", action="store_true", help="ask the AI again for every document")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    settings = load_settings()
    if not settings.api_key:
        print("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.", file=sys.stderr)
        return 1

    policy = load_policy(args.data / "policy.json")
    client = GeminiClient(settings.api_key, settings.models, settings.requests_per_minute)
    extractor = FactExtractor(client, policy, cache_dir=None if args.no_cache else Path(".cache"))
    try:
        results = run(load_claims(args.data / "claims.csv"), args.data / "documents", policy, extractor)
    except PipelineError as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1

    save_results(results, args.output)
    counts = Counter(result.decision for result in results)
    print(f"Saved {len(results)} results to {args.output}: "
          + ", ".join(f"{count} {decision}" for decision, count in counts.most_common()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
