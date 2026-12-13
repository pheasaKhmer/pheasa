import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "agreement.py"
spec = importlib.util.spec_from_file_location("agreement_script", SCRIPT)
assert spec is not None and spec.loader is not None
agreement = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agreement)


def make_task(root: Path, scorer: str, items: list[dict]) -> None:
    (root / "bench" / "tasks").mkdir(parents=True)
    (root / "bench" / "tasks" / "toy.toml").write_text(
        f'name = "toy"\nversion = "0.1"\ndescription = "toy"\nscorer = "{scorer}"\n'
        'max_tokens = 8\n[prompts]\nen = "{q}"\n',
        encoding="utf-8",
    )
    folder = root / "bench" / "items" / "toy"
    folder.mkdir(parents=True)
    rows = [{"verified_by": "M", "verified_at": "2026-12-13", **item} for item in items]
    (folder / "dev.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


def write_reviews(path: Path, rows: list[dict]) -> Path:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def run(capsys, *argv: str) -> tuple[int, str, str]:
    code = agreement.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_exact_task_counts_accepted_answers_as_agreement(tmp_path, capsys):
    make_task(
        tmp_path,
        "exact",
        [
            {"id": "toy-0001", "input": {"q": "1"}, "reference": ["one", "One thing"]},
            {"id": "toy-0002", "input": {"q": "2"}, "reference": "two"},
            {"id": "toy-0003", "input": {"q": "3"}, "reference": "three"},
        ],
    )
    reviews = write_reviews(
        tmp_path / "r2.jsonl",
        [
            # Second accepted reference, different case: agrees with the maintainer.
            {"id": "toy-0001", "reviewer": "R2", "answer": "one  THING", "valid": True},
            {"id": "toy-0002", "reviewer": "R2", "answer": "two", "valid": True},
            {"id": "toy-0003", "reviewer": "R2", "answer": "four", "valid": False},
        ],
    )
    code, out, _ = run(capsys, "toy", str(reviews), "--root", str(tmp_path), "--json")
    assert code == 0
    result = json.loads(out)
    answer = result["answer"]
    assert answer["items"] == 3
    assert answer["annotators"] == ["M", "R2"]
    assert answer["agreement"] == pytest.approx(2 / 3)
    assert answer["kappa"] is not None
    # Only one reviewer judged validity, so there is nothing to compare.
    assert result["valid"]["items"] == 0
    assert result["valid"]["alpha"] is None


def test_three_annotators_report_alpha_not_kappa(tmp_path, capsys):
    make_task(
        tmp_path,
        "choice",
        [{"id": f"toy-{i:04d}", "input": {"q": ""}, "reference": r} for i, r in enumerate("AB")],
    )
    r2 = write_reviews(
        tmp_path / "r2.jsonl",
        [
            {"id": "toy-0000", "reviewer": "R2", "answer": "Answer: A", "valid": True},
            {"id": "toy-0001", "reviewer": "R2", "answer": "B", "valid": True},
        ],
    )
    r3 = write_reviews(
        tmp_path / "r3.jsonl",
        [
            {"id": "toy-0000", "reviewer": "R3", "answer": "a", "valid": True},
            {"id": "toy-0001", "reviewer": "R3", "answer": "C", "valid": False},
        ],
    )
    code, out, _ = run(capsys, "toy", str(r2), str(r3), "--root", str(tmp_path))
    assert code == 0
    answer_row = next(line for line in out.splitlines() if line.startswith("| answer"))
    assert "| M, R2, R3 |" in answer_row
    assert "| n/a |" in answer_row  # kappa: more than two annotators


def test_segmentation_reports_boundary_f1(tmp_path, capsys):
    make_task(
        tmp_path, "boundary_f1", [{"id": "toy-0001", "input": {"q": ""}, "reference": "ab cd ef"}]
    )
    reviews = write_reviews(
        tmp_path / "r2.jsonl",
        [{"id": "toy-0001", "reviewer": "R2", "answer": "ab cdef", "valid": True}],
    )
    code, out, _ = run(capsys, "toy", str(reviews), "--root", str(tmp_path), "--json")
    assert code == 0
    assert json.loads(out)["answer"]["boundary_f1"] == pytest.approx(2 / 3)


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"id": "toy-0009", "reviewer": "R2", "answer": "x", "valid": True}, "no promoted item"),
        ({"id": "toy-0001", "reviewer": "M", "answer": "x", "valid": True}, "verified this"),
        ({"id": "toy-0001", "reviewer": "R2", "answer": "x"}, "missing valid"),
        ({"id": "toy-0001", "reviewer": "R2", "answer": "x", "valid": "yes"}, "true or false"),
    ],
)
def test_bad_reviews_are_rejected(tmp_path, capsys, row, message):
    make_task(tmp_path, "exact", [{"id": "toy-0001", "input": {"q": ""}, "reference": "x"}])
    reviews = write_reviews(tmp_path / "r.jsonl", [row])
    code, _, err = run(capsys, "toy", str(reviews), "--root", str(tmp_path))
    assert code == 1
    assert message in err


def test_duplicate_review_is_rejected(tmp_path, capsys):
    make_task(tmp_path, "exact", [{"id": "toy-0001", "input": {"q": ""}, "reference": "x"}])
    row = {"id": "toy-0001", "reviewer": "R2", "answer": "x", "valid": True}
    reviews = write_reviews(tmp_path / "r.jsonl", [row, row])
    code, _, err = run(capsys, "toy", str(reviews), "--root", str(tmp_path))
    assert code == 1
    assert "twice" in err
