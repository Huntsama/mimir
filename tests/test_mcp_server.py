"""The MCP server exposes the three tools and maps Mimir's answer into a client-friendly shape (models faked)."""
import asyncio

import pytest

pytest.importorskip("mcp")
from mimir import mcp_server  # noqa: E402


def test_tools_are_listed():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"ask_belgian_rules", "search_passages", "list_documents"}


def test_answer_maps_citations(monkeypatch):
    fake = {"answer": "You can work 650 hours [S1].", "abstained": False, "warnings": [], "latency_s": 1.0,
            "usage": {"calls": 4, "tokens": 100},
            "claims": [{"text": "You can work 650 hours", "cites": ["S1"], "quotes": {"S1": ["650 hours"]}}],
            "sources": [{"title": "be-student-job-official", "page": None}]}
    monkeypatch.setattr(mcp_server, "ask", lambda q, mode: fake)
    out = mcp_server.ask_belgian_rules("How many hours?")
    assert out["claims"][0]["sources"][0] == {"marker": "S1", "document": "be-student-job-official", "page": None, "urls": [],
                                              "quotes": ["650 hours"]}
    assert out["model_calls"] == 4 and out["abstained"] is False


def test_bad_mode_is_refused():
    with pytest.raises(ValueError):
        mcp_server.ask_belgian_rules("x", mode="nope")
