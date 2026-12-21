"""Run from backend with python verify_rag.py. Set LIVE_AI=1 to test real generation."""
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

# Never use the user's documents or database for tests.
workspace = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
root = Path(workspace.name)
os.environ.update(
    DATABASE_URL=f"sqlite:///{(root / 'test.db').as_posix()}",
    CHROMA_DIR=str(root / "chroma"),
    UPLOAD_DIR=str(root / "files"),
    EMBEDDING_PROVIDER="local",
    RERANKER_ENABLED="true",
)

import database
import llm
import retrieval
from config import settings
from ingestion import TextCleaner, create_parent_child_chunks
from main import app, prepare_chat, ChatRequest
from studios import validate_output

FACT = "The coastal observatory stores emergency drinking water in the cobalt reservoir. Its capacity is 740 liters."
QUESTION = "Where is emergency drinking water stored?"


def pdf_bytes(scan=None):
    with pymupdf.open() as doc:
        page = doc.new_page()
        if scan:
            page.insert_image(pymupdf.Rect(40, 60, 540, 155), stream=scan)
        else:
            page.insert_text((40, 70), "Astronomers record distant stars through a telescope.")
            page = doc.new_page()
            page.insert_textbox(pymupdf.Rect(40, 80, 500, 200), FACT)
        return doc.tobytes()


def image_bytes(kind):
    image = Image.new("RGB", (1100, 200), "white")
    font = ImageFont.truetype("arial.ttf", 65) if os.name == "nt" else ImageFont.load_default(size=65)
    ImageDraw.Draw(image).text((40, 50), "Cobalt Reservoir 740", fill="black", font=font)
    result = io.BytesIO()
    image.save(result, format=kind)
    return result.getvalue()


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        database.engine.dispose()

    def upload(self, name, data):
        response = self.client.post("/api/upload", files={"file": (name, data)})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_chunking(self):
        text = "# Alpha\n\n2024\n18250\n" + "z" * 1501 + "\n# Beta\n\nAnswer."
        cleaned = TextCleaner.clean(text)
        self.assertIn("18250", cleaned)
        children, parents = create_parent_child_chunks([dict(text=cleaned, page_number=2)], "id", "x.md")
        self.assertEqual(children[0]["metadata"]["section_heading"], "Alpha")
        self.assertEqual(children[-1]["metadata"]["section_heading"], "Beta")
        self.assertTrue(all(len(item["text"]) <= settings.CHILD_CHUNK_SIZE for item in children))
        self.assertTrue(all(len(item["text"]) <= settings.PARENT_CHUNK_SIZE for item in parents))

    def test_search(self):
        doc = self.upload("report.pdf", pdf_bytes())
        self.upload("distraction.txt", b"Emergency drinking water is stored in the orange tank.")
        key = doc["document_id"]
        result = retrieval.hybrid_retrieve(QUESTION, filename_filter=key)
        self.assertGreater(result["semantic_count"], 0)
        self.assertGreater(result["bm25_count"], 0)
        self.assertIn("cobalt", retrieval.dense_search(QUESTION, (key,), 1)[0]["text"])
        self.assertIn("cobalt", retrieval.keyword_search("740", (key,), 1)[0]["text"])
        first = result["passages"][0]
        self.assertIn("cross_score", first)
        self.assertIn("cobalt", first["text"])
        self.assertEqual(result["sources"][0]["page"], 2)
        self.assertNotIn("orange", result["context"])
        for field in ("chunk_id", "uploaded_at", "section_heading", "file_type", "source_filename"):
            self.assertTrue(first["metadata"][field])
        text, sources = retrieval.pack_context([first, first], 100)
        self.assertLessEqual(retrieval.token_count(text), 100)
        self.assertEqual(len(sources), 1)
        chat = ChatRequest(fileId=key, messages=[{"role": "user", "content": "Capacity?"}])
        self.assertIn("740", prepare_chat(chat)[0])

    def test_word_and_text(self):
        doc = Document()
        doc.add_heading("Field notes", level=1)
        doc.add_paragraph(FACT)
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Capacity"
        table.cell(1, 0).text = "740"
        target = io.BytesIO()
        doc.save(target)
        self.upload("field.docx", target.getvalue())
        self.assertIn("| Capacity", database.document_sections("field.docx")[0]["text"])
        for ext in ("md", "txt", "csv", "tsv"):
            name = f"test.{ext}"
            self.upload(name, f"# {ext}\n\n{FACT}".encode())
            self.assertIn("740", database.document_sections(name)[0]["text"])

    def test_ocr(self):
        png = image_bytes("PNG")
        for filename, data in [("scan.png", png), ("image.jpeg", image_bytes("JPEG")),
                               ("scanned.pdf", pdf_bytes(png))]:
            with self.subTest(filename=filename):
                self.upload(filename, data)
                text = database.document_sections(filename)[0]["text"].lower()
                self.assertIn("cobalt", text)
                self.assertIn("740", text)

    def test_duplicate_replacement_and_delete(self):
        doc = self.upload("version.txt", b"Version one contains the word zebra.")
        same = self.upload("alias.txt", b"Version one contains the word zebra.")
        self.assertEqual(doc["id"], same["id"])
        invalid = self.client.post("/api/upload", files={"file": ("version.txt", b"")})
        self.assertEqual(invalid.status_code, 422)
        with patch("retrieval.embed_texts", side_effect=RuntimeError("offline")):
            failure = self.client.post("/api/upload", files={"file": ("version.txt", b"new")})
            self.assertEqual(failure.status_code, 503)
        old = doc["document_id"]
        self.assertIn("zebra", retrieval.keyword_search("zebra", (old,), 1)[0]["text"])
        new = self.upload("version.txt", b"Version two contains only blue whales.")
        self.assertEqual(retrieval.collection().get(where={"document_id": old})["ids"], [])
        self.assertEqual(self.client.delete("/api/documents/version.txt").status_code, 200)
        self.assertFalse(database.document_sections("version.txt"))
        self.assertFalse(retrieval.collection().get(where={"document_id": new["document_id"]})["ids"])
        self.assertFalse(retrieval.keyword_search("whales", (new["document_id"],), 1))

    def test_persistent_vectors(self):
        folder = str(root / "restart")
        command = "import chromadb; db = chromadb.PersistentClient(path=" + repr(folder) + ")\n"
        write = "db.create_collection('restart').add(ids=['proof'], embeddings=[[1.0, 0.0]])"
        read = "assert db.get_collection('restart').query(query_embeddings=[[1.0, 0.0]], n_results=1)['ids']==[['proof']]"
        for script in (write, read):
            subprocess.run([sys.executable, "-c", command + script], check=True, timeout=90)

    def test_fallback_policy(self):
        calls = []

        def simulate(provider, *args):
            calls.append(provider)
            if provider == "gemini":
                raise TimeoutError()
            yield "local response"

        with patch.object(settings, "LLM_PROVIDER", "auto"), patch.object(llm, "generate", simulate), \
             patch.object(llm.KEY_POOL, "candidates", return_value=["test"]):
            self.assertEqual(llm.invoke_llm("test"), "local response")
        self.assertEqual(calls, ["gemini", "ollama"])
        for task in ("quiz", "vault", "flashcards", "notes", "debate", "summary", "podcast"):
            with self.assertRaises(ValueError):
                validate_output(task, "not JSON", 5)

    @unittest.skipUnless(os.getenv("LIVE_AI") == "1", "Set LIVE_AI=1 for configured generation providers")
    def test_live_generation(self):
        doc = self.upload("live.txt", (FACT + " The observatory inspects tanks daily to prevent leaks.").encode())
        body = {"fileId": doc["document_id"], "count": 1}
        job = self.client.post("/api/chat", json={**body, "messages": [{"role": "user", "content": QUESTION}]})
        for _ in range(180):
            status = self.client.get("/api/chat/status/" + job.json()["job_id"])
            self.assertEqual(status.status_code, 200, status.text)
            if status.json()["status"] == "done":
                break
            time.sleep(1)
        self.assertIn("cobalt", status.json()["content"].lower())
        self.assertTrue(status.json()["sources"])
        for task in ("quiz", "notes", "summary", "flashcards", "debate", "podcast", "vault"):
            with self.subTest(task=task):
                result = self.client.post(f"/api/{task}", json=body)
                self.assertEqual(result.status_code, 200, result.text)
                if task != "vault":
                    self.assertRegex(result.text.lower(), "reservoir|740|observatory|water")


if __name__ == "__main__":
    unittest.main(verbosity=2)
