"""Scheduled collection: refresh docs/contests.json from the public contest lists.

Run by the daily GitHub Actions workflow. Only the public catalogue is written;
personal participation data never passes through here.
"""
import argparse
import json
import os
from pathlib import Path
import sys
from .contests import ContestCatalogue, collected_at

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "docs/contests.json"


def run(path=SEED, **options):
    seed = json.loads(path.read_text(encoding="utf-8"))
    board = ContestCatalogue(seed, **options)
    before = collected_at(board.results)
    board.collect()
    snapshot = board.snapshot()
    states = {key: saved.get("state") for key, saved in snapshot["results"].items()}
    for key, state in states.items():
        print(f"{key}: {state} · {len(snapshot['results'][key].get('contests', []))} records", flush=True)
    if not any(state in {"ok", "partial"} for state in states.values()):
        # Keep the last published list rather than a snapshot with nothing new in it.
        print("No source could be collected; the published list is unchanged.", flush=True)
        return 1
    after = collected_at(snapshot["results"])
    if before is not None and (after is None or after <= before):
        print("Collection produced nothing newer; the published list is unchanged.", flush=True)
        return 1
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    print(f"{len(snapshot['view']['contests'])} accepting contests published.", flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=Path, default=SEED)
    sys.exit(run(parser.parse_args().seed))


if __name__ == "__main__":
    main()
