"""One gateway process. Only startup reads approved facts into the model context."""
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

from fastapi import Depends, Header, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field


class Suggestion(BaseModel):
    statement: str = Field(min_length=1, max_length=2000)
    question: str = Field(default="", max_length=8000)
    answer: str = Field(default="", max_length=32000)
    evidence: str = Field(default="", max_length=500)
    supersedes: str = Field(default="", max_length=100)
    effective_at: str = Field(default="", max_length=50)


class Decision(BaseModel):
    reviewer: str = Field(min_length=1, max_length=80)
    statement: str = Field(default="", max_length=2000)
    supersedes: str | None = Field(default=None, max_length=100)
    effective_at: str | None = Field(default=None, max_length=50)


def code(number):
    return f"M{number:04d}"


def clean(value):
    value = " ".join(value.split())
    if not value or re.search(r"\[(?:D|P|M)\d+|<\|", value, re.I):
        raise HTTPException(422, "Adj meg szöveget forrásazonosítók és vezérlőjelek nélkül.")
    return value


SOURCE_REFERENCE = re.compile(r"^(?:D\d{3,}(?:/P\d{2,})?|M\d{4,})$", re.I)
SNAPSHOT_HEADER = re.compile(r"^## \[(M\d+)\]\s*$")
SNAPSHOT_METADATA_KEYS = {"Approved-By", "Approved-At", "Supersedes", "Effective-At"}


def clean_reference(value, number=None):
    value = value.strip().upper()
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1].strip()
    if not value:
        return ""
    if not SOURCE_REFERENCE.fullmatch(value):
        raise HTTPException(422, "A felülírandó forrás Dxxx, Dxxx/Pxx vagy Mxxxx formátumú legyen.")
    if number is not None and value == code(number):
        raise HTTPException(422, "A tétel nem hivatkozhat önmagára.")
    return value


def clean_effective_at(value):
    value = value.strip()
    if not value:
        return ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).isoformat()
    except ValueError:
        raise HTTPException(422, "A hatályosság ISO 8601 dátum vagy dátum-idő legyen.")


def parse_snapshot(text):
    records = []
    current = None
    for line in text.splitlines():
        match = SNAPSHOT_HEADER.fullmatch(line)
        if match:
            current = {"id": match.group(1), "metadata": {}, "lines": []}
            records.append(current)
        elif current is not None:
            current["lines"].append(line)
    for record in records:
        lines = record.pop("lines")
        separator_index = None
        metadata = {}
        for index, metadata_line in enumerate(lines):
            if metadata_line == "---":
                if metadata:
                    separator_index = index
                    record["metadata"] = metadata
                break
            key, has_colon, value = metadata_line.partition(":")
            if not has_colon or key not in SNAPSHOT_METADATA_KEYS:
                break
            metadata[key] = value.strip()
        statement_lines = lines if separator_index is None else lines[separator_index + 1:]
        record["statement"] = "\n".join(statement_lines).strip()
    return records


def document_ids(directory, paths):
    # The first run uses the original sorted order. Never recycle absent paths.
    if not directory:
        return {path: f"D{i:03d}" for i, path in enumerate(paths, 1)}
    root = Path(directory)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(root / "knowledge.db", timeout=10)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""CREATE TABLE IF NOT EXISTS documents(
                            id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE)""")
            conn.executemany("INSERT OR IGNORE INTO documents(path) VALUES(?)",
                             ((path,) for path in paths))
            return {path: f"D{i:03d}" for i, path in conn.execute("SELECT id,path FROM documents")}
    finally:
        conn.close()


def effective_time(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("Europe/Budapest"))
    return dt.astimezone(timezone.utc)


def eligibility(rows, versions, now):
    """Resolve chains independently of row order. Cycles and dangling links fail closed."""
    states = {}
    for start in rows:
        path = []
        seen = set()
        ref = start
        while ref not in states:
            if ref in seen or ref not in rows:
                state = "blocked"
                break
            seen.add(ref)
            path.append(ref)
            item = rows[ref]
            target = item["supersedes"] or ""
            if target.startswith("M"):
                ref = target
                continue
            state = "ready"
            if target and (not item["target_version"] or versions.get(target) != item["target_version"]):
                state = "blocked"
            break
        else:
            state = states[ref]
        for ident in reversed(path):
            value = rows[ident]["effective_at"]
            if value and state == "ready" and effective_time(value) > now:
                state = "scheduled"
            states[ident] = state
    return states


class Review:
    def __init__(self, directory, versions):
        self.versions = versions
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
                    supersedes TEXT, effective_at TEXT,
                    created TEXT DEFAULT CURRENT_TIMESTAMP,
                    status TEXT DEFAULT 'pending', approved TEXT);
                CREATE TABLE IF NOT EXISTS events(
                    item INTEGER, action TEXT, reviewer TEXT,
                    stamp TEXT DEFAULT CURRENT_TIMESTAMP);
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(items)")}
            for column in ("supersedes", "effective_at", "target_version"):
                if column not in columns:
                    db.execute(f"ALTER TABLE items ADD COLUMN {column} TEXT")
            db.execute("BEGIN IMMEDIATE")
            self.export(db)
            self.snapshot = self.md.read_text(encoding="utf-8")
        self.sources = {}
        for record in parse_snapshot(self.snapshot):
            ident = record["id"]
            metadata = record["metadata"]
            if metadata.get("Supersedes"):
                label = (f"Emberi jóváhagyású felülírás · {ident} · "
                         f"felülírja: {metadata['Supersedes']}")
            else:
                label = "Emberi jóváhagyású ismeret · " + ident
            self.sources[ident] = dict(id=ident, document=label, page=None)

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.root / "knowledge.db", timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def states(self, db):
        rows = {code(r["id"]): r for r in db.execute(
            "SELECT id, supersedes, target_version, effective_at FROM items WHERE status='approved'")}
        return eligibility(rows, self.versions, datetime.now(timezone.utc))

    def target_version(self, db, ref):
        if not ref:
            return None
        if ref.startswith("M"):
            if self.states(db).get(ref) in ("ready", "scheduled"):
                return None
        elif ref in self.versions:
            return self.versions[ref]
        raise HTTPException(422, "A felülírandó forrás hiányzik vagy nem érvényes.")

    def export(self, db):
        states = self.states(db)
        rows = db.execute("""
            SELECT i.*,
                   (SELECT e.reviewer FROM events e
                    WHERE e.item=i.id AND e.action='approve'
                    ORDER BY e.rowid DESC LIMIT 1) AS approved_by,
                   (SELECT e.stamp FROM events e
                    WHERE e.item=i.id AND e.action='approve'
                    ORDER BY e.rowid DESC LIMIT 1) AS approved_at
            FROM items i WHERE i.status='approved' ORDER BY i.id
        """)
        parts = []
        for row in rows:
            if states[code(row["id"])] != "ready":
                continue
            metadata = []
            for key, value in (("Approved-By", row["approved_by"]),
                               ("Approved-At", row["approved_at"]),
                               ("Supersedes", row["supersedes"]),
                               ("Effective-At", row["effective_at"])):
                if value:
                    metadata.append(f"{key}: {value}")
            header = f"## [{code(row['id'])}]\n"
            body = "\n".join(metadata + ["---", row["approved"]]) if metadata else row["approved"]
            parts.append(header + body + "\n")
        tmp = self.md.with_suffix(".tmp")
        tmp.write_text("\n".join(parts), encoding="utf-8")
        os.replace(tmp, self.md)

    def verify(self, x_review_key: str = Header(default="")):
        if not secrets.compare_digest(x_review_key.encode(), self.secret.encode()):
            raise HTTPException(403, "Hibás adminisztrátori kulcs.")

    def install(self, app, prefix=""):
        private = [Depends(self.verify)]

        @app.get(prefix + "/admin/knowledge")
        def admin():
            return FileResponse(Path(__file__).parent / "static" / "review.html")

        @app.post(prefix + "/suggestions", status_code=201)
        def submit(s: Suggestion):
            if not s.statement.strip():
                raise HTTPException(422, "Üres javaslat.")
            with self.db() as db:
                row = db.execute("INSERT INTO items(original,question,answer,evidence) VALUES(?,?,?,?)",
                                 (s.statement.strip(), s.question, s.answer, s.evidence))
                supersedes = clean_reference(s.supersedes, row.lastrowid)
                effective_at = clean_effective_at(s.effective_at)
                version = self.target_version(db, supersedes)
                db.execute("UPDATE items SET supersedes=?, effective_at=?, target_version=? WHERE id=?",
                           (supersedes, effective_at, version, row.lastrowid))
                return {"id": code(row.lastrowid)}

        @app.get(prefix + "/admin/items", dependencies=private)
        def items(response: Response):
            response.headers["Cache-Control"] = "no-store"
            with self.db() as db:
                db.execute("BEGIN")
                states = self.states(db)
                records = {r["id"]: dict(r, eligibility=states.get(code(r["id"])),
                                         active=code(r["id"]) in self.sources,
                                         label=code(r["id"]), events=[])
                           for r in db.execute("SELECT * FROM items ORDER BY id DESC")}
                for event in db.execute("SELECT * FROM events ORDER BY rowid"):
                    records[event["item"]]["events"].append(dict(event))
                return list(records.values())

        @app.post(prefix + "/admin/items/{number}/{action}", dependencies=private)
        def decide(number: int, action: str, decision: Decision):
            if action == "delete":
                clean(decision.reviewer)
                with self.db() as db:
                    current = db.execute("SELECT status FROM items WHERE id=?",
                                         (number,)).fetchone()
                    if current is None:
                        raise HTTPException(404)
                    if current["status"] != "revoked":
                        raise HTTPException(409, "Csak visszavont tételt lehet véglegesen törölni.")
                    result = db.execute("DELETE FROM items WHERE id=? AND status='revoked'",
                                        (number,))
                    if result.rowcount != 1:
                        raise HTTPException(409, "A tétel állapota megváltozott. Frissítsd a listát.")
                    db.execute("DELETE FROM events WHERE item=?", (number,))
                return {"status": "deleted", "active": code(number) in self.sources,
                        "deleted": True}
            transitions = {"approve": ("pending", "approved"), "reject": ("pending", "rejected"),
                           "revoke": ("approved", "revoked")}
            if action not in transitions:
                raise HTTPException(404)
            before, after = transitions[action]
            reviewer = clean(decision.reviewer)
            statement = clean(decision.statement) if action == "approve" else None
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                current = db.execute("SELECT * FROM items WHERE id=? AND status=?",
                                     (number, before)).fetchone()
                if current is None:
                    raise HTTPException(409, "A tétel állapota megváltozott. Frissítsd a listát.")
                if action == "approve":
                    supersedes = (current["supersedes"] if decision.supersedes is None
                                  else clean_reference(decision.supersedes, number))
                    effective_at = (current["effective_at"] if decision.effective_at is None
                                    else clean_effective_at(decision.effective_at))
                    version = self.target_version(db, supersedes)
                    if version and current["supersedes"] == supersedes and current["target_version"] != version:
                        raise HTTPException(409, "A forrás megváltozott vagy a verziója ismeretlen. "
                                                 "Ellenőrizd a dokumentumot és küldj be új javaslatot.")
                    db.execute("""UPDATE items SET status='approved', approved=?, supersedes=?,
                                  effective_at=?, target_version=? WHERE id=?""",
                               (statement, supersedes, effective_at, version, number))
                else:
                    db.execute("UPDATE items SET status=? WHERE id=?", (after, number))
                db.execute("INSERT INTO events(item,action,reviewer) VALUES(?,?,?)",
                           (number, action, reviewer))
                if action != "reject":
                    self.export(db)
            return {"status": after, "active": code(number) in self.sources}
