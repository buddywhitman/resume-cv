"""Agent memory (mem0) on the edge Postgres, in its own `mem0` schema.

Local embeddings (fastembed, BAAI/bge-small-en-v1.5, 384 dims) so no hosted model key is needed.
Connection: MEM0_DATABASE_URL (see .env). The `mem0` schema is separate from the app's tables.

    from mem0_store import memory
    memory().add("Prefers dark mode and concise answers", user_id="pulkit", infer=False)
    memory().search("how should answers look?", filters={"user_id": "pulkit"})
"""
import functools
import os

from dotenv import load_dotenv

load_dotenv()
# httpx cannot parse this machine's IPv6 entries in NO_PROXY (::1, fd00::/8) and fails on import.
# Local model and database calls never need the proxy, so the list is reduced for this process.
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "localhost,127.0.0.1"
# mem0 telemetry posts to PostHog; this machine's certificate chain rejects it. Off by default.
os.environ.setdefault("MEM0_TELEMETRY", "False")
# This machine sends HTTPS through a local inspection proxy whose CA Python does not trust by
# default. Trust that CA (when present) so model calls verify, instead of disabling verification.
_PROXY_CA = os.path.expanduser("~/.mitmproxy/mitmproxy-ca-cert.pem")
if os.path.exists(_PROXY_CA):
    os.environ.setdefault("SSL_CERT_FILE", _PROXY_CA)
    os.environ.setdefault("REQUESTS_CA_BUNDLE", _PROXY_CA)


@functools.lru_cache(maxsize=1)
def memory():
    from mem0 import Memory
    url = os.environ["MEM0_DATABASE_URL"]
    # The LLM is used for infer=True (mem0's fact extraction). infer=False stores raw notes without it.
    return Memory.from_config({
        "vector_store": {"provider": "pgvector", "config": {
            "connection_string": url, "collection_name": "memories",
            "embedding_model_dims": 384, "minconn": 1, "maxconn": 4}},
        "embedder": {"provider": "fastembed", "config": {
            "model": "BAAI/bge-small-en-v1.5", "embedding_dims": 384}},
        # Groq (openai/gpt-oss-120b) through its OpenAI-compatible endpoint; GROQ_API_KEY in .env.
        "llm": {"provider": "openai", "config": {
            "model": "openai/gpt-oss-120b", "api_key": os.environ.get("GROQ_API_KEY", ""),
            "openai_base_url": "https://api.groq.com/openai/v1", "max_tokens": 1024}},
    })
