"""Mimir as an MCP server, so an agent (Claude Desktop, Claude Code, any MCP client) can use it as a tool.

  python -m mimir.mcp_server            # stdio transport

Tools:
  ask_belgian_rules   full pipeline: an answer whose every claim carries its exact source quote, or no answer
  search_passages     retrieval only (no answer generation): the top passages for a query, with document titles
  list_documents      what the index holds, so the client knows the scope before asking

The answer tool returns Mimir's refusal as a normal result ("abstained": true): the calling agent should treat
that as "the documents don't say", not retry with another wording until something comes out.
"""
from mcp.server.fastmcp import FastMCP

from . import agent
from .store import get_store
from .workflow import ask, retrieve

mcp = FastMCP("mimir", instructions=(
    "Mimir answers questions about Belgian residence, work and commune rules from indexed official and firm documents. "
    "Every claim comes with its source quote. If 'abstained' is true the documents do not answer the question: "
    "say so to the user instead of guessing. Legal information, not legal advice."))

MODES = ("hybrid", "graph", "vector", "lexical", "agent")


def _titles():
    return {d["id"]: d.get("title", d["id"]) for d in get_store().documents()}


@mcp.tool()
def ask_belgian_rules(question: str, mode: str = "hybrid") -> dict:
    """Answer a question about Belgian residence permits, work permits, student jobs, commune registration or family
    rules, using only the indexed documents. mode: hybrid (default), graph, vector, lexical or agent."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    r = agent.ask(question) if mode == "agent" else ask(question, mode)
    sources = r["sources"]
    claims = []
    for c in r["claims"]:
        cites = []
        for m in c["cites"]:
            if m.startswith("S") and 0 < int(m[1:]) <= len(sources):
                s = sources[int(m[1:]) - 1]
                cites.append({"marker": m, "document": s["title"], "page": s.get("page"), "urls": s.get("urls", []),
                              "quotes": c["quotes"].get(m, [])})
            else:
                cites.append({"marker": m})
        claims.append({"text": c["text"], "sources": cites})
    return {"answer": r["answer"], "abstained": r["abstained"], "claims": claims, "warnings": r["warnings"],
            "latency_s": r["latency_s"], "model_calls": r["usage"]["calls"]}


@mcp.tool()
def search_passages(query: str, mode: str = "hybrid") -> list[dict]:
    """Return the passages Mimir would give its model for this query (no answer is generated).
    mode: hybrid (default), graph, vector or lexical."""
    if mode not in MODES[:4]:
        raise ValueError(f"mode must be one of {', '.join(MODES[:4])}")
    state = {"question": query, "query": query, "mode": mode, "keywords": [], "attempts": 0, "warnings": [], "chunks": []}
    titles = _titles()
    return [{"document": titles.get(c["doc_id"], c["doc_id"]), "page": c.get("page"), "found_by": c["via"],
             "text": c["text"]} for c in retrieve(state)["chunks"]]


@mcp.tool()
def list_documents() -> list[dict]:
    """The documents in Mimir's index (title and source file)."""
    return [{"title": d.get("title"), "source": d.get("source")} for d in get_store().documents()]


if __name__ == "__main__":
    mcp.run()
