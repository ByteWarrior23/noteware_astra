<div align="center">

# NoteWave

**Ask a question. Read the passage behind the answer.**

[Quick start](#quick-start) · [Workspace tour](docs/notewave-tour.mp4) · [User and technical guide](docs/NoteWave-Guide.docx) · [How search works](#how-search-works)

[![NoteWave’s black-and-white workspace with an animated waveform and document drop area](docs/notewave-preview.gif)](docs/notewave-tour.mp4)

</div>

NoteWave is a single-user research workspace for PDFs, Word documents, notes and scans. It runs on your computer. Search uses local models by default; you choose whether Gemini or a local Ollama model writes the answers.

## A question worth checking

Imagine an inspection report says the east walkway closed at 08:40 after the team found two loose anchor bolts. It says nothing about when repairs ended.

- Ask **“Why was the east walkway closed?”** Expand the numbered source under the answer and check the reason against the passage.
- Follow up with **“When did it reopen?”** A closure time is not a reopening time. If the passage doesn’t say, leave that question open.
- Open **Study Notes** to organize what you found. Keep the unresolved question alongside the facts.

The [24-second walkthrough](docs/notewave-tour.mp4) shows this fictional example in the actual interface. The responses are illustrative, not a live benchmark.

## Quick start

The following commands use Windows PowerShell. Python 3.13 and Node.js 24 were used for development. Install Git, Python and Node.js first.

```powershell
git clone https://github.com/ByteWarrior23/noteware_astra.git
cd noteware_astra
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd ci --prefix frontend --legacy-peer-deps
if (!(Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
notepad backend\.env
```

Choose **one** of the following configurations. Replace existing entries rather than adding duplicate keys.

| Gemini generation | Local generation |
| :--- | :--- |
| Set `LLM_PROVIDER=auto` and `GOOGLE_API_KEY` to your [Gemini key](https://aistudio.google.com/api-keys). Leave `GOOGLE_API_KEYS` empty for a single key. | Install [Ollama](https://ollama.com/), run `ollama pull qwen3:4b`, and keep the service running. |
| Choose a `GEMINI_MODEL` available to your account. `gemini-3.1-flash-lite` was used for the live test. | Set `LLM_PROVIDER=ollama` and `OLLAMA_MODEL=qwen3:4b`. |
| Keep `EMBEDDING_PROVIDER=local`. Relevant excerpts are sent to Gemini for generation. | Keep `EMBEDDING_PROVIDER=local`. No Gemini key is needed for local text generation. |

Save the configuration, then run:

```powershell
.\Start-NoteWave.cmd
```

Open [the workspace](http://127.0.0.1:3000). Leave both terminal windows open. The first run may download model weights and take longer than later runs. Stop each server with **Ctrl+C**.

<details>
<summary>Start the services manually</summary>

From the project root, use two terminals. Run one backend worker; the queue and keyword cache live in memory.

```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

```powershell
cd frontend
npm.cmd run dev -- --hostname 127.0.0.1
```

[API health](http://127.0.0.1:8000/api/health) checks the running service, not the validity of your AI credentials.

</details>

## Working with documents

| Input | Processing |
| :--- | :--- |
| PDF, including scanned pages | Native text first; RapidOCR on selected low-text pages. Page numbers accompany PDF evidence. |
| DOCX, DOC | Paragraphs, headings and tables. Legacy DOC conversion needs [LibreOffice](https://www.libreoffice.org/) and a working `SOFFICE` path. |
| TXT, Markdown, CSV, TSV | UTF-8 or BOM-marked UTF-16. Delimited files are treated as text, not spreadsheets. |
| PNG, JPG, JPEG | Local OCR. Check small print, symbols and numbers against the image. |

Default limits: **50 MiB per upload** and **250 pages per PDF**. Repeating an identical file reuses its index. Replacing a filename with different content changes the active document. Keep your originals.

### Studio shortcuts

Type `/` in the chat box to open the command menu.

| Goal | Commands |
| :--- | :--- |
| Outline a document or take study notes | `/summary` · `/notes` |
| Review concepts and test recall | `/flashcards` · `/quiz` |
| Compare arguments or examine unsupported claims | `/debate` · `/vault` |
| Generate a two-host script or dictate a question | `/podcast` · `/voice` |
| Change preferences | `/settings` |

Long-document studios sample sections. Vault is an estimate of internal support and bias, not an independent fact check. Chat and studio results are kept in the current page session; copy important work before refreshing.

## How search works

1. **Index.** PyMuPDF, pdfplumber, python-docx and RapidOCR extract content. NoteWave splits sections into smaller passages, embeds them in batches and stores vectors in ChromaDB. SQLite holds document records and parent passages.
2. **Find.** The selected document limits both cosine similarity search and BM25 keyword search. The two rankings are combined using reciprocal rank fusion.
3. **Read.** A MiniLM cross-encoder reorders candidates. The context builder removes repeated passages, adds nearby text and applies an approximate token budget.
4. **Answer.** FastAPI sends the evidence and recent conversation to the configured model. Next.js displays the answer, math and expandable sources. Source excerpts show what the model received; check that they actually support each claim.

## Privacy and maintenance

- Keep this single-user application on localhost. Never publish credentials, uploads or indexes. Do not put secrets in `NEXT_PUBLIC_` variables.
- `auto` can fall back to Ollama only if the service and model are available. Optional ElevenLabs speech and browser voice features may send audio or text to external providers.
- Stop the backend before backing up `backend/documents/`, `backend/notewave.db` and `backend/chroma_db/` together. The database can contain query text. Use fresh storage paths when changing embedding models and re-upload the originals.

## Verification

From the project root:

```powershell
npm.cmd run build --prefix frontend
cd backend
..\.venv\Scripts\python.exe verify_rag.py
```

The default suite uses temporary storage, real retrieval models and a simulated provider timeout. The optional live test sends synthetic content to the configured provider and may use quota:

```powershell
$env:LIVE_AI='1'
..\.venv\Scripts\python.exe -m unittest verify_rag.Pipeline.test_live_generation -v
```

See the [editable guide](docs/NoteWave-Guide.docx) for setup, the worked example, architecture, configuration, troubleshooting and test interpretation.

## License

[MIT](LICENSE). Third-party models, libraries and services have their own terms.
