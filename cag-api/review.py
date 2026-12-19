"""One gateway process. Only startup reads approved facts into the model context."""
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from fastapi import Depends, Header, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field


class Suggestion(BaseModel):
    statement: str = Field(min_length=1, max_length=2000)
    question: str = Field(default="", max_length=8000)
    answer: str = Field(default="", max_length=32000)
    evidence: str = Field(default="", max_length=500)


class Decision(BaseModel):
    reviewer: str = Field(min_length=1, max_length=80)
    statement: str = Field(default="", max_length=2000)


def code(number):
    return f"M{number:04d}"


def clean(value):
    value = " ".join(value.split())
    if not value or re.search(r"\[(?:D|P|M)\d+|<\|", value, re.I):
        raise HTTPException(422, "Adj meg szöveget forrásazonosítók és vezérlőjelek nélkül.")
    return value


class Review:
    def __init__(self, directory):
        self.root = Path(directory)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.md = self.root / "approved-knowledge.md"
        key = self.root / "admin.key"
        if not key.exists():
            with open(os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
                print(secrets.token_urlsafe(32), file=f)
        self.secret = key.read_text().strip()
        if len(self.secret) < 32:
            raise RuntimeError("Érvénytelen admin.key")
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS items(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, original TEXT NOT NULL,
                    question TEXT, answer TEXT, evidence TEXT,
                    created TEXT DEFAULT CURRENT_TIMESTAMP,
                    status TEXT DEFAULT 'pending', approved TEXT);
                CREATE TABLE IF NOT EXISTS events(
                    item INTEGER, action TEXT, reviewer TEXT,
                    stamp TEXT DEFAULT CURRENT_TIMESTAMP);
            """)
            db.execute("BEGIN IMMEDIATE")
            self.export(db)
            self.snapshot = self.md.read_text(encoding="utf-8")
        self.sources = {}
        for line in self.snapshot.splitlines():
            if line.startswith("## ["):
                ident = line[4:-1]
                self.sources[ident] = dict(id=ident, document="Jóváhagyott ismeret · " + ident,
                                           page=None)

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.root / "knowledge.db", timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def export(self, db):
        rows = db.execute("SELECT id, approved FROM items WHERE status='approved' ORDER BY id")
        parts = [f"## [{code(r['id'])}]\n{r['approved']}\n" for r in rows]
        tmp = self.md.with_suffix(".tmp")
        tmp.write_text("\n".join(parts), encoding="utf-8")
        os.replace(tmp, self.md)

    def verify(self, x_review_key: str = Header(default="")):
        if not secrets.compare_digest(x_review_key.encode(), self.secret.encode()):
            raise HTTPException(403, "Hibás adminisztrátori kulcs.")

    def install(self, app):
        private = [Depends(self.verify)]

        @app.get("/admin/knowledge")
        def admin():
            return FileResponse(Path(__file__).parent / "static" / "review.html")

        @app.post("/suggestions", status_code=201)
        def submit(s: Suggestion):
            if not s.statement.strip():
                raise HTTPException(422, "Üres javaslat.")
            with self.db() as db:
                row = db.execute("INSERT INTO items(original,question,answer,evidence) VALUES(?,?,?,?)",
                                 (s.statement.strip(), s.question, s.answer, s.evidence))
                return {"id": code(row.lastrowid)}

        @app.get("/admin/items", dependencies=private)
        def items(response: Response):
            response.headers["Cache-Control"] = "no-store"
            with self.db() as db:
                db.execute("BEGIN")
                records = {r["id"]: dict(r, active=code(r["id"]) in self.sources,
                                         label=code(r["id"]), events=[])
                           for r in db.execute("SELECT * FROM items ORDER BY id DESC")}
                for event in db.execute("SELECT * FROM events ORDER BY rowid"):
                    records[event["item"]]["events"].append(dict(event))
                return list(records.values())

        @app.post("/admin/items/{number}/{action}", dependencies=private)
        def decide(number: int, action: str, decision: Decision):
            transitions = {"approve": ("pending", "approved"), "reject": ("pending", "rejected"),
                           "revoke": ("approved", "revoked")}
            if action not in transitions:
                raise HTTPException(404)
            before, after = transitions[action]
            reviewer = clean(decision.reviewer)
            statement = clean(decision.statement) if action == "approve" else None
            with self.db() as db:
                result = db.execute("""UPDATE items SET status=?, approved=coalesce(?,approved)
                                       WHERE id=? AND status=?""", (after, statement, number, before))
                if not result.rowcount:
                    raise HTTPException(409, "A tétel állapota megváltozott. Frissítsd a listát.")
                db.execute("INSERT INTO events(item,action,reviewer) VALUES(?,?,?)",
                           (number, action, reviewer))
                if action != "reject":
                    self.export(db)
            return {"status": after, "active": code(number) in self.sources}
