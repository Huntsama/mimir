"""Ingest a folder of documents into the configured store.

  python scripts/ingest.py corpus       # ingest the corpus folder (after scripts/check_personal_data.py)
  python scripts/ingest.py --reembed    # new embedding model: redo the vectors, keep the extracted graph
  python scripts/ingest.py --to-neo4j   # copy the memory snapshot into Neo4j
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mimir import llm  # noqa: E402
from mimir.config import settings  # noqa: E402
from mimir.ingest import SUPPORTED, ExtractionCache, entity_text, ingest_file  # noqa: E402
from mimir.store import MemoryStore, Neo4jStore, copy_memory_to_neo4j, get_store  # noqa: E402


def reembed(store: MemoryStore):
    chunks, keys = list(store.chunks), list(store.entities)
    store._cvec = dict(zip(chunks, llm.embed([store.chunks[c]["text"] for c in chunks], "passage")))
    store._evec = dict(zip(keys, llm.embed([entity_text(store.entities[k]) for k in keys], "passage")))
    store.save()
    print(f"Re-embedded {len(chunks)} passages and {len(keys)} entities with {settings.embed_model}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--reembed", action="store_true", help="redo all vectors with the configured embedding model")
    ap.add_argument("--to-neo4j", action="store_true", help="copy the memory snapshot into Neo4j")
    args = ap.parse_args()

    if args.reembed:
        reembed(MemoryStore())
        return
    if args.to_neo4j:
        mem = MemoryStore()
        copy_memory_to_neo4j(mem, Neo4jStore())
        print("Copied", mem.stats(), "to Neo4j")
        return

    store = get_store()
    cache = ExtractionCache(settings.index_dir.parent / "extraction-cache.jsonl")
    # Rerunnable: ingest_file skips unchanged files by content hash and replaces edited ones.
    # Smallest first: if the API limit stops a run, as many documents as possible are already saved.
    files = sorted((p for p in Path(args.folder).iterdir() if p.suffix.lower() in SUPPORTED and p.name != "SOURCES.md"),
                   key=lambda p: p.stat().st_size)
    for i, f in enumerate(files, 1):
        t0 = time.time()
        try:
            r = ingest_file(store, f, cache=cache)
            if not r.get("duplicate"):
                print(f"[{i}/{len(files)}] {f.name}: {r} in {time.time() - t0:.1f}s", flush=True)
        except Exception as e:
            print(f"[{i}/{len(files)}] {f.name}: FAILED {e}", flush=True)
    print("Done:", store.stats())


if __name__ == "__main__":
    main()
