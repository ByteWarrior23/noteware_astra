# NoteWave

A local document research app: FastAPI, Next.js, SQLite and persistent ChromaDB.

## On this computer

Double-click `E:\noteware_astra\Start-NoteWave.cmd`. Leave both windows open.
Browse to http://127.0.0.1:3000 and upload a document. Stop both windows with Ctrl+C.
Health check: http://127.0.0.1:8000/api/health. The health check does not call a paid provider.

Manual start, in two PowerShell windows:

```powershell
cd E:\noteware_astra\backend
..\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

```powershell
cd E:\noteware_astra\frontend
npm.cmd run dev -- --hostname 127.0.0.1
```

## Fresh installation

Use Python 3.13 and Node 20.9+ (Node 24 used here). From the project root:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend
npm.cmd ci --legacy-peer-deps
cd ..
if (!(Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
```

The first use of the local encoder and reranker downloads weights if `models/` is absent.
For legacy binary Word documents install LibreOffice and set SOFFICE to its executable.
No extra OCR installation is required. OCR works best on clear, upright text.

## Settings

Keep keys in the backend environment only. Do not commit or distribute `.env`.
`GOOGLE_API_KEY` or comma-separated `GOOGLE_API_KEYS` enables Gemini. Select an available
`GEMINI_MODEL` for your account. `GEMINI_MODEL_FALLBACKS` optionally names alternatives.
`LLM_PROVIDER=auto` tries Gemini, then Ollama; `gemini` or `ollama` forces that provider.
For offline generation install Ollama, run `ollama pull qwen3:4b` and set `OLLAMA_MODEL=qwen3:4b`.
Ollama must be running. Set `LLM_PROVIDER=ollama` for local-only generation and keep
`EMBEDDING_PROVIDER=local` for local retrieval. With cloud generation selected, relevant
excerpts go to the configured cloud provider. Optional `ELEVENLABS_API_KEY` sends speech
text to ElevenLabs. Browser speech may also rely on external services.

The API accepts PDF (including scans), DOCX, DOC through LibreOffice, Markdown, TXT, CSV,
TSV, JPG/JPEG and PNG. Supported plain text encoding: UTF-8 or BOM-marked UTF-16.
The default upload and page limits are configurable. Local storage is in backend/documents,
backend/notewave.db and backend/chroma_db. Keep all three together when making a backup.
Existing databases are not migrated. Upload your originals to build the new index.
If changing embedding model, use fresh storage paths and reindex; never mix vector spaces.

## Search and study tools

Page extraction and OCR feed one chunker. Child chunks are stored with vectors and metadata
in ChromaDB. SQLite stores the document registry and parent passages. A bounded per-document
BM25 cache is rebuilt from Chroma on demand. Dense and keyword search share the document
filter. Reciprocal rank fusion precedes a single MiniLM cross-encoder pass. Compact excerpts
are shown under the answer. The token budget is estimated using the encoder tokenizer, not
an exact Gemini or Ollama count. Sources are retrieval evidence, not proof of a claim.

Use /notes, /summary, /flashcards, /quiz, /debate, /vault, /podcast and /voice. Long-document
studio prompts sample sections; they are not exhaustive audits. Vault scores are model estimates
of internal support, not independent verification. Chat and studio state last for the current tab
session. Run one local backend worker; the chat queue and BM25 cache live in memory.

## Verification

```powershell
cd E:\noteware_astra\backend
..\.venv\Scripts\python.exe verify_rag.py
```

The default run uses temporary databases, real models for retrieval, and simulated generation
failure only for the fallback policy test. To additionally call configured generation services
with synthetic content (can use provider quota):

```powershell
$env:LIVE_AI='1'
..\.venv\Scripts\python.exe -m unittest verify_rag.Pipeline.test_live_generation -v
```

Frontend production check: run `npm.cmd run build` from the frontend directory.

This is a single-user local application; do not expose it directly on a public network.
