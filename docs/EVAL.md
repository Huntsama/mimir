# Mimir evaluation

Run 2026-12-01: 64 held-out questions in `eval/questions.jsonl` (48 answerable, 16 that must be refused), chat model
`nvidia/nemotron-3.5-lightning-30b-a3b`, embeddings `nvidia/nemotron-3.5-embed-1b`, top 6 passages.
The answer step was run **three times**: the chat model does not answer identically twice, and 13 of the 64 questions
changed outcome between runs, so one run is not enough to quote a number. Regenerate with `python scripts/eval.py`
(one run; copy `data/eval-results.json` aside between runs), then
`python scripts/readme_figures.py run1.json run2.json run3.json` for the pooled figures.

## Retrieval

Is the passage that holds the answer among the passages given to the model? Retrieval is deterministic: the three runs
gave the same table, and so did the 15 Nov run with the previous embedding model (`nemotron-3-embed-1b`, retired by
NVIDIA on 23 Nov 2026).

| Search mode | Recall@1 | Recall@3 | Recall@6 | MRR | Right document in top 6 |
|---|---|---|---|---|---|
| Everything | 69% | 88% | 92% | 0.78 | 100% |
| Graph + meaning | 69% | 88% | 90% | 0.77 | 100% |
| Meaning only | 69% | 88% | 94% | 0.78 | 100% |
| Keywords only | 42% | 62% | 71% | 0.53 | 90% |

## Answers (full workflow, "Everything" retrieval)

| | Run 1 | Run 2 | Run 3 | **Mean (range)** |
|---|---|---|---|---|
| Overall correct | 83% | 78% | 78% | **80% (78-83)** |
| Answerable: correct | 83% | 81% | 77% | **81% (77-83)** |
| Answerable: wrong answer | 10% | 15% | 12% | **12% (10-15)** |
| Answerable: refused although the answer was there | 6% | 4% | 10% | **7% (4-10)** |
| Must refuse: refused | 81% | 69% | 81% | **77% (69-81)** |
| Gold passage cited | 83% | 83% | 79% | **82% (79-83)** |
| Median latency | 10.0 s | 10.3 s | 10.1 s | 10.1 s |
| Tokens / question | 5944 | 5682 | 5971 | ~5900 |

"Wrong answer" is the number that matters most for a legal assistant: a false refusal is annoying, a wrong answer can
cost someone a deadline.

Compared with the single run of 15 Nov (79% correct, 10% wrong, 75% refused when it should): within the run-to-run
spread above. Since then, claims need a verified passage quote (a graph fact alone no longer counts), and an answer that
only says what the sources do not mention counts as a refusal (q55 is now refused in all three runs).

## Caveats

- One labelled set, written from the same 12 documents the index holds. Small: one question is about 2 points of
  answerable accuracy, and the run-to-run spread is 4 to 12 points depending on the row.
- "Correct" is a pattern match on the key fact (a number, a deadline, a key word), not a human grade of the whole answer.
- Every kept claim already passed the word-for-word quote check, so unsupported quotes cannot appear; a claim can still
  be a correct quote that doesn't answer the question.

## What the failures show

Over the three runs, 10 of the 18 wrong answers are eligibility questions ("can I, as a ..."), and of the 18 answers to
questions whose answer is not in the documents, 8 answered anyway. Read by hand, most wrong answers quote the documents
correctly but about a neighbouring rule: the long-term-residence period given for citizenship, the standard Flanders
salary threshold given to someone under 30. The quote check cannot catch this, because each quote is real. Next: a
verify step, run by a second model, that checks each claim concerns the same procedure and person as the question.
