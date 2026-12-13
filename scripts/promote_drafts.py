"""Promote reviewed drafts into a task's verified splits (run by the maintainer's choice).

    uv run python scripts/promote_drafts.py encoding-equivalence \
        bench/drafts/encoding-equivalence/drafts.jsonl --review summary.json \
        --verified-by "Samputhy Khim" --verified-at 2026-12-01

`--review` is the summary line a review page produces:
{"keep": [ids], "fix": {id: note}, "drop": [ids]}. Only kept items are promoted. Items
marked "fix" are written, with the note, to bench/drafts/<task>/fix.jsonl for rework;
dropped and unreviewed items stay where they are.

Kept items are split once into dev / public test / held-out (default 20 / 50 / 30,
bench/SCOPE.md), stratified by `item_type`, with a seeded shuffle. They get final IDs
`<task>-NNNN` in shuffled order (so an ID says nothing about type or split), keep their
draft ID as `draft_id`, lose reviewer-only fields (`notes`, `authored_by`) and gain
`verified`, `verified_by` and `verified_at`. Test and held-out files start with the
canary header. If the task already has items, new ones are appended with the same
shares and numbering continues; an item whose draft ID was already promoted is refused.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

SPLITS = ("dev", "test", "heldout")
CANARY_SPLITS = {"test", "heldout"}
DRAFT_ONLY = ("notes", "authored_by", "verified")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [row for row in rows if set(row) != {"canary"}]


def allocate(count: int, shares: dict[str, float]) -> dict[str, int]:
    """Split `count` items by `shares` with the largest-remainder method."""
    exact = {split: count * share for split, share in shares.items()}
    sizes = {split: int(value) for split, value in exact.items()}
    by_remainder = sorted(shares, key=lambda s: (-(exact[s] - sizes[s]), SPLITS.index(s)))
    for split in by_remainder[: count - sum(sizes.values())]:
        sizes[split] += 1
    return sizes


def assign(items: list[dict], shares: dict[str, float], seed: int) -> dict[str, list[dict]]:
    rng = random.Random(seed)
    strata: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        strata[item.get("item_type", "")].append(item)
    out: dict[str, list[dict]] = {split: [] for split in SPLITS}
    for kind in sorted(strata):
        group = sorted(strata[kind], key=lambda item: item["id"])
        rng.shuffle(group)
        start = 0
        for split, size in allocate(len(group), shares).items():
            out[split] += group[start : start + size]
            start += size
    return out


def promote(item: dict, new_id: str, verified_by: str, verified_at: str) -> dict:
    kept = {k: v for k, v in item.items() if k not in (*DRAFT_ONLY, "id")}
    return {
        "id": new_id,
        "draft_id": item["id"],
        **kept,
        "verified": True,
        "verified_by": verified_by,
        "verified_at": verified_at,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("task")
    parser.add_argument("drafts", type=Path)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--verified-by", required=True, help="annotator ID")
    parser.add_argument("--verified-at", required=True, help="ISO date of the review")
    parser.add_argument("--shares", default="0.2,0.5,0.3", help="dev,test,heldout")
    parser.add_argument("--seed", type=int, default=20261123)
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args(argv)
    date.fromisoformat(args.verified_at)
    shares: dict[str, float] = dict(zip(SPLITS, map(float, args.shares.split(",")), strict=True))
    if abs(sum(shares.values()) - 1) > 1e-9:
        parser.error("--shares must add up to 1")
    if not (args.root / "bench" / "tasks" / f"{args.task}.toml").is_file():
        parser.error(f"no task spec bench/tasks/{args.task}.toml")

    review = json.loads(args.review.read_text(encoding="utf-8"))
    drafts = {item["id"]: item for item in read_jsonl(args.drafts)}
    keep = [drafts[i] for i in review.get("keep", []) if i in drafts]
    fixes = [
        {**drafts[i], "fix_note": note} for i, note in review.get("fix", {}).items() if i in drafts
    ]

    folder = args.root / "bench" / "items" / args.task
    existing = {split: read_jsonl(folder / f"{split}.jsonl") for split in SPLITS}
    promoted_before = {
        item["draft_id"] for rows in existing.values() for item in rows if "draft_id" in item
    }
    repeated = sorted(item["id"] for item in keep if item["id"] in promoted_before)
    if repeated:
        print(f"already promoted: {', '.join(repeated)}", file=sys.stderr)
        return 1
    numbers = [int(item["id"].rsplit("-", 1)[1]) for rows in existing.values() for item in rows]
    next_number = max(numbers, default=0) + 1

    assigned = assign(keep, shares, args.seed)
    order = [(split, item) for split in SPLITS for item in assigned[split]]
    random.Random(args.seed + 1).shuffle(order)
    canary = (args.root / "bench" / "CANARY").read_text(encoding="utf-8").strip()
    for offset, (split, item) in enumerate(order):
        new_id = f"{args.task}-{next_number + offset:04d}"
        existing[split].append(promote(item, new_id, args.verified_by, args.verified_at))
    folder.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        rows = existing[split]
        if not rows and not (folder / f"{split}.jsonl").exists():
            continue
        header = [{"canary": canary}] if split in CANARY_SPLITS else []
        (folder / f"{split}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [*header, *rows]),
            encoding="utf-8",
        )
    if fixes:
        fix_path = args.drafts.parent / "fix.jsonl"
        fix_path.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in fixes), encoding="utf-8"
        )
        print(f"{len(fixes)} items to fix written to {fix_path}")
    sizes = {split: len(assigned[split]) for split in SPLITS}
    print(f"promoted {len(keep)} of {len(drafts)} drafts to {folder}: {sizes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
