"""Evaluation on a held-out question set (eval/questions.jsonl), kept apart from debugging.

  python scripts/eval.py                       # retrieval only, all four search modes (embedding + 1 chat call per question)
  python scripts/eval.py --answers hybrid      # also full answers for the listed modes (hybrid, graph, vector, lexical, agent)
  python scripts/eval.py --answers hybrid,agent --limit 10

Retrieval: a question is a hit at rank r if the r-th passage is from the gold document and contains the gold quote
(or its first/last 50 characters, for quotes that cross a passage boundary). Reports recall@1/3/6, MRR and
document recall@6. Needs no answer generation, so it is cheap.

Answers: correct = the answer matches the expected pattern (answerable) or Mimir gives no answer (refusals).
Also reports false refusals, wrong answers, whether a kept claim cites the gold passage, latency and tokens.

Writes data/eval-results.json (every question, every mode) and docs/EVAL.md (the tables). Uses the API quota:
don't run while indexing.
"""
import argparse
import json
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mimir import agent, llm, workflow  # noqa: E402
from mimir.config import ROOT, settings  # noqa: E402
from mimir.store import get_store  # noqa: E402

SEARCH_MODES = ["hybrid", "graph", "vector", "lexical"]
NAMES = {"hybrid": "Everything", "graph": "Graph + meaning", "vector": "Meaning only", "lexical": "Keywords only", "agent": "Agent"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def load_questions(path: Path) -> list[dict]:
    qs = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for q in qs:
        missing = {"id", "question", "abstain"} - q.keys()
        if missing:
            raise SystemExit(f"{q.get('id', '?')}: missing {missing}")
        if not q["abstain"] and not (q.get("doc") and q.get("quote") and q.get("expected")):
            raise SystemExit(f"{q['id']}: answerable questions need doc, quote and expected")
    return qs


def check_quotes(qs: list[dict]) -> None:
    """Every gold quote must be in its corpus file, or the retrieval numbers mean nothing."""
    bad = []
    for q in qs:
        if q["abstain"]:
            continue
        f = ROOT / "corpus" / f"{q['doc']}.txt"
        if not f.exists() or norm(q["quote"]) not in norm(f.read_text()):
            bad.append(q["id"])
    if bad:
        raise SystemExit(f"gold quote not found in its corpus file: {', '.join(bad)}")


def is_gold(chunk: dict, q: dict, titles: dict) -> bool:
    if titles.get(chunk["doc_id"]) != q["doc"]:
        return False
    text, quote = norm(chunk["text"]), norm(q["quote"])
    return quote in text or (len(quote) > 60 and (quote[:50] in text or quote[-50:] in text))


def _memo_embed():
    """The query vector is the same in every mode: compute it once per question."""
    real, cache = llm.embed, {}

    def embed(texts, kind="passage"):
        if kind != "query" or len(texts) != 1:
            return real(texts, kind)
        if texts[0] not in cache:
            cache[texts[0]] = real(texts, kind)
        return cache[texts[0]]
    llm.embed = embed


def retrieval(qs, titles) -> list[dict]:
    rows = []
    for q in [q for q in qs if not q["abstain"]]:
        base = workflow.analyze({"question": q["question"], "mode": "hybrid"})  # one chat call, reused by all modes
        for mode in SEARCH_MODES:
            state = {**base, "mode": mode, "chunks": []}
            chunks = workflow.retrieve(state)["chunks"][: settings.top_k]
            rank = next((i + 1 for i, c in enumerate(chunks) if is_gold(c, q, titles)), None)
            doc_hit = any(titles.get(c["doc_id"]) == q["doc"] for c in chunks)
            rows.append({"id": q["id"], "mode": mode, "rank": rank, "doc_hit": doc_hit,
                         "retrieved": [f"{titles.get(c['doc_id'])}#{c['id'].split(':')[-1]}" for c in chunks]})
        print(f"{q['id']}  " + "  ".join(f"{m}:{next(r['rank'] for r in rows[-4:] if r['mode'] == m) or '-'}"
                                          for m in SEARCH_MODES), flush=True)
    return rows


def retrieval_table(rows) -> list[dict]:
    out = []
    for mode in SEARCH_MODES:
        rs = [r for r in rows if r["mode"] == mode]
        if not rs:
            continue
        ranks = [r["rank"] for r in rs]
        out.append({"mode": mode, "n": len(rs),
                    **{f"recall@{k}": sum(1 for x in ranks if x and x <= k) / len(rs) for k in (1, 3, 6)},
                    "mrr": sum(1 / x for x in ranks if x) / len(rs),
                    "doc_recall@6": sum(r["doc_hit"] for r in rs) / len(rs)})
    return out


def answers(qs, modes, titles, workers=1) -> list[dict]:
    """Questions overlap only while waiting: mimir.llm still spaces the requests, so the quota sees the same rate."""
    with ThreadPoolExecutor(workers) as pool:
        return [r for rows in pool.map(lambda q: _answer(q, modes, titles), qs) for r in rows]


def _answer(q, modes, titles) -> list[dict]:
    rows = []
    for mode in modes:
        try:
            r = agent.ask(q["question"]) if mode == "agent" else workflow.ask(q["question"], mode)
        except Exception as e:  # one failure must not lose the whole run
            rows.append({"id": q["id"], "mode": mode, "error": repr(e)[:300], "correct": False})
            print(f"ERR  {mode:7s} {q['id']}  {e!r}"[:200], flush=True)
            continue
        if q["abstain"]:
            correct, outcome = r["abstained"], "refused" if r["abstained"] else "answered (should refuse)"
        elif r["abstained"]:
            correct, outcome = False, "false refusal"
        else:
            correct = bool(re.search(q["expected"], r["answer"], re.I))
            outcome = "correct" if correct else "wrong"
        cited = {m for c in r["claims"] for m in c["cites"] if m.startswith("S")}
        gold_cited = any(is_gold(s, q, titles) for i, s in enumerate(r["sources"]) if f"S{i + 1}" in cited) \
            if not q["abstain"] else None
        rows.append({"id": q["id"], "mode": mode, "kind": q.get("kind"), "abstain": q["abstain"],
                     "correct": correct, "outcome": outcome, "gold_cited": gold_cited,
                     "claims": len(r["claims"]), "latency_s": r["latency_s"], **r["usage"],
                     "answer": r["answer"][:600]})
        print(f"{'ok  ' if correct else 'FAIL'} {mode:7s} {q['id']}  {outcome}", flush=True)
    return rows


def answer_table(rows, modes) -> list[dict]:
    out = []
    for mode in modes:
        rs = [r for r in rows if r["mode"] == mode]
        ans = [r for r in rs if not r.get("abstain") and "error" not in r]
        ref = [r for r in rs if r.get("abstain") and "error" not in r]
        ok = [r for r in rs if "error" not in r]
        out.append({"mode": mode, "n": len(rs), "errors": len(rs) - len(ok),
                    "accuracy": sum(r["correct"] for r in rs) / len(rs) if rs else 0,
                    "answerable_correct": sum(r["correct"] for r in ans) / len(ans) if ans else 0,
                    "false_refusals": sum(r["outcome"] == "false refusal" for r in ans) / len(ans) if ans else 0,
                    "wrong": sum(r["outcome"] == "wrong" for r in ans) / len(ans) if ans else 0,
                    "refusal_correct": sum(r["correct"] for r in ref) / len(ref) if ref else 0,
                    "gold_cited": sum(bool(r["gold_cited"]) for r in ans) / len(ans) if ans else 0,
                    "median_latency_s": statistics.median(r["latency_s"] for r in ok) if ok else 0,
                    "mean_tokens": statistics.mean(r["tokens"] for r in ok) if ok else 0,
                    "mean_calls": statistics.mean(r["calls"] for r in ok) if ok else 0})
    return out


def pct(x):
    return f"{100 * x:.0f}%"


def report(qs, rt, at) -> str:
    n_ans, n_ref = sum(not q["abstain"] for q in qs), sum(q["abstain"] for q in qs)
    lines = [f"# Mimir evaluation", "",
             f"Run {time.strftime('%Y-%m-%d %H:%M')}: {len(qs)} held-out questions in `eval/questions.jsonl` "
             f"({n_ans} answerable, {n_ref} that must be refused), chat model `{settings.chat_model}`, "
             f"embeddings `{settings.embed_model}`, top {settings.top_k} passages. Regenerate with `python scripts/eval.py`.", ""]
    if rt:
        lines += ["## Retrieval", "", "Is the passage that holds the answer among the passages given to the model?", "",
                  "| Search mode | Recall@1 | Recall@3 | Recall@6 | MRR | Right document in top 6 |", "|---|---|---|---|---|---|"]
        lines += [f"| {NAMES[r['mode']]} | {pct(r['recall@1'])} | {pct(r['recall@3'])} | {pct(r['recall@6'])} | "
                  f"{r['mrr']:.2f} | {pct(r['doc_recall@6'])} |" for r in rt]
        lines.append("")
    if at:
        lines += ["## Answers", "",
                  "| Mode | Overall | Answerable correct | Wrong answer | False refusal | Refused when it should | Gold passage cited | Median latency | Tokens / question |",
                  "|---|---|---|---|---|---|---|---|---|"]
        lines += [f"| {NAMES[r['mode']]} | {pct(r['accuracy'])} | {pct(r['answerable_correct'])} | {pct(r['wrong'])} | "
                  f"{pct(r['false_refusals'])} | {pct(r['refusal_correct'])} | {pct(r['gold_cited'])} | "
                  f"{r['median_latency_s']:.1f} s | {r['mean_tokens']:.0f} |" for r in at]
        lines += ["", "\"Wrong answer\" is the number that matters most for a legal assistant: a false refusal is annoying, "
                  "a wrong answer can cost someone a deadline.", ""]
    lines += ["## Caveats", "",
              "- One labelled set, written from the same 12 documents the index holds. Small: one question is about "
              f"{100 / max(n_ans, 1):.0f} points of answerable accuracy.",
              "- \"Correct\" is a pattern match on the key fact (a number, a deadline, a key word), not a human grade of the whole answer.",
              "- Every kept claim already passed the word-for-word quote check, so unsupported quotes cannot appear; "
              "a claim can still be a correct quote that doesn't answer the question.", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", default=str(ROOT / "eval" / "questions.jsonl"))
    ap.add_argument("--answers", default="", help="comma-separated modes to answer with, e.g. hybrid,agent")
    ap.add_argument("--no-retrieval", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=1, help="questions answered at once; above 1 the latency includes queueing")
    ap.add_argument("--out", default="", help="write the results here and leave docs/EVAL.md alone")
    args = ap.parse_args()

    qs = load_questions(Path(args.questions))
    check_quotes(qs)
    qs = qs[: args.limit] if args.limit else qs
    titles = {d["id"]: d.get("title", d["id"]) for d in get_store().documents()}
    _memo_embed()

    rrows = [] if args.no_retrieval else retrieval(qs, titles)
    modes = [m for m in args.answers.split(",") if m]
    if bad := set(modes) - set(NAMES):
        raise SystemExit(f"unknown mode(s): {bad}")
    arows = answers(qs, modes, titles, args.workers) if modes else []
    rt, at = retrieval_table(rrows), answer_table(arows, modes)

    out = Path(args.out) if args.out else ROOT / "data" / "eval-results.json"
    out.write_text(json.dumps({"retrieval": rt, "answers": at, "retrieval_rows": rrows, "answer_rows": arows}, indent=1))
    md = report(qs, rt, at)
    if not args.out:
        (ROOT / "docs" / "EVAL.md").write_text(md)
    print("\n" + md)


if __name__ == "__main__":
    main()
