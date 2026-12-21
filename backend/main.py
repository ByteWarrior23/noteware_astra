import hashlib
import json
import logging
import re
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

import database as db
import retrieval
from config import settings
from ingestion import create_parent_child_chunks, parse_document, warm_ocr
from key_pool import KEY_POOL
from llm import build_qa_prompt, invoke_llm, stream_llm, validate_key
from studios import TASKS, generate_studio
from tts import audio_to_base64, synthesize_line

logger = logging.getLogger(__name__)
upload_dir = Path(settings.UPLOAD_DIR)
workers = ThreadPoolExecutor(max_workers=3)
job_lock = threading.Lock()
jobs = {}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' data: https: blob:; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; "
            "font-src 'self' data:; "
            "connect-src 'self' http: https: ws: wss:; "
            "frame-ancestors 'none';"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

def sanitize_filename(filename: str) -> str:
    clean = Path(filename).name.strip()
    clean = re.sub(r"[^\w\s\.-]", "_", clean)
    clean = re.sub(r"\s+", "_", clean)
    if not clean or clean.startswith("."):
        clean = f"document_{clean.lstrip('.')}"
    return clean

def sanitize_html(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"<\s*script[^>]*>.*?<\s*/\s*script\s*>", "", text, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<\s*iframe[^>]*>.*?<\s*/\s*iframe\s*>", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"javascript\s*:", "blocked-js:", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"onerror\s*=", "blocked_event=", cleaned, flags=re.IGNORECASE)
    return cleaned


def warm_upload_models():
    loaders = [warm_ocr]
    if settings.EMBEDDING_PROVIDER == "local":
        loaders.insert(0, retrieval.encoder)
    for load in loaders:
        try:
            load()
        except Exception:
            logger.warning("Could not preload %s; will retry on demand", load.__name__)


@asynccontextmanager
async def lifespan(app):
    upload_dir.mkdir(parents=True, exist_ok=True)
    db.init_db()
    retrieval.collection()
    workers.submit(warm_upload_models)
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Production-grade AI Knowledge Hub and Hybrid RAG platform.",
    lifespan=lifespan,
)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS if settings.CORS_ORIGINS else ["*"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.exception_handler(LookupError)
def missing(request, error):
    return JSONResponse({"detail": "Document not found or not indexed."}, status_code=404)


@app.exception_handler(RuntimeError)
def unavailable(request, error):
    logger.warning("Request failed: %s", type(error).__name__)
    return JSONResponse({"detail": str(error)}, status_code=503)


class DocumentRequest(BaseModel):
    fileId: str | None = None
    filename: str | None = None
    api_key: str | None = None
    count: int = Field(default=5, ge=1, le=30)


class Message(BaseModel):
    role: Literal["assistant", "user"]
    content: str = Field(max_length=24000)


class ChatRequest(DocumentRequest):
    messages: list[Message] = Field(min_length=1, max_length=100)


class SearchQuery(DocumentRequest):
    query: str = Field(min_length=1, max_length=4000)


class KeyValidationRequest(BaseModel):
    api_key: str


class TTSRequest(BaseModel):
    text: str
    speaker: str = "Host"
    api_key: str | None = None


@app.get("/")
@app.get("/health")
@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "provider": {"mode": settings.LLM_PROVIDER, "model": settings.GEMINI_MODEL},
        "keys_configured": len(KEY_POOL.keys),
        "retrieval": {"vector_store": "ChromaDB", "chunks": retrieval.collection().count(),
                      "embedding_model": retrieval.embedding_model(), "reranker": settings.RERANKER_MODEL},
    }


@app.post("/validate-key")
@app.post("/api/validate-key")
def validate_key_endpoint(request: KeyValidationRequest):
    if not validate_key(request.api_key):
        raise HTTPException(401, "Could not validate the Gemini key and model.")
    return {"status": "Connected", "model": settings.GEMINI_MODEL}


def stored_file(doc):
    return upload_dir / (doc["document_id"] + Path(doc["name"]).suffix)


def remove_storage(doc):
    retrieval.remove_vectors(doc["document_id"])
    stored_file(doc).unlink(missing_ok=True)


def index_file(path, name, digest, api_key):
    existing = db.find_document(digest)
    if existing:
        return existing
    try:
        pages = parse_document(path)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    now = db.utc_now()
    chunks, parents = create_parent_child_chunks(pages, digest, name, uploaded_at=now.isoformat() + "Z")
    if not chunks:
        raise HTTPException(422, "No readable chunks found.")
    vectors = retrieval.embed_texts([chunk["text"] for chunk in chunks], api_key)
    with retrieval.index_lock:
        existing = db.find_document(digest)
        if existing:
            return existing
        old = db.find_document(name)
        destination = upload_dir / (digest + path.suffix)
        try:
            retrieval.write_vectors(chunks, vectors)
            path.replace(destination)
            document = db.save_document(name, digest, destination.stat().st_size, len(pages), len(chunks), parents, now)
        except Exception:
            destination.unlink(missing_ok=True)
            retrieval.remove_vectors(digest)
            raise
        if old:
            try:
                remove_storage(old)
            except Exception:
                logger.exception("Retired version cleanup needed for %s", old["document_id"])
                document["warning"] = "New version indexed; retired storage cleanup needs attention."
    return document


@app.post("/upload")
@app.post("/api/upload")
@app.post("/api/ingest")
def upload_document(file: UploadFile = File(...), api_key: str | None = Form(None)):
    name = sanitize_filename(file.filename or "")
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory(dir=upload_dir) as folder:
        path = Path(folder) / ("upload" + Path(name).suffix)
        with path.open("wb") as target:
            while block := file.file.read(1024 * 1024):
                if target.tell() + len(block) > settings.MAX_UPLOAD_SIZE_BYTES:
                    raise HTTPException(413, "Upload exceeds the configured size limit.")
                digest.update(block)
                target.write(block)
        document = index_file(path, name, digest.hexdigest(), api_key)
    return {"success": True, **document}


@app.get("/documents")
@app.get("/api/documents")
def list_documents():
    return {"documents": db.list_all_documents()}


@app.delete("/documents/{filename}")
@app.delete("/api/documents/{filename}")
def delete_document_endpoint(filename: str):
    with retrieval.index_lock:
        doc = db.find_document(filename)
        if not doc:
            raise HTTPException(404, "Document not found.")
        remove_storage(doc)
        db.delete_document_record(doc["name"])
    return {"success": True, "deleted": doc["name"]}


@app.post("/api/delete")
def delete_by_id(request: DocumentRequest):
    return delete_document_endpoint(request.fileId or request.filename or "")


def prepare_chat(request):
    messages = [message.model_dump() for message in request.messages]
    question = messages[-1]["content"].strip()
    if not question or messages[-1]["role"] != "user":
        raise HTTPException(422, "End the conversation with a question.")
    history = messages[:-1]
    if question.lower().strip(".!?") in {"hi", "hello", "hey", "thanks", "thank you", "hola", "namaste"}:
        return build_qa_prompt(question, "", history), [], {}
    query = question
    if re.search(r"\b(it|that|they|those|this|why|its|them|more)\b", question, re.I):
        previous = next((turn["content"] for turn in reversed(history) if turn["role"] == "user"), "")
        query = f"{previous[-300:]} {question}".strip()
    data = retrieval.hybrid_retrieve(query, request.api_key, request.fileId or request.filename)
    prompt = build_qa_prompt(question, data["context"], history) if data["context"] else None
    return prompt, data["sources"], data["timings"]


INSUFFICIENT = "The uploaded document does not contain sufficient evidence to answer this question."


@app.post("/search")
@app.post("/api/search")
def search_endpoint(request: SearchQuery):
    chat = ChatRequest(**request.model_dump(), messages=[Message(role="user", content=request.query)])
    prompt, sources, timings = prepare_chat(chat)
    answer = invoke_llm(prompt, request.api_key) if prompt else INSUFFICIENT
    return {"results": [sanitize_html(answer)], "sources": sources, "timings": timings, "rewritten_query": request.query}


def run_chat(job, request):
    start = time.perf_counter()
    try:
        prompt, sources, timings = prepare_chat(request)
        job["message"] = "Generating answer..."
        before_llm = time.perf_counter()
        answer = invoke_llm(prompt, request.api_key) if prompt else INSUFFICIENT
        elapsed = time.perf_counter()
        db.log_query(job["job_id"], request.messages[-1].content, None, request.fileId or request.filename,
                     timings.get("total_retrieval_ms", 0), timings.get("rerank_ms", 0),
                     (elapsed - before_llm) * 1000, (elapsed - start) * 1000)
        answer = sanitize_html(answer)
        job.update(status="done", message="done", role="assistant", content=answer, text=answer, sources=sources)
    except Exception as error:
        logger.warning("Chat failed: %s", type(error).__name__)
        message = "Check the selected document and model availability."
        job.update(status="error", message=message)


@app.post("/chat")
@app.post("/api/chat")
def chat_endpoint(request: ChatRequest):
    now = time.time()
    with job_lock:
        for key, job in list(jobs.items()):
            if now - job["created"] > 600 and job["status"] != "working":
                del jobs[key]
        if sum(job["status"] == "working" for job in jobs.values()) >= 12:
            raise HTTPException(503, "Chat queue full. Please retry shortly.")
        key = uuid.uuid4().hex
        job = dict(job_id=key, created=now, status="working", message="Searching documents...")
        jobs[key] = job
    workers.submit(run_chat, job, request)
    return {"job_id": key, "status": "queued"}


@app.get("/chat/status/{job_id}")
@app.get("/api/chat/status/{job_id}")
def chat_status_endpoint(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Chat job not found or expired.")
    if job["status"] == "error":
        raise HTTPException(503, job["message"])
    return job.copy()


@app.post("/chat/stream")
@app.post("/api/chat/stream")
def chat_stream_endpoint(request: ChatRequest):
    prompt, sources, _ = prepare_chat(request)

    def events():
        try:
            parts = stream_llm(prompt, request.api_key) if prompt else [INSUFFICIENT]
            for part in parts:
                yield f"data: {json.dumps({'type': 'token', 'text': part})}\n\n"
            yield f"event: done\ndata: {json.dumps({'type': 'done', 'sources': sources})}\n\n"
        except RuntimeError:
            yield 'event: error\ndata: {"type":"error","message":"Generation failed"}\n\n'

    return StreamingResponse(events(), media_type="text/event-stream")


@app.post("/tts")
@app.post("/api/tts")
async def tts_endpoint(request: TTSRequest):
    try:
        audio = await synthesize_line(request.text, request.speaker)
        if audio:
            return {"audio": audio_to_base64(audio), "format": "audio/mpeg"}
        raise HTTPException(status_code=503, detail="TTS unavailable. Using browser fallback.")
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(503, "Speech service unavailable.") from error


def studio_handler(task):
    def generate(request: DocumentRequest):
        document = db.find_document(request.fileId or request.filename)
        if not document:
            raise HTTPException(404, "Select an indexed document.")
        return generate_studio(task, document, request.api_key, request.count)
    return generate


for task in TASKS:
    handler = studio_handler(task)
    app.post(f"/{task}", name=task)(handler)
    app.post(f"/api/{task}", name=task)(handler)
app.post("/api/vault/audit")(studio_handler("vault"))
