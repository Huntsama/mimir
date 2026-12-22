# Mimir: details

The parts of the [README](../README.md) that don't fit on the front page: each workflow step, the design decisions, all commands and settings, the project layout, testing and the full list of limits. Evaluation tables are in [EVAL.md](EVAL.md).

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
| `analyze` | Pulls out key terms and rewords the question in 2 or 3 official phrasings. Code refuses questions about another country's rules. | Chat |
| `retrieve` | Runs three searches and merges them with Reciprocal Rank Fusion: vector similarity, knowledge graph, BM25 keywords. The best 3 passages for the question as asked always stay in. If embeddings are unavailable, keywords alone, with a warning. | Embedding |
| `grade` | Asks if the evidence looks sufficient. If not, it rewrites the query and searches once more, keeping both sets of evidence. | Chat |
| `generate` | Writes up to 8 claims, each with an exact quote. Code drops any claim whose quote isn't in a retrieved passage. | Chat |
| `verify` | A different model drops claims the evidence doesn't state, or that don't answer the question. If its reply is unclear, the claim is withheld. | Chat |

Indexing (`scripts/ingest.py`) reads PDF, DOCX or text, with OCR for scans, and splits it into overlapping passages. A model then extracts entities and relations. A relation is kept only if it comes with a quote found word for word in its passage.

## Design decisions

These came from failures seen while testing it, not from a plan:

- **Two checks, because a real quote can prove nothing.** With only the quote check, Mimir answered "Tokyo is the capital of Japan" with quotes copied from Belgian passages. The quotes existed, so they passed. `verify` was added to catch this.
- **Code where a rule can be written down.** Belgian salary figures were being presented as Germany's. Stricter prompts did not fix it: 4 of 5 questions about other countries still got through, and the model could not reliably name the country when asked. A short country list in code now handles the listed cases and costs no model call.
- **Rank fusion, not weighted scores.** Cosine and BM25 scores aren't on the same scale. Reciprocal Rank Fusion uses only ranks, so it needs no tuning data.
- **Saved progress during indexing.** Extraction is slow and rate limited, so finished passages go to a cache and a stopped run carries on where it left off. Calls run one at a time, because on the free tier parallel calls were slower and ran out of retries.
- **Every passage carries its page.** The corpus files join many web pages. Cut into passages, "the applicant has 15 days" (commune) and "30 days" (embassy) looked like the same rule. The page address now goes into keyword search and both prompts, and the app links to it.
- **Official wording, next to the asker's.** People write "asylum", the pages say "international protection". On the 64-question set, page context and rewording raised keyword recall@6 from 71% to 83%.
- **Two different models.** The first model approved claims about the wrong procedure, including its own. A larger model now answers and another one verifies.
- **Keyword search as the fallback.** On 22 Dec 2026 both hosted embedding models went down, and every mode except keywords stopped working. Search now continues without them and says so.
- **Refusing a mismatched index.** The app won't search vectors made by a different embedding model. Two models can produce the same vector size, so the search would run and silently return nonsense.

## Run it

The index in `data/` isn't in the repository, so a fresh clone needs the indexing step. Rerunning it skips unchanged files and replaces edited ones.

Other commands:

```bash
python -m pytest -q                        # offline tests, models are faked
python scripts/smoke.py                    # live check against the real models; uses API quota
python scripts/eval.py --answers hybrid    # held-out evaluation -> docs/EVAL.md; uses API quota
python scripts/readme_figures.py           # README figures from data/eval-results.json; needs matplotlib, no API calls
python scripts/ingest.py --reembed         # after changing MIMIR_EMBED_MODEL; keeps the extracted graph
python scripts/fetch_corpus.py /tmp/x      # re-download the source documents
```

Don't index and ask questions at the same time, because they share the API rate limit.

### Docker

The image holds the code, not the index. Build the index first (`python scripts/ingest.py corpus`), then mount `data/`:

```bash
docker build -t mimir .
docker run --env-file .env -p 8080:8080 -v "$PWD/data:/app/data" mimir   # in-memory backend
```

The container runs as uid 1000, so `data/` must be writable by that user for uploads to be saved. It runs one uvicorn worker, because the in-memory index lives in the process: a second worker would hold its own copy and miss uploads made through the first.

`docker compose up` starts Neo4j and the app with `MIMIR_BACKEND=neo4j`. Neo4j starts empty; load the snapshot from the host with `NEO4J_URI=bolt://localhost:7687 python scripts/ingest.py --to-neo4j`.

### Use it from an agent (MCP)

`python -m mimir.mcp_server` runs Mimir as an [MCP](https://modelcontextprotocol.io) server over stdio, with three tools: `ask_belgian_rules` (a cited answer, or `abstained: true`), `search_passages` (retrieval only) and `list_documents`. For Claude Code:

```bash
claude mcp add mimir -- /path/to/mimir/.venv/bin/python -m mimir.mcp_server
```

A refusal comes back as a normal result, so the calling agent can tell the user the documents don't say, instead of rewording the question until something comes out.

### Settings

Environment variables, read from `.env`. The full list is in `mimir/config.py`.

| Variable | Default | Purpose |
|---|---|---|
| `NVIDIA_API_KEY` | | Required for indexing and questions |
| `MIMIR_ADMIN_TOKEN` | | Required to upload or remove documents in the app; without it, both are refused |
| `MIMIR_CHAT_MODEL` | `nvidia/nemotron-3-ultra-550b-a55b` | Extraction and answers |
| `MIMIR_VERIFY_MODEL` | `nvidia/nemotron-3.5-super-vl-120b-a12b` | Checks the answer; a different model from the one that wrote it |
| `MIMIR_EMBED_MODEL` | `nvidia/nemotron-3.5-embed-1b` | Vectors |
| `MIMIR_BACKEND` | `memory` | `memory` or `neo4j` |
| `MIMIR_TOP_K` | `12` | Passages per search |

For the personal-data check, copy `scripts/blocklist.example.txt` to `scripts/blocklist.txt` (git-ignored) and list the names that must never reach a hosted model.

## Project layout

| Path | Contents |
|---|---|
| `mimir/workflow.py` | The answer workflow, its prompts and both claim checks. Start here. |
| `mimir/ingest.py` | Loading, chunking, fact extraction, the quote check |
| `mimir/store.py` | Graph, vectors and BM25, with memory and Neo4j backends |
| `mimir/llm.py` | The NVIDIA client: pacing, retries, JSON parsing, batching |
| `mimir/api.py` | FastAPI endpoints |
| `mimir/mcp_server.py` | The same pipeline as MCP tools for agents |
| `eval/` | Two question sets, `questions.jsonl` (tuning) and `test.jsonl` (held out): question, expected fact, gold document and quote, or "must refuse" |
| `web/` | The app: Ask, Documents and Graph views |
| `scripts/` | Indexing, the live check, the personal-data check, corpus download, evaluation, README figures |
| `corpus/` | Indexed documents; `corpus/SOURCES.md` lists where each came from |
| `corpus-later/` | Downloaded but not indexed: French statutes, the Constitution, EU directives |

## Testing

- **Offline tests** (`pytest`) fake the models and cover the checks, chunking, retrieval, storage and API.
- **Live smoke test** (`scripts/smoke.py`) asks 16 real questions: 11 with answers looked up by hand in the corpus, and 5 it must refuse.
- **Evaluation** (`scripts/eval.py`) has two sets. `eval/questions.jsonl` (64) was held out for the first version, and its failures then guided the second, so it is now a tuning set. `eval/test.jsonl` (44) was written before those changes and is the held-out one. Results: [EVAL.md](EVAL.md).

The smoke test passes, but **it isn't an accuracy measure**. Bugs were fixed against those same questions until they passed, so it only shows that the system runs end to end and catches regressions. That is why the evaluation set is kept apart from debugging. The four search modes in the app (everything, graph and meaning, meaning only, keywords only) exist so that set can measure what the graph adds.

## Limits

- **Small, self-written evaluation.** The 64 questions were drafted from the same 12 documents the index holds, and the answer scores are the mean of three runs. One question is about 2 points of answerable accuracy, and 13 of the 64 questions changed outcome between runs. See [EVAL.md](EVAL.md).
- **Coverage.** Most Belgian statutes have no English text, so the index is mainly official explanatory pages. Salary thresholds and the minimum wage come from secondary sources, marked in `corpus/SOURCES.md`.
- **The checks can miss.** A real quote about the wrong rule passes the quote check, so catching it depends on `verify`. Answers vary between runs and can include true claims that weren't asked for.
- **The country check is a fixed list.** It can refuse a question that only mentions a listed country ("My spouse lives in Morocco, how can they join me?"). Countries not on the list rely on `verify`.
- **Speed.** The free API tier throttles even one call at a time, so the time per question varies. In the three evaluation runs of 1 Dec the median was 10 seconds and the slowest question took 47 seconds; in the 15 Nov run one question took 224 seconds. Questions refused by the country check return in 1 to 2 seconds.
- **Neo4j and Docker are untested.** `Neo4jStore` and `docker-compose.yml` exist, but neither has been run. The default in-memory backend is the one that has been tested.
- **Rules change.** Required documents and fees vary by commune, and sources can go out of date. Check the cited source and your commune.
- **Sharing.** Only government and EU texts are in this repository; third-party summaries are downloaded by `scripts/fetch_corpus.py` and not redistributed (see `corpus/SOURCES.md`). Do not publish a built index. The index also contains names from public contact pages.

## Next

1. Measure this version with full search, three runs on each set, and decide whether `grade` earns its model call.
2. Index the waiting English documents, then the French statutes.
