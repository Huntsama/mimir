# Mimir

Mimir answers questions about Belgian commune procedures, residence and work rules, using only the documents it has indexed. Every claim in an answer shows the exact words of its source, and if the documents don't say, Mimir says that instead of guessing.

A wrong answer about a residence permit can cost someone a deadline, so the design goal is to make unsupported claims hard to show. It gives legal information with citations, not legal advice.

![An answer in Mimir: each claim with its quote, and the source passage open with the quote highlighted](docs/answer.png)

**Status: working end to end, evaluated twice; full search on version 2 is still to be measured.** It runs locally over 12 English documents (368 passages, 1,550 entities, 1,403 relations). Details on every step, design decision and setting are in [docs/DETAILS.md](docs/DETAILS.md).

## How it works

Documents are prepared once: passages, vectors, and a knowledge graph whose every relation carries a quote found word for word in its passage. Questions then run through a small [LangGraph](https://github.com/langchain-ai/langgraph) state machine:

```mermaid
flowchart LR
    Q[Question] --> A[analyze]
    A --> R[retrieve]
    R --> G[grade]
    G -- evidence too thin, once --> R
    G --> W[generate]
    W --> V[verify]
    V --> Ans[Answer with sources,<br/>or no answer]
    A -- about another country --> Ans
```

`analyze` also rewords the question the way official pages would ("asylum" becomes "international protection"). `retrieve` merges vector, knowledge-graph and keyword search, and carries on with keywords alone if the embedding service is down. `generate` writes claims with exact quotes, and code drops any claim whose quote isn't in a retrieved passage. `verify` is a different model that drops claims the evidence doesn't state or that don't answer the question.

## How well it works

**Latest check (22 Dec 2026).** Version 2 uses a larger model to answer, a different one to verify, and tells both which official page each passage comes from. Old and new versions answered 44 new questions, written before the changes, with keyword search only because the embedding service was down:

| One run, keyword search only | Before | After |
|---|---|---|
| Answerable questions correct (30) | 22 (73%) | 29 (97%) |
| Wrong answers | 2 | 0 |
| Refused although the answer was there | 6 | 1 |
| Must-refuse questions refused (14) | 11 (79%) | 13 (93%) |

It is one run on a small set, and full search has not been measured on this version yet.

### First version, full search (1 Dec 2026)

Measured on 64 held-out questions (48 answerable, 16 that must be refused) in `eval/questions.jsonl`. They were drafted from the same 12 documents, and the answer step was run three times (the model does not answer identically twice), so treat them as a first reading, not a benchmark. Full tables: [docs/EVAL.md](docs/EVAL.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme-retrieval-dark.png">
  <img alt="Gold passage in the top 6: meaning only 94%, everything 92%, graph plus meaning 90%, keywords only 71%; the three vector modes tie at 69% top 1 and 88% top 3" src="docs/img/readme-retrieval-light.png">
</picture>

Plain vector search finds the gold passage in the top 6 for 94% of questions; adding the knowledge graph and keywords gives 92%. That gap is one question, so the graph adds nothing measurable to retrieval here. Keywords alone reach 71%.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme-outcomes-dark.png">
  <img alt="Three runs pooled. Answerable questions: 116 of 144 answers correct, 10 refused although the answer was there, 18 wrong. Must-refuse questions: 37 of 48 refused, 11 answered" src="docs/img/readme-outcomes-light.png">
</picture>

Over three runs, 81% of answerable questions get a correct answer (77 to 83% per run) and 12% get a wrong one (10 to 15%); of the questions it should refuse, it refuses 77% (69 to 81%). The wrong answers came with quotes that passed the quote check: each quote is real, but about a neighbouring rule (the long-term-residence period given for citizenship, the standard salary threshold given to someone under 30). A question takes about 10 seconds at the median and about 5,900 tokens.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme-kinds-dark.png">
  <img alt="Outcomes per question kind over three runs: eligibility questions give 10 of the 18 wrong answers; not in the documents 10 refused, 8 answered; numbers 43 of 48 correct" src="docs/img/readme-kinds-light.png">
</picture>

The errors cluster: eligibility questions ("can I, as a ...") give 10 of the 18 wrong answers over three runs, and almost half the questions whose answer is not in the documents get answered anyway. These errors led to the changes in the latest version.

## Run it

Requires Python 3.12 and an [NVIDIA API key](https://build.nvidia.com/).

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt        # OCR also needs the tesseract binary
cp .env.example .env                       # set NVIDIA_API_KEY
python scripts/check_personal_data.py      # review any hits before sending text to a hosted model
python scripts/ingest.py corpus            # about 90 minutes on the free tier; safe to stop and rerun
uvicorn mimir.api:app --port 8080          # open http://localhost:8080
python -m pytest -q                        # offline tests, models are faked
```

The index in `data/` isn't in the repository. More commands (smoke test, evaluation, re-embedding) and all settings: [docs/DETAILS.md](docs/DETAILS.md#run-it).

**From an agent:** `python -m mimir.mcp_server` serves the same pipeline as an [MCP](https://modelcontextprotocol.io) server with three tools (`ask_belgian_rules`, `search_passages`, `list_documents`); a refusal comes back as `abstained: true`, not an error. Setup in [docs/DETAILS.md](docs/DETAILS.md#use-it-from-an-agent-mcp).

## Limits

- **Small, self-written evaluation**: 64 and 44 questions drafted from the corpus, "correct" is a pattern match on the key fact.
- **Coverage**: mostly official English explanatory pages; most Belgian statutes have no English text.
- **The checks can miss**: a real quote about the wrong rule passes the quote check, so catching it depends on `verify`.
- **Rules change**: required documents and fees vary by commune. Check the cited source and your commune.

The full list (country check, speed, Neo4j, sharing terms) is in [docs/DETAILS.md](docs/DETAILS.md#limits).

## License

Code and documentation: [MIT](LICENSE). The corpus texts belong to their publishers; see [corpus/SOURCES.md](corpus/SOURCES.md).
