import pytest

from morbitype.evaluation import summarize


def test_evaluation_preserves_slice_weights_and_recall():
    rows = [
        {
            "style": "typed",
            "slice": "A",
            "ranking_status": "ranked",
            "stage": "top3",
            "top1": True,
            "top3": True,
            "gold_rank": 12,
        },
        {
            "style": "typed",
            "slice": "A",
            "ranking_status": "budget",
            "stage": "retrieval",
            "top1": False,
            "top3": False,
            "gold_rank": None,
        },
        {
            "style": "ambient",
            "slice": "B",
            "ranking_status": "ranked",
            "stage": "top3",
            "top1": False,
            "top3": True,
            "gold_rank": 60,
        },
    ]
    report = summarize(rows, [10, 20, 30], {"charged_or_reserved_usd": 0.003}, "auto")
    assert report["official_score"] == pytest.approx(37.5 + 25 / 3)
    assert report["score_denominator"] == 100
    assert report["top1"] == pytest.approx(1 / 3)
    assert report["top3"] == pytest.approx(2 / 3)
    assert report["candidate_pool_recall"] == pytest.approx(2 / 3)
    assert report["recall@10"] == 0
    assert report["recall@20"] == report["recall@50"] == pytest.approx(1 / 3)
    assert report["fallback_frequency"] == pytest.approx(1 / 3)
    assert report["estimated_300_note_cost_usd"] == pytest.approx(0.3)
