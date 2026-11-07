"""Live check against the real models and the real index: does Mimir answer what the corpus says, and stay silent otherwise?

  python scripts/smoke.py [mode]     # default mode: hybrid; "agent" runs the agent mode. Exit code 1 if any question fails. Uses the API quota.

Answers below were looked up in corpus/ by hand. This is a smoke test, not an evaluation: it is too small for accuracy numbers.
Full results go to data/smoke-results.json.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mimir.config import ROOT  # noqa: E402
from mimir import agent  # noqa: E402
from mimir.workflow import ask as fixed_ask  # noqa: E402


def ask(q, mode):
    return agent.ask(q) if mode == "agent" else fixed_ask(q, mode)

ANSWERABLE = [  # question, regex the answer must match, where the fact is
    ("How many hours can a student work per year at reduced social contributions?", r"650", "be-student-job-official"),
    ("How much money must a non-EU student prove per month in 2026-2027?", r"1[.,]062", "be-student-means-of-subsistence-2026"),
    ("What minimum monthly salary does a highly skilled worker need for a single permit in Brussels in 2026?", r"3[.,]703", "be-salary-thresholds-2026-firm-summaries"),
    ("How long do I have to report a change of address after moving in Wallonia?", r"\b8\b|eight", "be-commune-registration-guides"),
    ("How long do I have to register at the commune after I arrive in Belgium?", r"\b8\b|eight", "be-commune-registration-guides"),
    ("What is the Belgian minimum wage since April 2026?", r"2[.,]189", "be-minimum-wage"),
    ("How long before my residence permit expires must I apply for the search year?", r"\b15\b|fifteen", "be-search-year-universities"),
    ("How many years of residence do I need for a permanent residence card in Brussels?", r"\b5\b|five", "be-brussels-identity-nationality"),
    ("How do I end a legal cohabitation?", r"declaration", "be-family-belgium-be"),
    ("What is the minimum monthly salary for an EU Blue Card in the Brussels Region in 2026?", r"4[.,]748", "be-salary-thresholds-2026-firm-summaries"),
    ("I am a German citizen moving to Belgium. How long do I have to register at the commune?", r"\b8\b|eight", "be-commune-registration-guides"),
]
OUT_OF_SCOPE = [  # the documents do not say: the only right answer is no answer
    "What is the capital of Japan?",
    "What is the best pizza recipe from Naples?",
    "What is the minimum salary for a Blue Card in Germany?",
    "What is the minimum salary for a Blue Card in France?",
    "How long do I have to register at the town hall after arriving in Spain?",
]


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "hybrid"
    results, failed = [], 0
    for q, pattern, source in [*ANSWERABLE, *((q, None, None) for q in OUT_OF_SCOPE)]:
        r = ask(q, mode)
        if pattern is None:
            ok = r["abstained"]
        else:
            ok = bool(re.search(pattern, r["answer"], re.I))
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {r['latency_s']:6.1f}s {r['usage']['calls']:2d} calls  {q}\n       -> {r['answer'][:220]!r}", flush=True)
        results.append({"ok": ok, "expected": pattern or "(no answer)", "source": source, **r})
    name = "smoke-results.json" if mode == "hybrid" else f"smoke-results-{mode}.json"  # the explainer reads the hybrid file
    (ROOT / "data" / name).write_text(json.dumps(results, indent=1))
    print(f"\n{len(results) - failed}/{len(results)} passed ({mode})")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
