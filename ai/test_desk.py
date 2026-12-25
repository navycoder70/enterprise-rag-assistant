import os
import tempfile
from io import BytesIO
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DATABASE_URL="sqlite:///" + tmp.name + "/test.db",
    VECTOR_PATH=tmp.name + "/vectors",
    QDRANT_URL="",
    REDIS_URL="",
    CHAT_MODEL="",
    EMBED_MODEL="",
)
from main import app
from retrieval import chunks

client = TestClient(app)
owner = {"X-Workspace": "a" * 64}
guest = {"X-Workspace": "b" * 64}


def test_chunk_overlap():
    parts = chunks("guide.txt", " ".join(map(str, range(225))).encode())
    assert len(parts) == 3
    assert parts[0]["text"].split()[-20:] == parts[1]["text"].split()[:20]


def test_office_readers():
    for ext in ["docx", "xlsx"]:
        buf = BytesIO()
        if ext == "docx":
            book = Document()
            book.add_paragraph("Günlük stok")
        else:
            book = Workbook()
            book.active.append(["Günlük stok", 20])
        book.save(buf)
        assert "Günlük stok" in chunks("a." + ext, buf.getvalue())[0]["text"]


def test_access():
    data = Path("../samples/operasyon.txt").read_bytes()
    files = {"file": ("policy.txt", data)}
    assert (
        client.post(
            "/api/documents", files={"file": ("wrong.pdf", b"bad")}, headers=owner
        ).status_code
        == 422
    )
    doc = client.post("/api/documents", files=files, headers=owner).json()["id"]
    assert client.post("/api/documents", files=files, headers=owner).status_code == 409
    path = f"/api/documents/{doc}/permission"
    query = {"question": "İade kodu kaç saat geçerli?"}
    access = {"allow": True, "reader": "b" * 64}
    assert not client.post("/api/ask", headers=guest, json=query).json()["sources"]
    assert client.put(path, headers=guest, json=access).status_code == 404
    assert client.put(path, headers=owner, json=access).status_code == 200
    result = client.post("/api/ask", headers=guest, json=query).json()
    assert "48 saat" in result["answer"]
    rate = "/api/answers/" + result["id"] + "/rating"
    assert client.put(rate, headers=owner, json={"rating": 1}).status_code == 404
    assert client.put(rate, headers=guest, json={"rating": 1}).status_code == 200
    client.put(path, headers=owner, json=dict(access, allow=False))
    desk = client.get("/api/desk", headers=guest).json()
    assert not desk["documents"]
    assert not any(item["sources"] for item in desk["history"])
    assert not client.post("/api/ask", headers=guest, json=query).json()["sources"]


def teardown_module():
    from main import db, rag

    client.close()
    db.dispose()
    rag.vectors.close()
    tmp.cleanup()
