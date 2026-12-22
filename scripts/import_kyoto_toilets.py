"""Explicitly convert a downloaded official workbook to a validated snapshot."""

import argparse
import json
from datetime import date, datetime
from pathlib import Path

from kyoshift.adapters.kyoto_toilets import parse_workbook


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--updated-on", type=date.fromisoformat, required=True)
    parser.add_argument("--retrieved-at", type=datetime.fromisoformat)
    args = parser.parse_args()
    snapshot = parse_workbook(
        args.workbook.read_bytes(),
        retrieved_at=args.retrieved_at,
        updated_on=args.updated_on,
    )
    payload = json.dumps(snapshot.model_dump(mode="json"), indent=4, ensure_ascii=False)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(payload + "\n", encoding="utf-8")
    print(f"Imported {len(snapshot.facilities)} facilities")


if __name__ == "__main__":
    main()
