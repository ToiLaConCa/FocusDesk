"""Pictures, video and long-task times of a lesson (choose, quiz, result slip, flashcards), demo data on a throwaway server.

usage: python scripts/quiz_review.py OUT_DIR [--shots] [--video] [--measure]
"""
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import home_review as H

LONG = ("Cho mảng đã sắp xếp gồm một triệu phần tử nguyên phân biệt. Khi tìm một giá trị không có trong mảng bằng tìm kiếm nhị phân, "
        "phát biểu nào mô tả đúng nhất số lần so sánh ở trường hợp xấu nhất, và vì sao nó không phụ thuộc vào giá trị cần tìm?")
WHY_BINARY = ("Mỗi bước chia đôi không gian tìm kiếm nên số lần so sánh tối đa là log2(n).\n\nVì sao các lựa chọn khác sai:\n"
              "- O(1): chỉ đúng khi phần tử giữa trúng ngay lần đầu, không phải trung bình.\n"
              "- O(n): là của tìm kiếm tuần tự.\n- O(n log n): là của việc sắp xếp mảng, không phải tìm.")
QS = [
 ("Big-O", "Độ phức tạp thời gian trung bình của thuật toán Tìm kiếm Nhị phân (Binary Search) trên mảng đã sắp xếp?",
  ["O(1)", "O(log n)", "O(n)", "O(n log n)"], 1, WHY_BINARY),
 ("BST", "Duyệt cây nhị phân tìm kiếm theo thứ tự nào cho dãy tăng dần?", ["Tiền thứ tự", "Trung thứ tự", "Hậu thứ tự", "Theo tầng"], 1,
  "Trung thứ tự đi trái, gốc, phải nên các khoá ra theo thứ tự tăng dần."),
 ("Sorting", "Thuật toán nào sắp xếp ổn định?", ["Heap sort", "Quick sort", "Merge sort", "Selection sort"], 2,
  "Merge sort giữ nguyên thứ tự tương đối của các phần tử bằng nhau."),
 ("Big-O", LONG, ["Khoảng 20 lần, vì mỗi lần so sánh loại bỏ một nửa số phần tử còn lại cho tới khi hết",
  "Khoảng 1.000 lần, vì thuật toán nhảy từng khối có kích thước bằng căn bậc hai của số phần tử",
  "Khoảng 500.000 lần, vì trung bình phải xét một nửa số phần tử trong mảng trước khi dừng lại",
  "Đúng một triệu lần, vì phải xét hết mọi phần tử mới chắc chắn là không có giá trị cần tìm"], 0,
  "log2 của một triệu xấp xỉ 20. Mỗi bước bỏ đi một nửa nên số bước chỉ phụ thuộc vào kích thước mảng, không phụ thuộc giá trị cần tìm."),
] + [("BST", f"Câu ôn số {i}: chiều cao nhỏ nhất của cây nhị phân có 7 nút (tính theo số tầng)?", ["2", "3", "4", "7"], 1, "Cây đầy đủ 3 tầng chứa 7 nút.") for i in range(5, 11)]
OPEN_SID = 1

base_seed = H.seed
def seed(db, user="user-0"):
    from backend.app.sync import record_change
    base_seed(db, user)
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    with c:
        s = c.execute("SELECT * FROM daily_sessions WHERE status='active' AND subject_id=?", (OPEN_SID,)).fetchone()
        chunk = {r["chapter"]: r["id"] for r in c.execute("SELECT id, chapter FROM chunks WHERE subject_id=?", (OPEN_SID,))}
        c.execute("UPDATE questions SET session_id=(SELECT id FROM daily_sessions WHERE subject_id=? AND day_number=0) WHERE session_id=?", (OPEN_SID, s["id"]))
        c.execute("UPDATE daily_sessions SET total_questions=10, completed_questions=0, correct_count=0 WHERE id=?", (s["id"],))
        for ch, q, o, k, ex in QS:
            qid = c.execute("""INSERT INTO questions (user_id, subject_id, chunk_id, session_id, question, options_json, correct_index, explanation,
              flashcard_front, flashcard_back, source_excerpt, gen_source, repetitions, next_review_date) VALUES (?,?,?,?,?,?,?,?,?,?,?,'gemini',0,?)""",
              (user, OPEN_SID, chunk[ch], s["id"], q, json.dumps(o, ensure_ascii=False), k, ex, q, o[k],
               "Mỗi bước loại bỏ một nửa đoạn còn lại.", date.today().isoformat())).lastrowid
            record_change(c, user, "question", qid, "create")
        record_change(c, user, "session", s["id"], "update")
    c.close()
H.seed = seed

SIZES = {"1280": (1280, 800), "390": (390, 844)}


def open_lesson(page):
    page.evaluate("() => launchDaySession(1, 4)")
    page.wait_for_selector("#lessonChoose")
    page.wait_for_timeout(700)


def way(page, mode):
    page.locator(f".lesson-way[data-way='{mode}']").click()


def open_quiz(page):
    open_lesson(page)
    way(page, "quiz")
    page.wait_for_selector("#quizOptions .quiz-opt")
    page.wait_for_timeout(700)


def opt(page, i):
    page.locator(f'#quizOptions .quiz-opt[data-idx="{i}"]').click()


def conf(page, c):
    page.locator(f'.quiz-conf-btn[data-confidence="{c}"]').click()


def nxt(page):
    page.locator("#arenaNextBtn").click()
    page.wait_for_timeout(350)


def answer(page, right, confidence="sure"):
    good = page.evaluate("StudySession.currentEntry(state.arena).question.correct_index")
    opt(page, good if right else (good + 2) % 4)
    page.wait_for_timeout(250)
    conf(page, confidence)
    page.wait_for_selector("#quizFeedback .feedback-box")


def swipe(page, right):
    page.locator("#flashcardEl").click()
    page.wait_for_timeout(500)
    page.keyboard.press("ArrowRight" if right else "ArrowLeft")
    page.wait_for_timeout(900)


def turn_all(page):
    """All cards of the deck, the second one forgotten."""
    page.locator(".fc-fan-card").first.press("Enter")
    page.wait_for_timeout(900)
    n = 0
    while page.locator("#flashcardEl").count():
        swipe(page, n != 1)
        n += 1


def shots(demo, browser, out, name):
    ctx, page = demo.page(browser, SIZES[name], has_touch=name == "390")

    def snap(label, wait=900):
        page.wait_for_timeout(wait)
        page.screenshot(path=out / f"app-{label}-{name}.png")

    open_lesson(page)
    snap("0-chon-kieu")
    way(page, "quiz")
    snap("1-cau-hoi")
    answer_index = page.evaluate("StudySession.currentEntry(state.arena).question.correct_index")
    opt(page, answer_index)
    snap("2-chon-dap-an")
    conf(page, "sure")
    snap("3-dung")
    nxt(page)
    answer(page, False)
    snap("4-sai")
    for n in range(8):
        nxt(page)
        if n == 1:
            snap("chu-dai")
        answer(page, n not in (1, 5))
        if n == 1:
            snap("chu-dai-sai")
        if n == 4:
            snap("chuoi-dung", 2000)
    nxt(page)
    snap("5-phieu-ket-qua", 2600)
    page.locator("#lessonRetryWrongBtn").click()
    snap("on-lai-cau-sai")
    page.locator("#arenaCloseBtn").click()
    page.wait_for_timeout(500)
    open_lesson(page)
    way(page, "flashcard")
    snap("xoe-bai", 1400)
    page.locator(".fc-fan-card").first.press("Enter")
    page.wait_for_timeout(900)
    page.locator("#flashcardEl").click()
    snap("the-mat-sau")
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(900)
    n = 1
    while page.locator("#flashcardEl").count():
        swipe(page, n not in (2, 4))
        n += 1
    snap("6-doc-xong")
    print(name, "errors:", page.errors, "overflow x:", page.evaluate("document.documentElement.scrollWidth - innerWidth"))
    ctx.close()


def video(demo, browser, out, name):
    size = SIZES[name]
    ctx, page = demo.page(browser, size, record_video_dir=str(out / "raw"), record_video_size={"width": size[0], "height": size[1]})
    open_lesson(page)
    way(page, "quiz")
    for right in (True, True, True, False, True, False, True, True, True, True):
        page.wait_for_timeout(900)
        answer(page, right)
        page.wait_for_timeout(1900 if right else 2200)
        nxt(page)
    page.wait_for_timeout(3500)
    ctx.close()
    Path(page.video.path()).rename(out / f"quiz-{name}.webm")


def measure(demo, browser, out, name):
    """Input-to-next-paint and tasks over 50 ms with the CPU four times slower."""
    ctx, page = demo.page(browser, SIZES[name])
    ctx.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": 4})
    page.evaluate(H.OBSERVE)
    open_lesson(page)
    page.wait_for_timeout(1500)
    steps = [
        ("chọn Trắc nghiệm", lambda: way(page, "quiz")), ("chọn đáp án", lambda: opt(page, 1)), ("Chắc chắn, đúng", lambda: conf(page, "sure")),
        ("Câu tiếp theo", lambda: page.locator("#arenaNextBtn").click()), ("chọn đáp án", lambda: opt(page, 3)), ("Đoán, sai", lambda: conf(page, "guess")),
        ("Câu tiếp theo", lambda: page.locator("#arenaNextBtn").click()), ("đứng chờ", lambda: page.wait_for_timeout(1000)),
        ("Không biết", lambda: page.locator("#quizDontKnowBtn").click()), ("đóng", lambda: page.locator("#arenaCloseBtn").click()),
    ]
    for label, act in steps:
        page.evaluate("() => { __ev.length = 0; __long.length = 0; }")
        act()
        page.wait_for_timeout(2200)
        events, longs = page.evaluate("() => [__ev.map((e) => e[1]), __long.slice()]")
        loops = page.evaluate("document.getAnimations().filter((a) => a.playState === 'running' && a.effect.getComputedTiming().iterations === Infinity && a.effect.target.checkVisibility()).length")
        print(f"{name:5} {label:18} tap {max(events, default=0):4} ms   tasks over 50 ms: {longs}   endless loops: {loops}")
    print("animated:", json.dumps({k: sorted(v) for k, v in page.evaluate("__props").items()}, ensure_ascii=False))
    ctx.close()


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for run in (shots, video, measure):
        if f"--{run.__name__}" not in sys.argv:
            continue
        for name in SIZES:
            with H.Demo() as demo, H.sync_playwright() as p:  # its own server: a finished lesson changes what the next part finds
                browser = p.chromium.launch()
                run(demo, browser, out, name)
                browser.close()
