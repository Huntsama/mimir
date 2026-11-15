# Mimir evaluation

Run 2026-11-15 09:07: 64 held-out questions in `eval/questions.jsonl` (48 answerable, 16 that must be refused), chat model `nvidia/nemotron-3.5-lightning-30b-a3b`, embeddings `nvidia/nemotron-3-embed-1b`, top 6 passages. Regenerate with `python scripts/eval.py`.

## Retrieval

Is the passage that holds the answer among the passages given to the model?

| Search mode | Recall@1 | Recall@3 | Recall@6 | MRR | Right document in top 6 |
|---|---|---|---|---|---|
| Everything | 69% | 88% | 92% | 0.77 | 100% |
| Graph + meaning | 69% | 88% | 90% | 0.77 | 100% |
| Meaning only | 69% | 88% | 94% | 0.78 | 100% |
| Keywords only | 42% | 62% | 71% | 0.53 | 90% |

## Answers

| Mode | Overall | Answerable correct | Wrong answer | False refusal | Refused when it should | Gold passage cited | Median latency | Tokens / question |
|---|---|---|---|---|---|---|---|---|
| Everything | 78% | 79% | 10% | 10% | 75% | 77% | 11.3 s | 6235 |

"Wrong answer" is the number that matters most for a legal assistant: a false refusal is annoying, a wrong answer can cost someone a deadline.

## Caveats

- One labelled set, written from the same 12 documents the index holds. Small: one question is about 2 points of answerable accuracy.
- "Correct" is a pattern match on the key fact (a number, a deadline, a key word), not a human grade of the whole answer.
- Every kept claim already passed the word-for-word quote check, so unsupported quotes cannot appear; a claim can still be a correct quote that doesn't answer the question.

## What the failures show

Every failure was read by hand. Most wrong answers quote the documents correctly but about a neighbouring rule:
the 5 years of long-term residence given for citizenship, the long-term-resident income given for family
reunification, the standard Flanders salary threshold given to someone under 30, Belgian registration rules given
for Berlin (the "another country" check matches country names, not cities). The quote check cannot catch this,
because each quote is real. Next: have the verify step (with a second model) check that each claim concerns the same
procedure and person as the question, add cities to the abroad check, and rerun this set.
