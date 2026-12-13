import math
from collections import Counter

import pytest
from hypothesis import given
from hypothesis import strategies as st

from pheasa.bench.agreement import (
    cohen_kappa,
    krippendorff_alpha,
    pairwise_boundary_f1,
    percent_agreement,
)

# Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability", section C: four
# observers, twelve units, None where an observer gave no value. Nominal alpha = 0.743.
# The same value comes out of the `krippendorff` package on this matrix.
PAPER = [
    [1, 2, 3, 3, 2, 1, 4, 1, 2, None, None, None],
    [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, None, 3],
    [None, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, None],
    [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, None],
]


def as_units(rows):
    return [
        {f"c{i}": row[u] for i, row in enumerate(rows) if row[u] is not None}
        for u in range(len(rows[0]))
    ]


def test_alpha_matches_krippendorff_2011_example():
    assert krippendorff_alpha(as_units(PAPER)) == pytest.approx(0.743, abs=5e-4)


def test_kappa_two_by_two_example():
    # 50 items: both yes 20, only the first yes 5, only the second yes 10, both no 15.
    # p_o = 35/50 = 0.7; p_e = 0.5 * 0.6 + 0.5 * 0.4 = 0.5; kappa = 0.2 / 0.5 = 0.4.
    first = ["y"] * 25 + ["n"] * 25
    second = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
    assert cohen_kappa(first, second) == pytest.approx(0.4)


def test_perfect_agreement_is_one():
    labels = ["a", "b", "a", "c"]
    assert cohen_kappa(labels, labels) == 1
    assert krippendorff_alpha([{"x": v, "y": v, "z": v} for v in labels]) == 1


def test_no_variation_is_undefined():
    assert math.isnan(cohen_kappa(["a"] * 5, ["a"] * 5))
    assert math.isnan(krippendorff_alpha([{"x": "a", "y": "a"}] * 5))
    assert math.isnan(cohen_kappa([], []))
    assert math.isnan(percent_agreement([]))


def test_kappa_needs_aligned_labels():
    with pytest.raises(ValueError):
        cohen_kappa(["a"], ["a", "b"])


def test_alpha_ignores_items_with_one_label():
    units = [{"x": "a", "y": "a"}, {"x": "b", "y": "b"}, {"x": "a", "y": "b"}]
    assert krippendorff_alpha([*units, {"x": "c"}, {}]) == krippendorff_alpha(units)


def test_percent_agreement_counts_pairs():
    # Item 1: one agreeing pair. Item 2: three annotators, pairs (a,a) (a,b) (a,b).
    units = [{"x": 1, "y": 1}, {"x": "a", "y": "a", "z": "b"}, {"x": 2}]
    assert percent_agreement(units) == pytest.approx(2 / 4)


labels = st.lists(st.sampled_from("abcd"), min_size=2, max_size=40)


@given(labels, st.randoms(use_true_random=False))
def test_kappa_is_symmetric(first, rng):
    second = [x if rng.random() < 0.5 else rng.choice("abcd") for x in first]
    a, b = cohen_kappa(first, second), cohen_kappa(second, first)
    assert (math.isnan(a) and math.isnan(b)) or a == pytest.approx(b)


@given(labels, st.randoms(use_true_random=False))
def test_alpha_for_two_complete_annotators_is_corrected_scotts_pi(first, rng):
    # With two annotators and no missing labels, alpha = 1 - (n - 1) / n * (1 - pi),
    # where pi is Scott's pi and n = 2N is the number of labels (Krippendorff 2011, C).
    second = [x if rng.random() < 0.5 else rng.choice("abcd") for x in first]
    n = 2 * len(first)
    observed = sum(a == b for a, b in zip(first, second, strict=True)) / len(first)
    pooled = Counter(first) + Counter(second)
    expected = sum((count / n) ** 2 for count in pooled.values())
    alpha = krippendorff_alpha([{"x": a, "y": b} for a, b in zip(first, second, strict=True)])
    if expected == 1:
        assert math.isnan(alpha)
        return
    pi = (observed - expected) / (1 - expected)
    assert alpha == pytest.approx(1 - (n - 1) / n * (1 - pi))


@given(labels)
def test_alpha_is_independent_of_annotator_names(values):
    units = [{"x": v, "y": w} for v, w in zip(values, reversed(values), strict=True)]
    renamed = [{"q": unit["y"], "r": unit["x"]} for unit in units]
    a, b = krippendorff_alpha(units), krippendorff_alpha(renamed)
    assert (math.isnan(a) and math.isnan(b)) or a == pytest.approx(b)


def test_pairwise_boundary_f1():
    same = {"x": "ab cd ef", "y": "ab cd ef"}
    # Boundaries {2, 4} against {2}: precision 1, recall 1/2 or the reverse, F1 2/3.
    half = {"x": "ab cd ef", "y": "ab cdef"}
    assert pairwise_boundary_f1([same]) == 1
    assert pairwise_boundary_f1([half]) == pytest.approx(2 / 3)
    assert pairwise_boundary_f1([same, half, {"x": "ab"}]) == pytest.approx(5 / 6)
    assert math.isnan(pairwise_boundary_f1([{"x": "ab"}]))
