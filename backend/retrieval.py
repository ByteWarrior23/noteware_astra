import logging
import re
import time
from collections import defaultdict
from functools import lru_cache
from threading import RLock

import chromadb
import numpy as np
from cachetools import LRUCache
from google.genai import types
from rank_bm25 import BM25Plus

from config import model_path, settings
from database import get_parent_chunks_by_ids, list_all_documents
from key_pool import KEY_POOL
from llm import gemini_client

logger = logging.getLogger(__name__)
index_lock = RLock()
embedding_cache = LRUCache(maxsize=settings.EMBED_CACHE_MAXSIZE)


@lru_cache(maxsize=1)
def collection():
    client = chromadb.PersistentClient(path=settings.CHROMA_DIR)
    return client.get_or_create_collection(
        name="notewave_knowledge",
        metadata={"hnsw:space": "cosine"},
        embedding_function=None,
    )


encoder_lock = RLock()


def encoder():
    # An upload arriving during startup must not create a second model.
    with encoder_lock:
        return _load_encoder()


@lru_cache(maxsize=1)
def _load_encoder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model_path(settings.LOCAL_EMBEDDING_MODEL))


@lru_cache(maxsize=1)
def cross_encoder():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(model_path(settings.RERANKER_MODEL), max_length=512)


def embedding_model():
    if settings.EMBEDDING_PROVIDER == "local":
        return settings.LOCAL_EMBEDDING_MODEL
    return f"{settings.EMBEDDING_MODEL}:{settings.EMBEDDING_DIM}"


def embed_batch(texts, api_key, query):
    if settings.EMBEDDING_PROVIDER == "local":
        return encoder().encode(texts, normalize_embeddings=True, show_progress_bar=False)

    config = types.EmbedContentConfig(
        output_dimensionality=settings.EMBEDDING_DIM,
        task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
    )
    for key in KEY_POOL.candidates(api_key):
        try:
            result = gemini_client(key).models.embed_content(
                model=settings.EMBEDDING_MODEL, contents=texts, config=config
            )
            return [embedding.values for embedding in result.embeddings]
        except Exception as error:
            logger.warning("Embedding request failed: %s", type(error).__name__)
    raise RuntimeError("Gemini embeddings unavailable. Check the model and API key.")


def embed_texts(texts, api_key=None, query=False):
    keys = [(embedding_model(), query, text) for text in texts]
    with index_lock:
        vectors = {key: embedding_cache[key] for key in keys if key in embedding_cache}
    missing = [key for key in dict.fromkeys(keys) if key not in vectors]
    if settings.EMBEDDING_PROVIDER == "local":
        missing.sort(key=lambda key: len(key[2]))
    for start in range(0, len(missing), 32):
        batch = missing[start:start + 32]
        values = embed_batch([key[2] for key in batch], api_key, query)
        array = np.asarray(values, dtype=np.float32)
        dimension = settings.EMBEDDING_DIM
        if settings.EMBEDDING_PROVIDER == "local":
            dimension = encoder().get_embedding_dimension()
        if array.shape != (len(batch), dimension) or not np.isfinite(array).all():
            raise RuntimeError("Invalid embedding batch or vector dimension.")
        vectors.update(zip(batch, array.tolist()))
    with index_lock:
        embedding_cache.update(vectors)
    return [vectors[key] for key in keys]


def write_vectors(chunks, vectors):
    db = collection()
    existing = db.peek(1)
    if existing["ids"] and existing["metadatas"][0].get("embedding_model") != embedding_model():
        raise RuntimeError("Embedding model changed. Reindex into a fresh Chroma and SQL directory.")
    for start in range(0, len(chunks), 100):
        batch = chunks[start:start + 100]
        db.upsert(
            ids=[chunk["id"] for chunk in batch],
            documents=[chunk["text"] for chunk in batch],
            metadatas=[dict(chunk["metadata"], embedding_model=embedding_model()) for chunk in batch],
            embeddings=vectors[start:start + len(batch)],
        )
    sparse_index.cache_clear()


def remove_vectors(document_id):
    where = {"document_id": document_id}
    collection().delete(where=where)
    sparse_index.cache_clear()
    if collection().get(where=where, limit=1)["ids"]:
        raise RuntimeError("Vector deletion incomplete. Retry deletion.")


def tokens(text):
    return re.findall(r"\w+", text.casefold())


@lru_cache(maxsize=8)
def sparse_index(document_ids):
    data = collection().get(where={"document_id": {"$in": list(document_ids)}})
    chunks = []
    corpus = []
    for cid, text, meta in zip(data["ids"], data["documents"], data["metadatas"]):
        words = tokens(text)
        if words:
            corpus.append(words)
            chunks.append(dict(id=cid, text=text, metadata=meta))
    return chunks, BM25Plus(corpus) if corpus else None


def keyword_search(query, document_ids, limit):
    chunks, index = sparse_index(document_ids)
    if not index:
        return []
    words = set(tokens(query))
    scores = index.get_scores(list(words))
    ranked = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    matches = []
    for index_number in ranked:
        if words.intersection(index.doc_freqs[index_number]):
            matches.append(chunks[index_number])
            if len(matches) == limit:
                break
    return matches


def dense_search(query, document_ids, limit, api_key=None):
    result = collection().query(
        query_embeddings=embed_texts([query], api_key, query=True),
        where={"document_id": {"$in": list(document_ids)}},
        n_results=limit,
    )
    hits = []
    for cid, text, meta, distance in zip(result["ids"][0], result["documents"][0],
                                          result["metadatas"][0], result["distances"][0]):
        if meta.get("embedding_model") != embedding_model():
            raise RuntimeError("Reindex required: embedding models differ.")
        hits.append(dict(id=cid, text=text, metadata=meta, score=1 - distance))
    return hits


def reciprocal_rank_fusion(dense, sparse, k=settings.RRF_K):
    scores = defaultdict(float)
    chunks = {}
    for results in (dense, sparse):
        for rank, item in enumerate(results, 1):
            cid = item["id"]
            chunks.setdefault(cid, item)
            scores[cid] += 1 / (k + rank)
    ordered = sorted(chunks, key=scores.get, reverse=True)
    return [dict(chunks[cid], rrf_score=scores[cid]) for cid in ordered]


def rerank(query, candidates, limit):
    if not candidates or not settings.RERANKER_ENABLED:
        return candidates[:limit]
    try:
        scores = cross_encoder().predict([(query, item["text"]) for item in candidates], batch_size=16)
    except Exception:
        logger.exception("Reranking unavailable. Keeping fused order.")
        return candidates[:limit]
    ranked = [dict(item, cross_score=float(score)) for item, score in zip(candidates, scores)]
    return sorted(ranked, key=lambda item: item["cross_score"], reverse=True)[:limit]


def token_count(text):
    if settings.EMBEDDING_PROVIDER == "local":
        return len(encoder().tokenizer.encode(text, add_special_tokens=False, verbose=False))
    return len(re.findall(r"\w{1,4}|[^\w\s]", text))


def pack_context(passages, budget=None):
    remaining = settings.CONTEXT_TOKENS if budget is None else budget
    parents = get_parent_chunks_by_ids([item["metadata"]["parent_id"] for item in passages])
    blocks, sources = [], []
    seen = set()
    for item in passages:
        meta = item["metadata"]
        pid = meta["parent_id"]
        text = item["text"]
        if pid in seen or text in seen:
            continue
        parent = parents.get(pid, {}).get("text", text)
        start = parent.find(text)
        excerpt = parent[max(0, start - 140):start + len(text) + 140] if start >= 0 else text
        name = meta["source_filename"]
        section = meta["section_heading"]
        page = meta["page_number"] if meta["file_type"] == "pdf" else None
        number = len(blocks) + 1
        location = f"page {page}" if page else section
        label = f"[{number}] {name}, {location}"
        block = f"{label}\n{excerpt}"
        if token_count(block) + 2 > remaining:
            block = f"{label}\n{text}"
        cost = token_count(block) + 2
        if cost > remaining:
            continue
        remaining -= cost
        seen.update([pid, text])
        blocks.append(block)
        sources.append(dict(number=number, filename=name, page=page, section=section,
                            chunk_id=item["id"], excerpt=text))
    return "\n\n".join(blocks), sources


def hybrid_retrieve(query, api_key=None, filename_filter=None):
    start = time.perf_counter()
    documents = list_all_documents()
    ids = tuple(doc["document_id"] for doc in documents
                if not filename_filter or filename_filter in (doc["name"], doc["document_id"]))
    if not ids:
        raise LookupError("No matching document. Upload a document first.")
    limit = settings.TOP_K_CANDIDATES
    sparse = keyword_search(query, ids, limit)
    try:
        dense = dense_search(query, ids, limit, api_key)
    except Exception as error:
        if not sparse:
            raise
        logger.warning("Using keyword search only: %s", type(error).__name__)
        dense = []
    fused = reciprocal_rank_fusion(dense, sparse)
    before_rerank = time.perf_counter()
    passages = rerank(query, fused, settings.TOP_K_FINAL)
    rerank_ms = (time.perf_counter() - before_rerank) * 1000
    context, sources = pack_context(passages)
    timings = {"rerank_ms": rerank_ms, "total_retrieval_ms": (time.perf_counter() - start) * 1000}
    return dict(context=context, passages=passages, sources=sources, timings=timings,
                semantic_count=len(dense), bm25_count=len(sparse), fused_count=len(fused))
