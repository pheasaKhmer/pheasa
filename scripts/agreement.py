"""Report inter-annotator agreement for one benchmark task from second-review files.

Reviewers re-check a sample of promoted items (bench/SCOPE.md, "Reviewer protocol") and
each returns a JSONL file with one line per item they checked:

    {"id": "<task>-0007", "reviewer": "R2", "answer": "...", "valid": true}

`answer` is the reviewer's own answer, given without seeing the reference (for
word-segmentation, their own segmentation of the sentence). `valid` is their judgment
that the item is sound: one clearly correct answer for choice tasks, a correct reference
for exact tasks.

The maintainer's reference counts as one more annotator for `answer`, named by the
item's `verified_by`. A reviewer answer that the task's scorer accepts against any of
the item's references agrees with the maintainer; any other answer is compared in its
canonical form (pheasa.bench.metrics.canonical), so encoding variants of one answer
agree. `valid` is compared among reviewers only, since the maintainer approved every
promoted item.

Run this before adjudication: agreement is reported on the judgments as given.

    uv run python scripts/agreement.py numbers-and-dates reviews/r2.jsonl reviews/r3.jsonl
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Hashable
from pathlib import Path

from pheasa.bench.agreement import (
    cohen_kappa,
    krippendorff_alpha,
    pairwise_boundary_f1,
    percent_agreement,
)
from pheasa.bench.metrics import canonical
from pheasa.bench.runner import SCORERS, load_items, load_task, references

REVIEW_FIELDS = {"id", "reviewer", "answer", "valid"}


def read_reviews(paths: list[Path], items: dict[str, dict]) -> list[dict]:
    """Every review line, checked against the items; raises ValueError on bad input."""
    reviews, seen = [], set()
    for path in paths:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            where = f"{path}:{number}"
            review = json.loads(line)
            if missing := REVIEW_FIELDS - set(review):
                raise ValueError(f"{where}: missing {', '.join(sorted(missing))}")
            if not isinstance(review["valid"], bool):
                raise ValueError(f"{where}: valid must be true or false")
            item = items.get(review["id"])
            if item is None:
                raise ValueError(f"{where}: no promoted item {review['id']!r}")
            if review["reviewer"] == item.get("verified_by"):
                raise ValueError(f"{where}: {review['reviewer']} verified this item already")
            key = (review["id"], review["reviewer"])
            if key in seen:
                raise ValueError(f"{where}: {key[1]} reviewed {key[0]} twice")
            seen.add(key)
            reviews.append(review)
    return reviews


def answer_label(answer: str, item: dict, scorer: str) -> str:
    """The reference's canonical form if the scorer accepts `answer`, else its own."""
    refs = references(item)
    if any(SCORERS[scorer](answer, ref) == 1 for ref in refs):
        return canonical(refs[0])
    return canonical(answer)


def units_by_item(reviews: list[dict], field: str) -> dict[str, dict[str, Hashable]]:
    units: dict[str, dict[str, Hashable]] = {}
    for review in reviews:
        units.setdefault(review["id"], {})[review["reviewer"]] = review[field]
    return units


def summarize(units: list[dict[str, Hashable]], segmentation: bool = False) -> dict:
    """Counts and coefficients over the items that two or more annotators labelled."""
    paired = [unit for unit in units if len(unit) >= 2]
    annotators = sorted({name for unit in paired for name in unit})
    complete_pair = len(annotators) == 2 and all(len(unit) == 2 for unit in paired)
    summary: dict = {"items": len(paired), "annotators": annotators}
    if segmentation:
        segmentations = [{k: str(v) for k, v in unit.items()} for unit in paired]
        summary["boundary_f1"] = pairwise_boundary_f1(segmentations)
        return summary
    summary["agreement"] = percent_agreement(paired)
    if complete_pair and paired:
        first, second = annotators
        summary["kappa"] = cohen_kappa([u[first] for u in paired], [u[second] for u in paired])
    else:
        summary["kappa"] = math.nan  # kappa needs exactly two annotators on every item
    summary["alpha"] = krippendorff_alpha(paired)
    return summary


def report(task_name: str, items: dict[str, dict], reviews: list[dict], scorer: str) -> dict:
    answers = units_by_item(reviews, "answer")
    segmentation = scorer == "boundary_f1"
    for item_id, unit in answers.items():
        item = items[item_id]
        if segmentation:
            unit[item["verified_by"]] = references(item)[0]
        else:
            for reviewer, answer in unit.items():
                unit[reviewer] = answer_label(str(answer), item, scorer)
            unit[item["verified_by"]] = canonical(references(item)[0])
    return {
        "task": task_name,
        "reviews": len(reviews),
        "answer": summarize(list(answers.values()), segmentation),
        "valid": summarize(list(units_by_item(reviews, "valid").values())),
    }


def _nan_to_none(value):
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, dict):
        return {k: _nan_to_none(v) for k, v in value.items()}
    return value


def _fmt(value: float | None, percent: bool = False) -> str:
    if value is None or math.isnan(value):
        return "n/a"
    return f"{value:.1%}" if percent else f"{value:.3f}"


def markdown(result: dict) -> str:
    lines = [
        f"Agreement for {result['task']} ({result['reviews']} reviews)",
        "",
        "| Judgment | Items | Annotators | Agreement | Cohen's kappa | Krippendorff's alpha "
        "| Boundary F1 |",
        "|---|---|---|---|---|---|---|",
    ]
    for judgment in ("answer", "valid"):
        s = result[judgment]
        lines.append(
            f"| {judgment} | {s['items']} | {', '.join(s['annotators']) or '-'} "
            f"| {_fmt(s.get('agreement'), percent=True)} | {_fmt(s.get('kappa'))} "
            f"| {_fmt(s.get('alpha'))} | {_fmt(s.get('boundary_f1'))} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("task")
    parser.add_argument("reviews", type=Path, nargs="+", help="reviewer JSONL files")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = parser.parse_args(argv)

    task = load_task(args.root / "bench" / "tasks" / f"{args.task}.toml")
    folder = args.root / "bench" / "items" / args.task
    items = {
        item["id"]: item for path in sorted(folder.glob("*.jsonl")) for item in load_items(path)
    }
    try:
        reviews = read_reviews(args.reviews, items)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    result = report(task.name, items, reviews, task.scorer)
    if args.json:
        print(json.dumps(_nan_to_none(result), ensure_ascii=False, indent=1))
    else:
        print(markdown(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
