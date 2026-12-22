"""Runtime settings, read once from environment variables (and .env if present)."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    nvidia_api_key: str = os.getenv("NVIDIA_API_KEY", "")
    nvidia_base_url: str = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
    chat_model: str = os.getenv("MIMIR_CHAT_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
    # Checks the answer. A different model from the one that wrote it, so the two do not share the same blind spots.
    verify_model: str = os.getenv("MIMIR_VERIFY_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
    # Replaced nemotron-3-embed-1b, which NVIDIA retired on 23 Nov 2026.
    # Vectors of different models cannot be mixed: after changing this, run scripts/ingest.py --reembed.
    embed_model: str = os.getenv("MIMIR_EMBED_MODEL", "nvidia/nemotron-3.5-embed-1b")
    # "memory" = NetworkX + NumPy snapshot on disk; "neo4j" = Neo4j graph + native vector index.
    backend: str = os.getenv("MIMIR_BACKEND", "memory")
    index_dir: Path = Path(os.getenv("MIMIR_INDEX_DIR", str(ROOT / "data" / "index")))
    neo4j_uri: str = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user: str = os.getenv("NEO4J_USER", "neo4j")
    neo4j_password: str = os.getenv("NEO4J_PASSWORD", "")
    chunk_size: int = int(os.getenv("MIMIR_CHUNK_SIZE", "1200"))
    chunk_overlap: int = int(os.getenv("MIMIR_CHUNK_OVERLAP", "200"))
    top_k: int = int(os.getenv("MIMIR_TOP_K", "12"))
    graph_hops: int = int(os.getenv("MIMIR_GRAPH_HOPS", "2"))
    admin_token: str = os.getenv("MIMIR_ADMIN_TOKEN", "")
    max_upload_mb: int = int(os.getenv("MIMIR_MAX_UPLOAD_MB", "20"))


settings = Settings()
