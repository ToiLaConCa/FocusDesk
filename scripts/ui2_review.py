"""Pictures, video and long-task times of the approved UI2 screens on a throwaway server with a year of demo data.

usage: python scripts/ui2_review.py OUT_DIR [--shots] [--video] [--measure]
"""
import json
import random
import sqlite3
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import home_review as H

CARDS = (
    ("Độ phức tạp trung bình của tìm kiếm nhị phân trên mảng đã sắp xếp?", "O(log n)", "Mỗi bước bỏ đi một nửa phần còn lại."),
    ("Duyệt đồ thị theo chiều rộng (BFS) dùng cấu trúc nào?", "Hàng đợi", "Đỉnh được thăm theo đúng thứ tự phát hiện."),
    ("Heap sort trong trường hợp tệ nhất là bao nhiêu?", "O(n log n)", "Dựng heap O(n), rồi n lần lấy phần tử lớn nhất."),
    ("Duyệt trung tố cây BST cho ra dãy thế nào?", "Tăng dần", "Trái nhỏ hơn gốc, phải lớn hơn gốc."),
    ("Quick sort tệ nhất khi nào?", "Chốt luôn là phần tử lớn hoặc nhỏ nhất", "Mỗi lần chia chỉ bớt được một phần tử."),
)


def seed_year(db_path, user="user-0"):
    """A year of answers, chapters half known, cards due this week and some often wrong: enough to fill the progress page."""
    rng, today = random.Random(12), date.today()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        subjects = conn.execute("SELECT id, name FROM subjects WHERE user_id = ? ORDER BY id", (user,)).fetchall()
        for back in range(365):
            if back > 9 and rng.random() < 0.45:
                continue
            day = (today - timedelta(days=back)).isoformat()
            for _ in range(rng.choice((3, 6, 11, 18)) if back else 3):
                conn.execute(
                    "INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour) VALUES (?,?,?,'answer',?,?,8)",
                    (str(uuid.uuid4()), user, rng.choice(subjects)["id"], int(rng.random() < 0.85), day))
        first = subjects[0]["id"]
        doc = conn.execute("SELECT id FROM documents WHERE subject_id = ?", (first,)).fetchone()["id"]
        for n, chapter in enumerate(("Đồ thị", "Heap", "Quy hoạch động")):
            conn.execute("INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, content) VALUES (?,?,?,?,?,?)",
                         (user, first, doc, 50 + n, chapter, f"{chapter} trong môn DSA."))
        for subject in subjects:
            chunks = [r["id"] for r in conn.execute("SELECT id FROM chunks WHERE subject_id = ? ORDER BY id", (subject["id"],))]
            rows = conn.execute("SELECT id, last_result FROM questions WHERE subject_id = ? ORDER BY id", (subject["id"],)).fetchall()
            for n, q in enumerate(rows):
                chunk = chunks[n % len(chunks)]
                known = q["last_result"] is not None and rng.random() < 0.35 + 0.12 * (chunk % 5)
                due = (today + timedelta(days=rng.randrange(0, 12))).isoformat()
                conn.execute("UPDATE questions SET chunk_id = ?, repetitions = ?, next_review_date = CASE WHEN last_result IS NULL THEN next_review_date ELSE ? END WHERE id = ?",
                             (chunk, 3 if known else int(q["last_result"] is not None), due, q["id"]))
        for (text, answer, why), n, q in zip(
                CARDS, (3, 2, 2, 0, 0), conn.execute("SELECT id FROM questions WHERE subject_id = ? ORDER BY last_result IS NOT NULL, id LIMIT 5", (first,)).fetchall(), strict=False):
            conn.execute("UPDATE questions SET question = ?, flashcard_front = ?, flashcard_back = ?, explanation = ?, wrong_count = ?, repetitions = 0, options_json = ?, correct_index = 0 WHERE id = ?",
                         (text, text, answer, why, n, json.dumps([answer, "O(n²)", "Ngăn xếp", "Ngẫu nhiên"], ensure_ascii=False), q["id"]))
        for days_ago in (20, 13):  # What makes the known ones remembered (CONTRACT C29).
            day = (today - timedelta(days=days_ago)).isoformat()
            conn.execute(
                """INSERT INTO review_log (event_id, user_id, subject_id, question_id, answered_at, result, mode, format, quality, local_date, source)
                   SELECT ? || id, user_id, subject_id, id, ?, 'correct', 'daily', 'quiz', 4, ?, 'live' FROM questions WHERE user_id = ? AND repetitions = 3""",
                (f"known-{days_ago}-", day + "T08:00:00Z", day, user))
        # Last week as the server logs it: 7 days accuracy.
        asked = conn.execute("SELECT id, subject_id FROM questions WHERE user_id = ? AND last_result IS NOT NULL", (user,)).fetchall()
        for n in range(60):
            q, day = rng.choice(asked), (today - timedelta(days=n % 7)).isoformat()
            conn.execute(
                """INSERT INTO review_log (event_id, user_id, subject_id, question_id, answered_at, result, mode, format, quality, local_date, source)
                   VALUES (?,?,?,?,?,?,'daily','quiz',4,?,'live')""",
                (str(uuid.uuid4()), user, q["subject_id"], q["id"], day + "T08:00:00Z", "correct" if rng.random() < 0.88 else "wrong", day))


def open_cards(page):
    """The first subject's lesson as flashcards, at the fan."""
    page.evaluate("async () => { await launchDaySession(state.subjects[0].id, 4, 'flashcard'); }")
    page.wait_for_selector("#studyModal:not(.hidden)")
    page.wait_for_timeout(1300)


def drag(page, dx, dy=30, release=True, pause=20):
    box = page.locator("#flashcardEl").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.3
    page.mouse.move(x, y)
    page.mouse.down()
    for step in range(1, 13):
        page.mouse.move(x + dx * step / 12, y + dy * step / 12)
        page.wait_for_timeout(pause)
    if release:
        page.mouse.up()


def shots(demo, browser, out):
    for name, size in (("1280", (1280, 800)), ("390", (390, 844)), ("1920", (1920, 1080))):
        ctx, page = demo.page(browser, size)
        page.wait_for_timeout(1500)
        page.screenshot(path=out / f"app-home-{name}.png", full_page=name == "390")
        page.evaluate("switchTab('notes')")
        page.wait_for_timeout(3200)
        page.screenshot(path=out / f"app-stats-{name}.png", full_page=True)
        page.evaluate("switchTab('home')")
        open_cards(page)
        page.screenshot(path=out / f"app-fan-{name}.png")
        page.locator(".fc-fan-card").nth(2).evaluate("b => b.click()")
        page.wait_for_timeout(1200)
        page.screenshot(path=out / f"app-card-{name}.png")
        page.locator("#flashcardEl").click()
        page.wait_for_timeout(600)
        drag(page, 90, release=False)
        page.wait_for_timeout(200)
        page.screenshot(path=out / f"app-drag-{name}.png")
        page.mouse.up()
        page.wait_for_timeout(300)
        print(name, "errors:", page.errors, "overflow x:", page.evaluate("document.documentElement.scrollWidth - innerWidth"))
        ctx.close()


def video(demo, browser, out, size):
    box = {"width": size[0], "height": size[1]}
    ctx, page = demo.page(browser, size, record_video_dir=str(out / "raw"), record_video_size=box)
    page.wait_for_timeout(1200)
    page.evaluate("switchTab('notes')")
    page.wait_for_timeout(3500)
    page.locator("#progressFlame, .fire").first.click()
    page.wait_for_timeout(1300)
    page.evaluate("switchTab('home')")
    page.wait_for_timeout(1300)
    open_cards(page)
    for _ in range(3):
        page.locator("#fcShuffleBtn").click()
        page.wait_for_timeout(3000)
    page.locator(".fc-fan-card").nth(1).evaluate("b => b.click()")
    page.wait_for_timeout(1300)
    for dx, dy in ((60, -30), (170, 40), (-170, -60)):
        page.locator("#flashcardEl").click()
        page.wait_for_timeout(900)
        drag(page, dx, dy)
        page.wait_for_timeout(1500)
    ctx.close()
    Path(page.video.path()).rename(out / f"app-{size[0]}.webm")


def measure(demo, browser):
    """Longest main-thread task of each screen with the CPU four times slower."""
    ctx, page = demo.page(browser, (1280, 800))
    ctx.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": 4})
    page.evaluate("""() => { window.__long = [];
        new PerformanceObserver((l) => l.getEntries().forEach((e) => __long.push(Math.round(e.duration)))).observe({type: 'longtask'}); }""")
    for name, run in (("progress", lambda: page.evaluate("switchTab('notes')")), ("home", lambda: page.evaluate("switchTab('home')")),
                      ("progress again", lambda: page.evaluate("switchTab('notes')")), ("flame", lambda: page.locator("#progressFlame, .fire").first.click()),
                      ("fan", lambda: open_cards(page)), ("shuffle", lambda: page.locator("#fcShuffleBtn").click())):
        page.evaluate("window.__long = []")
        run()
        page.wait_for_timeout(3000)
        print(f"{name:15} tasks over 50 ms: {page.evaluate('__long')}")
    ctx.close()


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for flag, run in (("--shots", lambda d, b: shots(d, b, out)),
                      ("--video", lambda d, b: video(d, b, out, (1280, 800))), ("--video", lambda d, b: video(d, b, out, (390, 844))),
                      ("--measure", measure)):
        if flag not in sys.argv:
            continue
        with H.Demo() as demo, H.sync_playwright() as p:  # its own server: answers given in one part change the next
            seed_year(Path(demo.dir) / "moodlearn.db")
            browser = p.chromium.launch()
            run(demo, browser)
            browser.close()
