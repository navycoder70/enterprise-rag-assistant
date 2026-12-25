import hashlib
import json
import logging
import os
import time
import uuid
from threading import Lock
from typing import Literal, TypedDict

from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile
from langgraph.graph import StateGraph, START, END
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text

import retrieval as rag

app = FastAPI(title="Knowledge Desk · internal API")
db = create_engine(os.getenv("DATABASE_URL", "sqlite:///desk.db"), pool_pre_ping=True)
lock = Lock()
with db.begin() as conn:
    for ddl in [
        "CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, owner TEXT, name TEXT, parts INTEGER, collection TEXT)",
        "CREATE TABLE IF NOT EXISTS readers (doc TEXT, reader TEXT, PRIMARY KEY(doc,reader))",
        "CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, owner TEXT, body TEXT, rating INTEGER, created DOUBLE PRECISION)",
    ]:
        conn.execute(text(ddl))


def identity(x_workspace: str = Header(pattern="^[a-f0-9]{64}$")):
    return x_workspace


def library(user):
    sql = """SELECT d.*, d.owner=:user AS mine FROM documents d
        WHERE collection=:collection AND (owner=:user OR EXISTS
        (SELECT 1 FROM readers WHERE doc=d.id AND reader=:user)) ORDER BY name"""
    with db.connect() as conn:
        return [
            dict(r)
            for r in conn.execute(
                text(sql), dict(user=user, collection=rag.collection)
            ).mappings()
        ]


@app.get("/api/desk")
def desk(user=Depends(identity)):
    docs = library(user)
    ids = {d["id"] for d in docs}
    with db.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT * FROM chats WHERE owner=:user ORDER BY created DESC LIMIT 50"
            ),
            {"user": user},
        )
        history = []
        for row in rows.mappings():
            chat = json.loads(row["body"])
            if all(p["doc"] in ids for p in chat["sources"]):
                history.append(dict(chat, rating=row["rating"]))
        for doc in docs:
            doc["readers"] = (
                conn.execute(
                    text("SELECT reader FROM readers WHERE doc=:doc"),
                    {"doc": doc["id"]},
                )
                .scalars()
                .all()
                if doc["mine"]
                else []
            )
            del doc["owner"]
    return {
        "user": user,
        "documents": docs,
        "history": history,
        "model": rag.CHAT or "Doğrudan alıntı",
    }


@app.post("/api/documents", status_code=201)
def upload(file: UploadFile, user=Depends(identity)):
    data = file.file.read(5_000_001)
    if len(data) > 5_000_000:
        raise HTTPException(413, "En fazla 5 MB yükleyebilirsin.")
    name = (file.filename or "").replace("\\", "/").split("/")[-1][:180]
    try:
        parts = rag.chunks(name, data)
    except Exception as error:
        raise HTTPException(
            422,
            "Dosya okunamadı. Metin içeren PDF, DOCX, XLSX veya UTF-8 TXT seç. En fazla 500 parça.",
        ) from error
    doc = hashlib.sha256(user.encode() + rag.collection.encode() + data).hexdigest()
    with lock, db.begin() as conn:
        if conn.scalar(text("SELECT 1 FROM documents WHERE id=:doc"), {"doc": doc}):
            raise HTTPException(409, "Bu belge zaten kayıtlı.")
        conn.execute(
            text("INSERT INTO documents VALUES (:id,:owner,:name,:n,:c)"),
            dict(id=doc, owner=user, name=name, n=len(parts), c=rag.collection),
        )
        rag.index(doc, parts)
    return {"id": doc, "parts": len(parts)}


class Permission(BaseModel):
    reader: str = Field(pattern="^[a-f0-9]{64}$")
    allow: bool


@app.put("/api/documents/{doc}/permission")
def permission(doc: str, request: Permission, user=Depends(identity)):
    with db.begin() as conn:
        params = dict(doc=doc, reader=request.reader, user=user)
        if not conn.scalar(
            text("SELECT 1 FROM documents WHERE id=:doc AND owner=:user"), params
        ):
            raise HTTPException(404, "Belge bulunamadı.")
        stmt = (
            "INSERT INTO readers VALUES (:doc,:reader) ON CONFLICT DO NOTHING"
            if request.allow
            else "DELETE FROM readers WHERE doc=:doc AND reader=:reader"
        )
        conn.execute(text(stmt), params)
    return {"ok": True}


class Query(BaseModel):
    question: str = Field(min_length=1, max_length=600)


class State(TypedDict, total=False):
    question: str
    documents: dict
    sources: list
    reply: dict


def retrieve(state: State):
    key = hashlib.sha256(
        json.dumps([state["documents"], state["question"]], sort_keys=True).encode()
    ).hexdigest()
    if rag.CACHE:
        cached = rag.CACHE.get(key)
        if cached:
            return {"sources": json.loads(cached)}
    sources = rag.search(state["question"], state["documents"])
    if rag.CACHE:
        rag.CACHE.setex(key, 120, json.dumps(sources))
    return {"sources": sources}


def respond(state: State):
    return {"reply": rag.answer(state["question"], state["sources"])}


workflow = StateGraph(State)
workflow.add_node("retrieve", retrieve)
workflow.add_node("respond", respond)
workflow.add_edge(START, "retrieve")
workflow.add_edge("retrieve", "respond")
workflow.add_edge("respond", END)
graph = workflow.compile()


@app.post("/api/ask")
def ask(request: Query, user=Depends(identity)):
    start = time.perf_counter()
    question = request.question.strip()
    if not question:
        raise HTTPException(422, "Bir soru yaz.")
    documents = {d["id"]: d["name"] for d in library(user)}
    state = graph.invoke({"question": question, "documents": documents})
    sources = state["sources"]
    allowed = {d["id"] for d in library(user)}
    if any(s["doc"] not in allowed for s in sources):
        raise HTTPException(409, "Belge izinleri değişti. Tekrar dene.")
    elapsed = round((time.perf_counter() - start) * 1000, 2)
    msg = dict(
        state["reply"],
        question=question,
        sources=sources,
        ms=elapsed,
        id=uuid.uuid4().hex,
        api_cost_usd=0,
    )
    with db.begin() as conn:
        conn.execute(
            text("INSERT INTO chats VALUES (:id,:owner,:body,NULL,:created)"),
            dict(id=msg["id"], owner=user, body=json.dumps(msg), created=time.time()),
        )
    logging.getLogger("uvicorn.error").info(
        "answer id=%s sources=%d ms=%s", msg["id"], len(sources), elapsed
    )
    return msg


class Rating(BaseModel):
    rating: Literal[-1, 1]


@app.put("/api/answers/{msg}/rating")
def rate(msg: str, request: Rating, user=Depends(identity)):
    with db.begin() as conn:
        update = conn.execute(
            text("UPDATE chats SET rating=:rating WHERE id=:id AND owner=:owner"),
            dict(rating=request.rating, id=msg, owner=user),
        )
        if not update.rowcount:
            raise HTTPException(404, "Yanıt bulunamadı.")
    return {"ok": True}
