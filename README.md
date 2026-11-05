# Mimir

Mimir answers questions about Belgian commune procedures, residence and work rules, using only the documents it has indexed. Every claim in an answer shows the exact words of its source, and if the documents don't say, Mimir says that instead of guessing.

A wrong answer about a residence permit can cost someone a deadline, so the design goal is to make unsupported claims hard to show. It gives legal information with citations, not legal advice.

![An answer in Mimir: each claim with its quote, and the source passage open with the quote highlighted](docs/answer.png)

**Status: working end to end, not evaluated.** It runs locally over 12 English documents (368 passages, 1,550 entities, 1,403 relations). No accuracy numbers exist yet. See [Testing](#testing) and [Limits](#limits).

## How it works

Documents are prepared once. Questions then run through a small [LangGraph](https://github.com/langchain-ai/langgraph) state machine:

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

| Step | What it does | Model call |
|---|---|---|
| `analyze` | Pulls out key terms. Code refuses questions about another country's rules. | Chat |
| `retrieve` | Runs three searches and merges them with Reciprocal Rank Fusion: vector similarity, knowledge graph, BM25 keywords. | Embedding |
| `grade` | Asks if the evidence looks sufficient. If not, it rewrites the query and searches once more, keeping both sets of evidence. | Chat |
| `generate` | Writes up to 8 claims, each with an exact quote. Code drops any claim whose quote isn't in a retrieved passage. | Chat |
| `verify` | A separate model pass drops claims the evidence doesn't state, or that don't answer the question. If its reply is unclear, the claim is withheld. | Chat |

Indexing (`scripts/ingest.py`) reads PDF, DOCX or text, with OCR for scans, and splits it into overlapping passages. A model then extracts entities and relations. A relation is kept only if it comes with a quote found word for word in its passage.

## Design decisions

These came from failures seen while testing it, not from a plan:

- **Two checks, because a real quote can prove nothing.** With only the quote check, Mimir answered "Tokyo is the capital of Japan" with quotes copied from Belgian passages. The quotes existed, so they passed. `verify` was added to catch this.
- **Code where a rule can be written down.** Belgian salary figures were being presented as Germany's. Stricter prompts did not fix it: 4 of 5 questions about other countries still got through, and the model could not reliably name the country when asked. A short country list in code now handles the listed cases and costs no model call.
- **Rank fusion, not weighted scores.** Cosine and BM25 scores aren't on the same scale. Reciprocal Rank Fusion uses only ranks, so it needs no tuning data.
- **Saved progress during indexing.** Extraction is slow and rate limited, so finished passages go to a cache and a stopped run carries on where it left off. Calls run one at a time, because on the free tier parallel calls were slower and ran out of retries.
- **Refusing a mismatched index.** The app won't search vectors made by a different embedding model. Two models can produce the same vector size, so the search would run and silently return nonsense.

## Run it

Requires Python 3.12 and an [NVIDIA API key](https://build.nvidia.com/).

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt        # OCR also needs the tesseract binary
cp .env.example .env                       # set NVIDIA_API_KEY
python scripts/check_personal_data.py      # review any hits before sending text to a hosted model
python scripts/ingest.py corpus            # about 90 minutes on the free tier; safe to stop and rerun
uvicorn mimir.api:app --port 8080          # open http://localhost:8080
```

The index in `data/` isn't in the repository, so a fresh clone needs the indexing step. Rerunning it skips unchanged files and replaces edited ones.

Other commands:

```bash
python -m pytest -q                        # offline tests, models are faked
python scripts/smoke.py                    # live check against the real models; uses API quota
python scripts/ingest.py --reembed         # after changing MIMIR_EMBED_MODEL; keeps the extracted graph
python scripts/fetch_corpus.py /tmp/x      # re-download the source documents
```

Don't index and ask questions at the same time, because they share the API rate limit.

### Settings

Environment variables, read from `.env`. The full list is in `mimir/config.py`.

| Variable | Default | Purpose |
|---|---|---|
| `NVIDIA_API_KEY` | | Required for indexing and questions |
| `MIMIR_ADMIN_TOKEN` | | Required to upload or remove documents in the app; without it, both are refused |
| `MIMIR_CHAT_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` | Extraction and answers |
| `MIMIR_EMBED_MODEL` | `nvidia/nemotron-3-embed-1b` | Vectors |
| `MIMIR_BACKEND` | `memory` | `memory` or `neo4j` |
| `MIMIR_TOP_K` | `6` | Passages per search |

For the personal-data check, copy `scripts/blocklist.example.txt` to `scripts/blocklist.txt` (git-ignored) and list the names that must never reach a hosted model.

## Project layout

| Path | Contents |
|---|---|
| `mimir/workflow.py` | The answer workflow, its prompts and both claim checks. Start here. |
| `mimir/ingest.py` | Loading, chunking, fact extraction, the quote check |
| `mimir/store.py` | Graph, vectors and BM25, with memory and Neo4j backends |
| `mimir/llm.py` | The NVIDIA client: pacing, retries, JSON parsing, batching |
| `mimir/api.py` | FastAPI endpoints |
| `web/` | The app: Ask, Documents and Graph views |
| `scripts/` | Indexing, the live check, the personal-data check, corpus download |
| `corpus/` | Indexed documents; `corpus/SOURCES.md` lists where each came from |
| `corpus-later/` | Downloaded but not indexed: French statutes, the Constitution, EU directives |

## Testing

- **Offline tests** (`pytest`) fake the models and cover the checks, chunking, retrieval, storage and API.
- **Live smoke test** (`scripts/smoke.py`) asks 16 real questions: 11 with answers looked up by hand in the corpus, and 5 it must refuse.

The smoke test passes, but **it isn't an accuracy measure**. Bugs were fixed against those same questions until they passed, so it only shows that the system runs end to end and catches regressions. A real evaluation needs a larger labelled set kept apart from debugging. The four search modes in the app (everything, graph and meaning, meaning only, keywords only) exist so that set can measure what the graph adds.

## Limits

- **Not evaluated.** Nobody has measured answer quality, or whether the knowledge graph improves on plain vector search.
- **Coverage.** Most Belgian statutes have no English text, so the index is mainly official explanatory pages. Salary thresholds and the minimum wage come from secondary sources, marked in `corpus/SOURCES.md`.
- **The checks can miss.** `verify` uses the same model that wrote the claim, so their errors may correlate. Answers vary between runs and can include true claims that weren't asked for.
- **The country check is a fixed list.** It can refuse a question that only mentions a listed country ("My wife lives in Morocco, how can she join me?"). Countries not on the list rely on `verify`.
- **Speed.** The free API tier throttles even one call at a time, so a question takes from about 15 seconds to over 2 minutes.
- **Neo4j and Docker are untested.** `Neo4jStore` and `docker-compose.yml` exist, but neither has been run. The default in-memory backend is the one that has been tested.
- **Rules change.** Required documents and fees vary by commune, and sources can go out of date. Check the cited source and your commune.
- **Sharing.** Reuse terms of the websites and firm summaries haven't been checked, so check them before publishing the corpus or an index built from it. The index also contains names from public contact pages.

## Next

1. Evaluate with a labelled question set across the four search modes.
2. Index the waiting English documents, then the French statutes.
3. Use a different model for `verify`, so the two checks fail independently.
