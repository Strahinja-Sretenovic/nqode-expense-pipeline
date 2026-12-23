"""Compare results.csv with the hand-labelled answers: python -m expense_pipeline.evaluate"""

import csv
import sys
from pathlib import Path

FIELDS = ["category", "amount_eur", "decision"]


def read_rows(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return {row["id"]: row for row in csv.DictReader(file)}


def compare(expected: dict[str, dict[str, str]], actual: dict[str, dict[str, str]]) -> list[str]:
    """Return one line for every value that differs."""
    return [
        f"claim {claim_id}: {field} is {actual.get(claim_id, {}).get(field)}, expected {row[field]}"
        for claim_id, row in expected.items()
        for field in FIELDS
        if actual.get(claim_id, {}).get(field) != row[field]
    ]


def main() -> int:
    results = Path(sys.argv[1] if len(sys.argv) > 1 else "results.csv")
    expected = read_rows(Path("evals/expected.csv"))
    differences = compare(expected, read_rows(results))
    print("\n".join(differences) or f"All {len(expected)} claims match the expected results.")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
