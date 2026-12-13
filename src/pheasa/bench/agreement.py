"""Inter-annotator agreement for benchmark reviews (bench/SCOPE.md, "Reviewer protocol").

Agreement is reported per task before adjudication: Cohen's kappa when exactly two
annotators labelled each item, Krippendorff's alpha (nominal) when there are more or
when labels are missing, and mean pairwise boundary F1 for word segmentation.

A *unit* is one item; its labels are a mapping from annotator ID to that annotator's
label. Annotators who did not label the item are simply absent from the mapping.

Every coefficient here is undefined when the labels show no variation at all (every
annotator always picks the same single category). Those cases return NaN rather than an
arbitrary number, so a report can say "n/a" instead of claiming perfect agreement.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Hashable, Mapping, Sequence

from pheasa.bench.metrics import boundary_f1

__all__ = [
    "cohen_kappa",
    "krippendorff_alpha",
    "pairwise_boundary_f1",
    "percent_agreement",
]

Units = Sequence[Mapping[str, Hashable]]


def percent_agreement(units: Units) -> float:
    """Share of agreeing annotator pairs, over every item labelled by two or more.

    Each item contributes its pairs of labels; an item with three annotators contributes
    three pairs. NaN when no item has two labels.
    """
    agree = total = 0
    for unit in units:
        for a, b in itertools.combinations(unit.values(), 2):
            agree += a == b
            total += 1
    return agree / total if total else math.nan


def cohen_kappa(first: Sequence[Hashable], second: Sequence[Hashable]) -> float:
    """Cohen's kappa for two annotators who labelled the same items in the same order.

    kappa = (p_o - p_e) / (1 - p_e), where p_o is observed agreement and p_e is the
    agreement expected from each annotator's own label distribution.
    Source: Cohen (1960), "A coefficient of agreement for nominal scales",
    Educational and Psychological Measurement 20(1), eq. 1.
    """
    if len(first) != len(second):
        raise ValueError("both annotators must label the same items")
    n = len(first)
    if n == 0:
        return math.nan
    observed = sum(a == b for a, b in zip(first, second, strict=True)) / n
    counts_a, counts_b = Counter(first), Counter(second)
    expected = sum(counts_a[label] * counts_b[label] for label in counts_a) / (n * n)
    if expected == 1:
        return math.nan
    return (observed - expected) / (1 - expected)


def krippendorff_alpha(units: Units) -> float:
    """Krippendorff's alpha for nominal labels, any number of annotators, missing allowed.

    Builds the coincidence matrix from every item with two or more labels: each ordered
    pair of labels from different annotators on an item with m labels adds 1/(m - 1).
    Then alpha = 1 - (n - 1) * sum_{c != k} o_ck / sum_{c != k} n_c * n_k, where n_c are
    the coincidence-matrix marginals and n is the number of pairable labels.
    Source: Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability",
    Annenberg School for Communication, sections C and E (nominal metric).
    """
    disagreement = 0.0  # sum of o_ck over c != k
    marginals: Counter[Hashable] = Counter()
    for unit in units:
        labels = list(unit.values())
        m = len(labels)
        if m < 2:
            continue
        counts = Counter(labels)
        marginals.update(counts)
        # Ordered pairs with different labels: m^2 - sum(count^2), each weighted 1/(m-1).
        disagreement += (m * m - sum(c * c for c in counts.values())) / (m - 1)
    n = sum(marginals.values())
    expected = n * n - sum(c * c for c in marginals.values())  # sum_{c != k} n_c * n_k
    if expected == 0:
        return math.nan
    return 1 - (n - 1) * disagreement / expected


def pairwise_boundary_f1(units: Sequence[Mapping[str, str]], normalized: bool = True) -> float:
    """Mean boundary F1 over every pair of annotators who segmented the same sentence.

    Boundary F1 is symmetric, so each unordered pair counts once. NaN when no sentence
    was segmented by two or more annotators.
    """
    scores = [
        boundary_f1(a, b, normalized)
        for unit in units
        for a, b in itertools.combinations(unit.values(), 2)
    ]
    return sum(scores) / len(scores) if scores else math.nan
