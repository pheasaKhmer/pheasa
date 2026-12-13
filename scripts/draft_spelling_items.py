"""Draft spelling-correction items from correct sentences and a list of misspellings.

    uv run python scripts/draft_spelling_items.py bench/drafts/spelling-correction/pairs.tsv \
        --wikipedia data/raw/wikipedia-km --out bench/drafts/spelling-correction/drafts.jsonl

The pair list is written by a person (which misspellings are common is a judgment about
Khmer, not something this script decides). One pair per line, tab-separated:

    correct<TAB>misspelled<TAB>kind      (lines starting with # are ignored)

For each pair the script finds Khmer Wikipedia sentences (and verified golden fixture
inputs, with --golden) that contain the correct form exactly once and the misspelled
form nowhere, and puts the misspelling in its place: the item's input is the sentence
with the error and its reference is the original sentence. Sentences are taken in
`pheasa.normalize` form. A pair whose two forms normalize to the same text is rejected,
because that is an encoding variant, not a misspelling (task spec). The correct form is
matched as a substring, since Khmer has no spaces between words: the reviewer must check
that the match is the whole word. Output is deterministic and only under bench/drafts/.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

from draft_encoding_items import read_sources
from draft_wikipedia_fixtures import sentences

from pheasa import normalize

TASK = "spelling-correction"


def read_pairs(path: Path) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Valid (correct, misspelled, kind) pairs, and a message for each rejected line."""
    pairs, problems = [], []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) < 2:
            problems.append(f"line {number}: needs correct<TAB>misspelled[<TAB>kind]")
            continue
        correct, wrong = normalize(fields[0].strip()), normalize(fields[1].strip())
        kind = fields[2].strip() if len(fields) > 2 else ""
        if correct == wrong:
            problems.append(f"line {number}: both forms normalize to the same text")
            continue
        pairs.append((correct, wrong, kind))
    return pairs, problems


def drafts(
    pairs: list[tuple[str, str, str]],
    texts: list[tuple[str, dict]],
    total: int,
    per_pair: int,
    seed: int,
) -> list[dict]:
    rng = random.Random(seed)
    pool: list[tuple[str, dict]] = []
    seen: set[str] = set()
    for text, where in texts:
        for sentence in sentences(text):
            sentence = normalize(sentence)
            if sentence not in seen:
                seen.add(sentence)
                pool.append((sentence, where))
    candidates = []
    for correct, wrong, kind in pairs:
        # The misspelling may be part of the correct form (a dropped sign), so look for
        # it only outside the correct form.
        found = [
            (s, w)
            for s, w in pool
            if s.count(correct) == 1 and wrong not in s.replace(correct, "\0") and correct != s
        ]
        rng.shuffle(found)
        candidates.append([(correct, wrong, kind, s, w) for s, w in found[:per_pair]])
    records, used = [], set()
    while len(records) < total and any(candidates):
        for queue in candidates:
            while queue:
                correct, wrong, kind, sentence, where = queue.pop(0)
                if sentence in used:
                    continue
                used.add(sentence)
                records.append(
                    {
                        "id": f"{TASK}-v1d{len(records) + 1:04d}",
                        "task": TASK,
                        "item_type": kind or "unspecified",
                        "input": {"sentence": sentence.replace(correct, wrong, 1)},
                        "reference": sentence,
                        "source": where["source"],
                        "license": where["license"],
                        "retrieved": where["retrieved"],
                        "transform": "one sentence in pheasa.normalize form; one occurrence of "
                        "the correct form replaced by the misspelling from the pair list",
                        "generated_by": "scripts/draft_spelling_items.py",
                        "notes": f"pair: {correct} -> {wrong}; check the match is the whole "
                        "word, the reference sentence has no other error, and only one "
                        "correction is possible",
                        "verified": False,
                    }
                )
                break
            if len(records) >= total:
                break
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("pairs", type=Path)
    parser.add_argument("--wikipedia", type=Path, help="folder of <pageid>.txt articles")
    parser.add_argument("--golden", type=Path, help="verified golden fixtures (JSONL)")
    parser.add_argument("--out", required=True)
    parser.add_argument("--count", type=int, default=150)
    parser.add_argument("--per-pair", type=int, default=3, help="most sentences per pair")
    parser.add_argument("--seed", type=int, default=20261123)
    args = parser.parse_args(argv)
    if "drafts" not in Path(args.out).parts:
        parser.error("drafts go to bench/drafts/ only; a person promotes them to bench/items/")
    if not args.wikipedia and not args.golden:
        parser.error("give --wikipedia, --golden or both")
    pairs, problems = read_pairs(args.pairs)
    for problem in problems:
        print(f"{args.pairs}: {problem}", file=sys.stderr)
    texts = read_sources(args.wikipedia, args.golden)
    records = drafts(pairs, texts, args.count, args.per_pair, args.seed)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8"
    )
    used = Counter(r["notes"].split(";")[0] for r in records)
    print(f"wrote {len(records)} drafts from {len(used)} of {len(pairs)} pairs to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
