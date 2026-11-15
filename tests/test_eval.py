"""Offline checks of the evaluation scoring (no model calls)."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("evalscript", Path(__file__).resolve().parent.parent / "scripts" / "eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

TITLES = {"d1": "be-minimum-wage", "d2": "be-student-job-official"}
Q = {"id": "q1", "doc": "be-minimum-wage", "quote": "The minimum wage is EUR 2,189.81 per month", "abstain": False}


def test_gold_needs_right_document_and_quote():
    assert ev.is_gold({"doc_id": "d1", "text": "Since April:  the minimum\nwage is EUR 2,189.81 per month."}, Q, TITLES)
    assert not ev.is_gold({"doc_id": "d2", "text": "The minimum wage is EUR 2,189.81 per month"}, Q, TITLES)
    assert not ev.is_gold({"doc_id": "d1", "text": "Something else entirely"}, Q, TITLES)


def test_quote_across_passage_boundary_counts():
    long = {**Q, "quote": "a" * 30 + " the start of a long quote that continues " + "b" * 40}
    assert ev.is_gold({"doc_id": "d1", "text": ("a" * 30 + " the start of a long quote that")}, long, TITLES)


def test_retrieval_table():
    rows = [{"mode": "hybrid", "rank": 1, "doc_hit": True}, {"mode": "hybrid", "rank": 4, "doc_hit": True},
            {"mode": "hybrid", "rank": None, "doc_hit": False}]
    t = ev.retrieval_table(rows)[0]
    assert t["recall@1"] == 1 / 3 and t["recall@6"] == 2 / 3
    assert abs(t["mrr"] - (1 + 0.25) / 3) < 1e-9 and t["doc_recall@6"] == 2 / 3


def test_answer_table_counts_wrong_and_false_refusal():
    rows = [{"mode": "hybrid", "abstain": False, "correct": True, "outcome": "correct", "gold_cited": True, "latency_s": 2, "tokens": 10, "calls": 4},
            {"mode": "hybrid", "abstain": False, "correct": False, "outcome": "wrong", "gold_cited": False, "latency_s": 4, "tokens": 30, "calls": 4},
            {"mode": "hybrid", "abstain": False, "correct": False, "outcome": "false refusal", "gold_cited": False, "latency_s": 1, "tokens": 5, "calls": 2},
            {"mode": "hybrid", "abstain": True, "correct": True, "outcome": "refused", "gold_cited": None, "latency_s": 1, "tokens": 5, "calls": 1}]
    t = ev.answer_table(rows, ["hybrid"])[0]
    assert t["accuracy"] == 0.5 and t["answerable_correct"] == 1 / 3
    assert t["wrong"] == 1 / 3 and t["false_refusals"] == 1 / 3 and t["refusal_correct"] == 1.0
