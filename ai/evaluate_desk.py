"""Small deterministic retrieval benchmark. Run from ai/."""

import os
import statistics
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

corpus = [
    ("Lojistik", "Standart kargo teslimat süresi 3 iş günüdür."),
    ("İade", "İade kodu 48 saat geçerlidir."),
    ("Envanter", "Mağaza stok sayımı her pazartesi yapılır."),
    ("Erişim", "Şifre yenileme bağlantısı 15 dakika geçerlidir."),
    ("Depo", "Depo giriş kapısı 08.00 itibarıyla açılır."),
    ("Ödeme", "Fatura ödeme vadesi 30 gündür."),
    ("Eğitim", "Eğitim kaydı cuma günü kapanır."),
    ("Transfer", "Ürün transferi için bölge yöneticisi onayı gerekir."),
]
cases = [
    ("Kargo kaç iş günü sürer?", 0, "3 iş"),
    ("İade kodu ne kadar geçerli?", 1, "48 saat"),
    ("Stok sayımı ne zaman?", 2, "pazartesi"),
    ("Parola yenileme bağlantısı?", 3, "15 dakika"),
    ("Depo giriş kapısı kaçta açılır?", 4, "08.00"),
    ("Fatura vadesi nedir?", 5, "30 gün"),
    ("Eğitim kaydı ne zaman kapanır?", 6, "cuma"),
    ("Ürün transferi kimin onayını gerektirir?", 7, "bölge yöneticisi"),
    ("Kargo iade kodu ne zaman sona erer?", 1, "48 saat"),
    ("Envanter sayımı ne zaman?", 2, "pazartesi"),
    ("Paket varış tarihi?", 0, "3 iş"),
    ("Sevkiyatlar kaç günde ulaşır?", 0, "3 iş"),
]
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(
        DATABASE_URL="sqlite:///" + tmp + "/eval.db",
        VECTOR_PATH=tmp + "/vectors",
        QDRANT_URL="",
        REDIS_URL="",
        EMBED_MODEL="",
        CHAT_MODEL="",
    )
    from main import app, db, rag

    client = TestClient(app, headers={"X-Workspace": "e" * 64})
    for title, passage in corpus:
        response = client.post(
            "/api/documents", files={"file": (title + ".txt", passage.encode())}
        )
        response.raise_for_status()
    results = []
    answered = 0
    for question, expected, phrase in cases:
        reply = client.post("/api/ask", json={"question": question}).json()
        sources = reply["sources"]
        answered += bool(sources)
        names = [p["name"] for p in sources]
        results.append(
            (
                corpus[expected][0] + ".txt" in names,
                phrase in reply["answer"],
                bool(sources)
                and reply["answer"].removesuffix(" [1]") in sources[0]["text"],
                reply["ms"],
                reply["tokens"],
                reply["api_cost_usd"],
            )
        )
    recall, correct, grounded, ms, tokens, cost = zip(*results)
    print(
        "Recall@3",
        sum(recall),
        len(results),
        "answer match",
        sum(correct),
        "exact support",
        sum(grounded),
        answered,
        "mean ms",
        round(statistics.mean(ms), 2),
        "p95 nearest rank",
        max(ms),
        "tokens",
        sum(tokens),
        "API USD",
        sum(cost),
    )
    assert sum(recall) >= 9 and sum(correct) >= 8
    rag.vectors.close()
    db.dispose()
