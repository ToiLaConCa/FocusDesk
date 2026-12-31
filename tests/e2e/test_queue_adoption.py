"""Entries queued before queues were tagged by user must still be sent after the upgrade."""
from pathlib import Path

from playwright.sync_api import sync_playwright

DB_JS = Path(__file__).resolve().parents[2] / "frontend" / "js" / "db.js"


def test_untagged_queue_entries_belong_to_the_signed_in_user():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("https://queue.test/**", lambda r: r.fulfill(body="<p>", content_type="text/html"))
        page.goto("https://queue.test/")
        page.add_script_tag(path=str(DB_JS))
        result = page.evaluate(
            """async () => {
                const db = FocusDeckDB, ids = async (u) => (await db.getPendingSyncEvents(u)).map((e) => e.event_id);
                await db.put("sync_queue", {event_id: "old", type: "answer", payload: {}, seq: 1});
                await db.put("upload_queue", {upload_id: "up", subject_id: 1, status: "pending"});
                await db.setMeta("sync_failed", [{event_id: "bad"}]);
                localStorage.setItem("auth_token", "t");
                localStorage.setItem("auth_user", JSON.stringify({id: "user-a"}));
                const a = await ids();
                const uploads = (await db.getPendingUploads()).map((u) => u.upload_id);
                const failed = (await db.getSyncFailed()).map((f) => f.event_id);
                localStorage.setItem("auth_user", JSON.stringify({id: "user-b"}));
                return {a, uploads, failed, b: await ids()};
            }"""
        )
        browser.close()
    assert result == {"a": ["old"], "uploads": ["up"], "failed": ["bad"], "b": []}
