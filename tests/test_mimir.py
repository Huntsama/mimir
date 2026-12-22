"""Offline tests: the LLM and embedding calls are replaced by deterministic fakes."""
import dataclasses
import hashlib
import json
import re
import zipfile

import httpx
import numpy as np
import pytest

from mimir import ingest, llm, store as store_mod, workflow
from mimir.ingest import Chunk, chunk_pages, chunk_text, norm
from mimir.store import MemoryStore


def fake_embed(texts, kind="passage"):
    """Bag-of-words hashing embedding: texts sharing words get high cosine similarity."""
    m = np.zeros((len(texts), 64), np.float32)
    for i, t in enumerate(texts):
        for w in norm(t).split():
            m[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)


def fake_chat(messages, max_tokens=1024, temperature=0.2, model=None):
    system, user = messages[0]["content"], messages[-1]["content"]
    if "knowledge graph" in system and "extract" in system:
        if "Python" in user:
            return json.dumps({"entities": [{"name": "Alice", "type": "Person"}, {"name": "Python", "type": "Skill"}],
                               "relations": [{"source": "Alice", "target": "Python", "type": "HAS_SKILL",
                                              "quote": "Alice writes Python services"}]})
        return json.dumps({"entities": [{"name": "Bob", "type": "Person"}, {"name": "Payroll", "type": "Skill"}],
                           "relations": [{"source": "Bob", "target": "Payroll", "type": "HAS_SKILL",
                                          "quote": "Bob runs payroll"}]})
    if "List the key terms" in system:
        return '{"entities": ["Python"]}' if "python" in user.lower() else '{"entities": []}'
    if "enough to answer" in system:
        return '{"sufficient": true}'
    if "You audit" in system:
        return json.dumps({"verdicts": [{"id": i + 1, "supported": True, "relevant": True}
                                        for i in range(len(re.findall(r"^\d+\. ", user, re.M)))]})
    # Answer: one claim quoting the first 20 characters of S1, citing F1 when facts were given.
    quote = re.search(r"\[S1\] (?:\(page: [^)]*\) )?(.{20})", user)
    return json.dumps({"claims": [{"text": "Alice knows Python [S9].",
                                   "sources": [{"id": "S1", "quote": quote[1]}] if quote else [],
                                   "facts": ["F1"] if "[F1]" in user else []}]})


@pytest.fixture
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "embed", fake_embed)
    monkeypatch.setattr(llm, "chat", fake_chat)
    s = MemoryStore(tmp_path)
    monkeypatch.setattr(store_mod, "_store", s)
    (tmp_path / "a.txt").write_text("Alice writes Python services for the data platform.")
    (tmp_path / "b.txt").write_text("Bob runs payroll and benefits administration.")
    ingest.ingest_file(s, tmp_path / "a.txt")
    ingest.ingest_file(s, tmp_path / "b.txt")
    return s


def test_chunking_respects_size_and_overlap():
    text = " ".join(f"Sentence number {i} is here." for i in range(200))
    chunks = chunk_text(text, "d", size=300, overlap=50)
    assert len(chunks) > 5
    assert all(len(c.text) <= 300 + 60 for c in chunks)
    assert chunks[1].text[:20] in chunks[0].text  # overlap carried over


def test_chunking_hard_splits_run_on_text():
    chunks = chunk_text("x" * 2500, "d", size=1000, overlap=100)
    assert [len(c.text) for c in chunks] == [1000, 1000, 700]


def test_norm_ignores_case_and_punctuation():
    assert norm("  Microsoft-Excel ") == "microsoft excel"


def test_parse_json_tolerates_fences_and_prose():
    assert llm.parse_json('Sure!\n```json\n{"a": [1, 2]}\n```') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        llm.parse_json("no json here")
    assert llm.parse_json('{"claims": [1], "x": "a", "claims": [], "x": "b"}') == {"claims": [1], "x": "a"}


def test_ingest_builds_graph(mem):
    st = mem.stats()
    assert st["documents"] == 2 and st["relations"] == 2


def test_extraction_drops_entities_with_no_usable_name(monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda m, **kw: '{"entities": [{"name": "--", "type": "Law"}, {"name": "GDPR", "type": "Law"}]}')
    assert [e["name"] for e in ingest.extract(Chunk("d:0", "d", 0, "text")).entities] == ["GDPR"]


def test_snapshot_roundtrip(mem, tmp_path):
    again = MemoryStore(tmp_path)
    assert again.stats() == mem.stats()
    q = fake_embed(["Python"])[0]
    assert again.search_chunks(q, 1)[0][0]["text"] == mem.search_chunks(q, 1)[0][0]["text"]


def test_neighborhood_hops(mem):
    nodes, edges = mem.neighborhood(["python"], hops=1)
    assert {n["key"] for n in nodes} == {"python", "alice"}
    assert edges[0]["type"] == "HAS_SKILL"


def test_rrf_rewards_agreement():
    s = workflow._rrf(["a", "b"], ["b", "c"])
    assert s["b"] > s["a"] > s["c"]


def test_workflow_cites_graph_facts_in_order(mem):
    r = workflow.ask("Who writes Python?")
    assert r["explanation"]["reasoning_path"][0]["type"] == "HAS_SKILL"
    assert [t["step"] for t in r["trace"]] == ["analyze", "retrieve", "grade", "generate", "verify"]


def test_workflow_vector_mode_skips_graph(mem):
    r = workflow.ask("What does Alice write?", mode="vector")
    assert r["facts"] == [] and all(s["via"] == "vector" for s in r["sources"])
    assert "grade" not in [t["step"] for t in r["trace"]]


def test_api_validation_and_upload_auth(mem):
    from fastapi.testclient import TestClient
    from mimir.api import app
    c = TestClient(app)
    assert c.get("/api/health").json()["status"] == "ok"
    assert c.post("/api/ask", json={"question": "x", "mode": "graph"}).status_code == 422
    assert c.post("/api/ask", json={"question": "hello there", "mode": "sql"}).status_code == 422
    assert c.post("/api/ingest", files={"file": ("a.txt", b"hi")}).status_code == 401
    doc = mem.documents()[0]["id"]
    assert c.get(f"/api/recommend?doc_id={doc}").status_code == 200
    assert c.get("/api/recommend?doc_id=nope").status_code == 404


def test_upload_does_not_block_other_requests(mem, monkeypatch):
    import asyncio
    import time
    from mimir import api
    monkeypatch.setattr(api, "settings", dataclasses.replace(api.settings, admin_token="t"))
    monkeypatch.setattr(api, "ingest_file", lambda store, path: time.sleep(0.5) or {"doc_id": "x"})
    done = []

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://t") as c:
            async def upload():
                await c.post("/api/ingest", files={"file": ("a.txt", b"hi")}, headers={"X-Admin-Token": "t"})
                done.append("upload")

            async def health():
                await asyncio.sleep(0.1)
                await c.get("/api/health")
                done.append("health")
            await asyncio.gather(upload(), health())
    asyncio.run(run())
    assert done == ["health", "upload"]


# ---------- claims, extraction and storage ---------------------------------------------

CHUNKS = [{"text": "Alice writes Python services for the data platform."}, {"text": "Bob runs payroll."}]
FACTS = [{"source": "Alice", "type": "HAS_SKILL", "target": "Python"}]


def claim(text, sources=(), facts=()):
    return {"text": text, "sources": [{"id": i, "quote": q} for i, q in sources], "facts": list(facts)}


def test_valid_claim_keeps_validated_markers_only():
    kept, rejected = workflow.validate_claims(
        {"claims": [claim("Alice uses Python [S7].", [("S1", "writes  PYTHON services")], ["F1"])]}, CHUNKS, FACTS)
    assert rejected == 0 and [c["text"] for c in kept] == ["Alice uses Python."] and kept[0]["cites"] == ["S1", "F1"]
    assert kept[0]["quotes"] == {"S1": ["writes  PYTHON services"]}


@pytest.mark.parametrize("bad", [
    claim("Fabricated source.", [("S3", "Alice manages the CFO team")]),  # S3 does not exist
    claim("Fabricated quote.", [("S1", "Alice manages the CFO team")]),  # not in the passage
    claim("Quote too short.", [("S1", "Alice")]),
    claim("Words changed.", [("S1", "Alice writes Java services")]),
    claim("Fabricated fact.", facts=["F2"]),
    claim("No citation at all."),
    claim("Graph fact only, no passage quote.", facts=["F1"]),
    "not a claim",
])
def test_invalid_claims_are_rejected(bad):
    assert workflow.validate_claims({"claims": [bad]}, CHUNKS, FACTS) == ([], 1)


def test_mislabelled_quote_is_moved_to_the_passage_that_contains_it():
    kept, rejected = workflow.validate_claims({"claims": [claim("Bob runs payroll.", [("S1", "Bob runs payroll")])]}, CHUNKS, FACTS)
    assert rejected == 0 and kept[0]["cites"] == ["S2"] and kept[0]["quotes"] == {"S2": ["Bob runs payroll"]}


def test_quote_check_ignores_punctuation_but_not_words():
    assert ingest.quoted("Oracle databases and AWS.\ninfrastructure, equipped", "Oracle databases and AWS infrastructure")
    assert not ingest.quoted("Oracle databases and AWS infrastructure", "Oracle databases and GCP infrastructure")


def test_partially_invalid_answer_keeps_valid_claims():
    raw = {"claims": [claim("Bob runs payroll.", [("S2", "Bob runs payroll")]), claim("Made up.", [("S1", "no such words here")])]}
    kept, rejected = workflow.validate_claims(raw, CHUNKS, FACTS)
    assert rejected == 1 and [c["text"] for c in kept] == ["Bob runs payroll."] and kept[0]["cites"] == ["S2"]
    assert workflow.validate_claims("garbage", CHUNKS, FACTS) == ([], 1)


def test_rejected_claims_abstain_with_warning(mem, monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda m, **kw: fake_chat(m) if "claims" not in m[0]["content"]
                        else json.dumps({"claims": [claim("Invented.", [("S1", "words that are not in any passage")])]}))
    r = workflow.ask("What does Alice write?", mode="vector")
    assert r["abstained"] and r["answer"] == workflow.NO_ANSWER and r["warnings"]


def test_no_evidence_abstains_without_calling_the_model(mem, monkeypatch):
    def chat(messages, **kw):
        assert "claims" not in messages[0]["content"], "answer model called without evidence"
        return fake_chat(messages)
    monkeypatch.setattr(llm, "chat", chat)
    r = workflow.ask("zebra giraffe", mode="lexical")
    assert r["abstained"] and r["sources"] == [] and r["answer"] == workflow.NO_ANSWER


def scripted_chat(*replies):
    calls = []

    def chat(messages, **kw):
        calls.append(messages)
        reply = replies[len(calls) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply
    return chat, calls


def test_extraction_retries_once_and_drops_unquoted_relations(monkeypatch):
    good = json.dumps({"entities": [{"name": "Alice", "type": "Person"}, {"name": "Python", "type": "Skill"},
                                    {"name": "Spark", "type": "Technology"}],
                       "relations": [{"source": "Alice", "target": "Python", "type": "HAS_SKILL",
                                      "quote": "Alice writes Python services"},
                                     {"source": "Alice", "target": "Spark", "type": "USES", "quote": "Alice loves Spark daily"},
                                     {"source": "Alice", "target": "Python", "type": "USES"}]})
    chat, calls = scripted_chat("not json", good)
    monkeypatch.setattr(llm, "chat", chat)
    ex = ingest.extract(Chunk("d:0", "d", 0, "Alice writes Python services for the data platform."))
    assert len(calls) == 2 and "Return only one JSON object" in calls[1][-1]["content"]
    assert [(r["target"], r["type"]) for r in ex.relations] == [("Python", "HAS_SKILL")]


def test_extraction_fails_closed_after_two_malformed_replies(monkeypatch):
    chat, calls = scripted_chat('{"entities": "oops"}', "still not json")
    monkeypatch.setattr(llm, "chat", chat)
    ex = ingest.extract(Chunk("d:0", "d", 0, "Alice writes Python."))
    assert len(calls) == 2 and ex.entities == [] and ex.relations == []


def test_extraction_provider_failure_propagates(monkeypatch):
    chat, calls = scripted_chat(httpx.ConnectError("down"))
    monkeypatch.setattr(llm, "chat", chat)
    with pytest.raises(httpx.ConnectError):
        ingest.extract(Chunk("d:0", "d", 0, "Alice writes Python."))
    assert len(calls) == 1  # no schema retry on a provider error


def test_bm25_ranks_exact_terms_and_ignores_no_overlap(mem):
    assert mem.search_text("Who runs payroll?", 5)[0][0]["text"].startswith("Bob")
    assert mem.search_text("zebra giraffe", 5) == []
    assert mem.search_text("who is the", 5) == []  # stopwords only
    from mimir.store import tokens
    assert tokens("Gestion de la paie, SQL-Server") == ["gestion", "de", "la", "paie", "sql", "server"]


def test_hybrid_and_lexical_modes(mem):
    r = workflow.ask("Who runs payroll?", mode="hybrid")
    assert "grade" in [t["step"] for t in r["trace"]]
    assert any("lexical" in s["via"] for s in r["sources"])
    r = workflow.ask("Who runs payroll?", mode="lexical")
    assert r["facts"] == [] and {s["via"] for s in r["sources"]} == {"lexical"}
    assert "grade" not in [t["step"] for t in r["trace"]]


def test_chunk_pages_never_cross_pages():
    pages = [(1, " ".join(f"Page one sentence {i}." for i in range(80))), (2, "Page two only.")]
    chunks = chunk_pages(pages, "d")
    assert [c.idx for c in chunks] == list(range(len(chunks)))
    assert chunks[-1].page == 2 and chunks[-1].text == "Page two only."
    assert all("two" not in c.text for c in chunks if c.page == 1)


def test_docx_is_read_with_the_standard_library(tmp_path):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f'<w:p><w:r><w:t>{t}</w:t></w:r><w:r><w:t xml:space="preserve"> more</w:t></w:r></w:p>' for t in ("First", "Second"))
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>')
    assert ingest.load_text(tmp_path / "a.docx") == ([(None, "First more\n\nSecond more")], False)
    (tmp_path / "bad.docx").write_bytes(b"not a zip")
    with pytest.raises(ValueError):
        ingest.load_text(tmp_path / "bad.docx")


def test_duplicate_content_is_skipped_and_changed_file_replaced(mem, tmp_path):
    (tmp_path / "copy.txt").write_text((tmp_path / "a.txt").read_text())
    assert ingest.ingest_file(mem, tmp_path / "copy.txt")["duplicate"]
    (tmp_path / "a.txt").write_text("Alice now leads the Kubernetes migration.")
    assert ingest.ingest_file(mem, tmp_path / "a.txt")["replaced"]
    st = mem.stats()
    assert st["documents"] == 2 and st["relations"] == 1  # Alice's old Python relation went with the old version
    assert "python" not in mem.entities and mem.search_text("python", 5) == []


def test_delete_document_removes_orphans_only(mem):
    bob = next(d["id"] for d in mem.documents() if d["title"] == "b")
    assert mem.delete_document(bob) and not mem.delete_document(bob)
    assert {"bob", "payroll"}.isdisjoint(mem.entities) and {"alice", "python"} <= set(mem.entities)
    assert mem.stats()["relations"] == 1 and all(c["doc_id"] != bob for c in mem.chunks.values())
    mem.save()
    assert MemoryStore(mem.path).stats() == mem.stats()


def test_api_delete_requires_admin_and_ask_accepts_each_mode(mem, monkeypatch):
    from fastapi.testclient import TestClient
    from mimir import api
    monkeypatch.setattr(api, "settings", dataclasses.replace(api.settings, admin_token="secret"))
    c = TestClient(api.app)
    doc = mem.documents()[0]["id"]
    assert c.delete(f"/api/documents/{doc}").status_code == 401
    assert c.delete(f"/api/documents/{doc}", headers={"X-Admin-Token": "wrong"}).status_code == 401
    assert c.delete("/api/documents/nope", headers={"X-Admin-Token": "secret"}).status_code == 404
    assert c.delete(f"/api/documents/{doc}", headers={"X-Admin-Token": "secret"}).json() == {"deleted": doc}
    for mode in ("hybrid", "lexical"):
        assert c.post("/api/ask", json={"question": "Who runs payroll?", "mode": mode}).status_code == 200


def test_repeated_claims_are_merged():
    raw = {"claims": [claim("Bob runs payroll.", [("S2", "Bob runs payroll")]), claim("Bob runs payroll.", facts=["F1"])]}
    kept, rejected = workflow.validate_claims(raw, CHUNKS, FACTS)
    assert rejected == 0 and [c["text"] for c in kept] == ["Bob runs payroll."] and kept[0]["cites"] == ["S2", "F1"]


def test_claim_needs_a_passage_quote_even_when_merged_entries_cite_facts():
    raw = {"claims": [claim("Alice knows Python.", facts=["F1"]), claim("Alice knows Python.", facts=["F1"])]}
    assert workflow.validate_claims(raw, CHUNKS, FACTS) == ([], 2)


@pytest.mark.parametrize("text, meta", [
    ("Inburgering is not mentioned in [S1].", True),
    ("The provided sources do not say whether Antwerp requires it.", True),
    ("The fee is not specified in the provided passages.", True),
    ("There is no information about the integration course.", True),
    ("Le document ne mentionne pas ce cours.", True),
    ("The 650 hours do not include holiday work.", False),
    ("EU citizens do not need a work permit.", False),
    ("The fee is not refunded if the application is refused.", False),
])
def test_meta_refusal_detection(text, meta):
    assert workflow.is_meta_refusal(text) is meta


def test_claim_about_what_the_sources_do_not_say_is_an_abstention(mem, monkeypatch):
    def chat(messages, **kw):
        if "claims" not in messages[0]["content"]:
            return fake_chat(messages)
        quote = re.search(r"\[S1\] (.{20})", messages[-1]["content"])[1]
        return json.dumps({"claims": [claim("Inburgering is not mentioned in [S1].", [("S1", quote)])]})
    monkeypatch.setattr(llm, "chat", chat)
    r = workflow.ask("Do I have to take the inburgering course?", mode="vector")
    assert r["abstained"] and r["answer"] == workflow.NO_ANSWER and r["claims"] == []


class Reply:
    status_code = 200
    def raise_for_status(self): pass
    def json(self): return {"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 7}}


def fake_provider(monkeypatch, post):
    monkeypatch.setattr(llm, "settings", type("S", (), {"nvidia_api_key": "k", "nvidia_base_url": "http://x", "chat_model": "m"})())
    monkeypatch.setattr(llm._client, "post", post)
    monkeypatch.setattr(llm, "MIN_INTERVAL", 0)


def test_usage_counts_calls_and_tokens_per_question(monkeypatch):
    fake_provider(monkeypatch, lambda *a, **k: Reply())
    usage = llm.start_usage()
    llm.chat([{"role": "user", "content": "hi"}])
    llm.chat([{"role": "user", "content": "again"}])
    assert usage == {"calls": 2, "tokens": 14}
    assert llm.start_usage() == {"calls": 0, "tokens": 0}  # a new question starts from zero


# ---------- the verify step ----------------------------------------------------------

def auditor(verdicts):
    """fake_chat, except that the audit replies with the given text."""
    return lambda m, **kw: verdicts if "You audit" in m[0]["content"] else fake_chat(m)


def test_verify_drops_a_real_quote_that_does_not_support_the_claim(mem, monkeypatch):
    # The Tokyo bug: the quote is in the passage, so the mechanical check passes; only the audit can catch it.
    monkeypatch.setattr(llm, "chat", auditor('{"verdicts": [{"id": 1, "supported": false, "relevant": true}]}'))
    r = workflow.ask("What is the capital of Japan?", mode="vector")
    assert r["abstained"] and r["answer"] == workflow.NO_ANSWER and "did not state" in r["warnings"][0]


def test_verify_drops_off_topic_claims_without_warning(mem, monkeypatch):
    monkeypatch.setattr(llm, "chat", auditor('{"verdicts": [{"id": 1, "supported": true, "relevant": false}]}'))
    r = workflow.ask("What does Alice write?", mode="vector")
    assert r["abstained"] and r["warnings"] == []


def test_question_about_another_country_is_refused_without_searching(mem):
    r = workflow.ask("What does Alice write in Germany?")
    assert r["abstained"] and r["sources"] == [] and r["answer"] == workflow.NO_ABROAD
    assert [t["step"] for t in r["trace"]] == ["analyze", "verify"]


@pytest.mark.parametrize("question, abroad", [
    ("What is the minimum salary for a Blue Card in Germany?", True),
    ("How long do I have to register after arriving in the Netherlands?", True),
    ("I am a German citizen moving to Belgium. How long do I have to register?", False),
    ("Can I move from France to Brussels?", False),
    ("Can a student from Spain work here?", False),
    ("How do I end a legal cohabitation?", False),
])
def test_about_another_country(question, abroad):
    assert workflow.about_another_country(question) is abroad


@pytest.mark.parametrize("reply", ["not json at all", '{"verdicts": "yes"}', '["a list"]', '{"verdicts": []}'])
def test_verify_withholds_the_answer_when_it_cannot_tell(mem, monkeypatch, reply):
    monkeypatch.setattr(llm, "chat", auditor(reply))
    assert workflow.ask("What does Alice write?", mode="vector")["abstained"]


def test_extraction_cache_survives_a_killed_run(mem, tmp_path, monkeypatch):
    cache = ingest.ExtractionCache(tmp_path / "c.jsonl")
    chunk = Chunk("d:0", "d", 0, "Alice writes Python services for the data platform.")
    first = cache.extract(chunk)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: pytest.fail("cached chunk called the model"))
    assert ingest.ExtractionCache(tmp_path / "c.jsonl").extract(chunk).relations == first.relations


def test_index_from_another_embedding_model_is_refused(mem, monkeypatch):
    mem.embed_model = "some/other-model"
    monkeypatch.setattr(store_mod, "_store", None)
    monkeypatch.setattr(store_mod, "MemoryStore", lambda: mem)
    with pytest.raises(RuntimeError, match="--reembed"):
        store_mod.get_store()
    assert store_mod._store is None


def test_transport_errors_are_retried(monkeypatch):
    calls = []
    def post(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow")
        return Reply()
    fake_provider(monkeypatch, post)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    assert llm.chat([{"role": "user", "content": "hi"}]) == "ok" and len(calls) == 2


def test_parse_json_repairs_the_missing_brace_after_a_quote():
    # A real reply: three of nine answers ended like this, which lost every claim in them.
    reply = '{"claims": [{"text": "A", "sources": [{"id": "S1", "quote": "first"}]}, {"text": "B", "sources": [{"id": "S1", "quote": "say \\"hi\\"!"]}]}'
    claims = llm.parse_json(reply)["claims"]
    assert [c["text"] for c in claims] == ["A", "B"] and claims[1]["sources"][0]["quote"] == 'say "hi"!'


def test_parse_json_still_rejects_other_broken_json():
    with pytest.raises(ValueError):
        llm.parse_json('{"claims": [{"text": "A"')


# ---------- agent mode -------------------------------------------------------------------------

from mimir import agent  # noqa: E402


def agent_chat(*decisions):
    """The agent's decisions come from the list; every other call (answer, verify) uses fake_chat."""
    seen = []

    def chat(messages, **kw):
        if "You research one question" in messages[0]["content"]:
            seen.append(messages[-1]["content"])
            d = decisions[min(len(seen), len(decisions)) - 1]
            return d if isinstance(d, str) else json.dumps(d)
        return fake_chat(messages, **kw)
    return chat, seen


def agent_steps(r):
    return [(t["tool"], t.get("error")) for t in r["trace"] if t["step"] == "agent"]


def test_agent_chooses_tools_and_answers_from_what_it_found(mem, monkeypatch):
    chat, seen = agent_chat({"tool": "search_keywords", "input": "Python"}, {"tool": "answer", "input": ""})
    monkeypatch.setattr(llm, "chat", chat)
    r = agent.ask("Who writes Python?")
    assert agent_steps(r) == [("search_keywords", None), ("answer", None)]
    assert "Alice writes Python" in seen[1]  # the model read the search result before deciding to stop
    assert not r["abstained"] and r["sources"][0]["via"] == "keywords"
    assert [t["step"] for t in r["trace"]][-2:] == ["generate", "verify"]


def test_agent_graph_search_adds_facts(mem, monkeypatch):
    chat, _ = agent_chat({"tool": "search_graph", "input": "Python"}, {"tool": "answer"})
    monkeypatch.setattr(llm, "chat", chat)
    r = agent.ask("Who writes Python?")
    assert r["facts"] and r["facts"][0]["type"] == "HAS_SKILL"


def test_agent_repeated_search_is_refused(mem, monkeypatch):
    same = {"tool": "search_meaning", "input": "Python"}
    chat, seen = agent_chat(same, same, {"tool": "answer"})
    monkeypatch.setattr(llm, "chat", chat)
    r = agent.ask("Who writes Python?")
    assert agent_steps(r) == [("search_meaning", None), ("search_meaning", "repeated"), ("answer", None)]
    assert "already run" in seen[2]


def test_agent_that_stops_without_searching_gets_one_search(mem, monkeypatch):
    chat, _ = agent_chat({"tool": "answer"})
    monkeypatch.setattr(llm, "chat", chat)
    r = agent.ask("Who writes Python?")
    assert agent_steps(r)[-1] == ("search_meaning", None) and r["sources"]


def test_agent_stops_after_two_unusable_replies(mem, monkeypatch):
    chat, seen = agent_chat("not json", {"tool": "delete_everything"})
    monkeypatch.setattr(llm, "chat", chat)
    r = agent.ask("Who writes Python?")
    assert len(seen) == 3  # chat_json retries unparseable output once, then the second decision
    assert [e for _, e in agent_steps(r)][:2] == ["not a tool", "not a tool"]


def test_agent_steps_are_capped(mem, monkeypatch):
    chat, seen = agent_chat(*({"tool": "search_meaning", "input": f"query {i}"} for i in range(9)))
    monkeypatch.setattr(llm, "chat", chat)
    agent.ask("Who writes Python?")
    assert len(seen) == agent.MAX_STEPS


def test_agent_refuses_another_country_without_searching(mem, monkeypatch):
    chat, seen = agent_chat({"tool": "search_meaning", "input": "x"})
    monkeypatch.setattr(llm, "chat", chat)
    r = agent.ask("What is the minimum salary for a Blue Card in Germany?")
    assert r["abstained"] and not seen and r["answer"] == workflow.NO_ABROAD


def test_api_accepts_agent_mode(mem, monkeypatch):
    from fastapi.testclient import TestClient
    from mimir.api import app
    chat, _ = agent_chat({"tool": "search_keywords", "input": "Python"}, {"tool": "answer"})
    monkeypatch.setattr(llm, "chat", chat)
    r = TestClient(app).post("/api/ask", json={"question": "Who writes Python?", "mode": "agent"})
    assert r.status_code == 200 and r.json()["mode"] == "agent"


def test_passages_know_the_page_they_start_on():
    def c(i, text):
        return {"id": f"d:{i}", "doc_id": "d", "idx": i, "text": text}
    got = store_mod.page_urls([
        c(2, "still the visa page. Source: https://x.be/en/study/renewal The applicant has 15 days."),
        c(1, "The applicant has 30 days."), c(0, "Source: https://x.be/en/study/first-visa Apply at the embassy."),
        c(3, "The receipt is given."), {"id": "e:0", "doc_id": "e", "idx": 0, "text": "No page line here."}])
    first, renewal = "https://x.be/en/study/first-visa", "https://x.be/en/study/renewal"
    assert got == {"d:0": [first], "d:1": [first], "d:2": [first, renewal], "d:3": [renewal], "e:0": []}
    assert store_mod.page_words(first) == "en study first visa"


def test_keyword_search_answers_when_embeddings_are_down(mem, monkeypatch):
    def down(texts, kind="passage"):
        raise httpx.HTTPStatusError("DEGRADED", request=None, response=None)
    monkeypatch.setattr(llm, "embed", down)
    r = workflow.ask("Who writes Python services?", "hybrid")
    assert not r["abstained"] and r["sources"][0]["via"] == "lexical"
    assert r["warnings"].count(workflow.NO_MEANING) == 1


def test_official_wording_is_searched_next_to_the_question(mem):
    state = {"question": "Who gets people their salary?", "query": "Who gets people their salary?", "mode": "lexical", "warnings": []}
    assert workflow.retrieve(dict(state))["chunks"] == []
    found = workflow.retrieve({**state, "queries": ["payroll administration"]})["chunks"]
    assert [c["text"][:3] for c in found] == ["Bob"]


def test_another_model_verifies_the_answer(mem, monkeypatch):
    used = {}

    def chat(messages, **kw):
        used["verify" if "You audit" in messages[0]["content"] else "other"] = kw.get("model")
        return fake_chat(messages)
    monkeypatch.setattr(llm, "chat", chat)
    workflow.ask("Who knows Python?")
    assert used == {"verify": workflow.settings.verify_model, "other": None}
    assert workflow.settings.verify_model != workflow.settings.chat_model
