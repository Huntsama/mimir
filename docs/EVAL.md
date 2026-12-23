# Mimir evaluation

## Answers, keyword search only (22 Dec 2026)

Answers by `nvidia/nemotron-3-ultra-550b-a55b`, verified by `nvidia/nemotron-3.5-super-vl-120b-a12b`, top 12 passages.
The hosted embedding models were down, so the run used keyword search. One run.

| Held-out set, `eval/test.jsonl` (30 answerable, 14 to refuse) | Result |
|---|---|
| Overall correct | **95%** |
| Answerable: correct | **97%** |
| Answerable: wrong answer | **0%** |
| Answerable: refused although the answer was there | **3%** |
| Must refuse: refused | **93%** |
| Gold passage cited | **93%** |
| Tokens / question | 4299 |

"Wrong answer" is the number that matters most for a legal assistant: a false refusal is annoying, a wrong answer can
cost someone a deadline.

The 29 answers counted as correct were also read against their gold quotes. The two misses: a refusal on the family tie
a non-EU pupil needs (the documents state it), and a vague answer on the language level for citizenship (they do not).

On the 64 questions in `eval/questions.jsonl`, 92% of answerable questions were correct, 8% wrong, and all 16 that
must be refused were refused, also on keywords only. Those questions guided the design, so that is a tuning score, and
it was measured just before the rule that the question's own top 3 passages always stay in. None of the four wrong
answers cited the gold passage, and a separate search check did not find it in the top 12 for any of them.

Not measured yet: full search, run-to-run spread, and latency (questions ran side by side).

## Retrieval (1 Dec 2026)

Is the passage that holds the answer among the passages given to the model? Measured on the 64 questions in
`eval/questions.jsonl` (48 answerable, 16 that must be refused), embeddings `nvidia/nemotron-3.5-embed-1b`. Retrieval
is deterministic: repeated runs gave the same table. Regenerate with `python scripts/eval.py`.

| Search mode | Recall@1 | Recall@3 | Recall@6 | MRR | Right document in top 6 |
|---|---|---|---|---|---|
| Everything | 69% | 88% | 92% | 0.78 | 100% |
| Graph + meaning | 69% | 88% | 90% | 0.77 | 100% |
| Meaning only | 69% | 88% | 94% | 0.78 | 100% |
| Keywords only | 42% | 62% | 71% | 0.53 | 90% |

## Caveats

- Two small labelled sets, written from the same 12 documents the index holds. One question is 2 to 3 points of
  answerable accuracy.
- One answer run. The chat model does not answer identically twice, so another run can differ by several points.
- "Correct" is a pattern match on the key fact (a number, a deadline, a key word), not a human grade of the whole answer.
- Every kept claim already passed the word-for-word quote check, so unsupported quotes cannot appear. A claim can still
  be a real quote about a neighbouring rule: the long-term-residence period given for citizenship, the standard Flanders
  salary threshold given to someone under 30. The quote check cannot catch this, so the verify step judges each claim
  against its evidence and the question.
