"""C10: v21 adds questions.source_key. Version 20 is the database of 1.0.1, which people have on their machines."""
import asyncio
import hashlib
import sqlite3
import uuid

import pytest
from material import material

from backend.app import config, database, jobs
from backend.app.database import MIGRATIONS, init_db


@pytest.fixture(autouse=True)
def own_database(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AI_ENABLED", False)
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "old.db")
    monkeypatch.setattr(jobs.worker, "start", lambda: None)  # The tests run each job themselves.


@pytest.fixture
def used_in_1_0_1(client):
    """A document with questions, one of them changed; then exactly the columns and the version 1.0.1 has."""
    path = database.DB_PATH
    subject = client.post("/api/subjects", json={"name": "Cũ"}).json()["id"]
    _add(client, subject)
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE questions SET question = 'Đã sửa ở 1.0.1', ease_factor = 1.9 WHERE id = (SELECT MIN(id) FROM questions)")
        conn.execute("ALTER TABLE questions DROP COLUMN source_key")
        conn.execute("DELETE FROM schema_version WHERE version > 20")
    conn.close()
    return path, subject


def _add(client, subject):
    content = material().read_bytes()
    sent = client.post("/api/uploads", files={"file": ("bài cũ.txt", content, "text/plain")},
                       data={"subject_id": subject, "upload_id": str(uuid.uuid4()), "sha256": hashlib.sha256(content).hexdigest()}).json()
    asyncio.run(jobs.execute_job(sent["job_id"]))
    assert client.get(f"/api/jobs/{sent['job_id']}").json()["status"] == "ready"


def _rows(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name != 'schema_version'")]
    rows = {t: [{k: r[k] for k in r.keys() if k != "source_key"} for r in conn.execute(f"SELECT * FROM {t}")] for t in tables}
    keys = [r[0] for r in conn.execute("SELECT source_key FROM questions ORDER BY id")] if conn.execute("SELECT 1 FROM pragma_table_info('questions') WHERE name = 'source_key'").fetchone() else None
    version = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
    conn.close()
    return rows, keys, version


def test_the_upgrade_keeps_every_row_and_a_power_cut_leaves_1_0_1(used_in_1_0_1, monkeypatch):
    path, _ = used_in_1_0_1
    before, keys, version = _rows(path)
    assert (keys, version) == (None, 20) and len(before["questions"]) > 5

    def broken(conn):
        database._migration_v21_question_source(conn)
        raise RuntimeError("power cut")

    monkeypatch.setattr(database, "MIGRATIONS", [*MIGRATIONS[:20], (21, "broken", broken)])
    with pytest.raises(RuntimeError):
        init_db()
    assert _rows(path) == (before, None, 20)
    monkeypatch.setattr(database, "MIGRATIONS", MIGRATIONS[:21])
    for _ in range(2):  # the second start finds nothing to do
        init_db()
        assert _rows(path) == (before, [hashlib.sha256(material().read_bytes()).hexdigest()] * len(before["questions"]), 21)
    column = sqlite3.connect(path).execute("SELECT type, \"notnull\", dflt_value FROM pragma_table_info('questions') WHERE name = 'source_key'").fetchone()
    assert column == ("TEXT", 0, None)


@pytest.mark.parametrize("deleted_in", ["1.0.1", "1.2.0"])
def test_a_document_of_1_0_1_deleted_and_added_again(used_in_1_0_1, client, deleted_in):
    path, subject = used_in_1_0_1
    before = _rows(path)[0]["questions"]
    if deleted_in == "1.0.1":
        with sqlite3.connect(path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("DELETE FROM documents")
        conn.close()
        init_db()
        assert set(_rows(path)[1]) == {None}
    else:
        init_db()
        document = client.get(f"/api/subjects/{subject}/documents").json()[0]["id"]
        client.delete(f"/api/documents/{document}?subject_id={subject}")
    _add(client, subject)
    after = _rows(path)[0]["questions"]
    attached = [q for q in after if q["phan_id"]]
    assert len(attached) == len(before)
    if deleted_in == "1.2.0":  # the changed one is found by its source
        assert [(q["id"], q["question"], q["ease_factor"]) for q in after] == [(q["id"], q["question"], q["ease_factor"]) for q in before]
    else:  # nothing tells where the changed one came from: it stays, and the original is made again
        assert len(after) == len(before) + 1 and after[0]["question"] == "Đã sửa ở 1.0.1" and after[0]["phan_id"] is None
