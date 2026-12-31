"""Home + dock review tool: 5 demo subjects on a throwaway server, screenshots, timings, video.

usage: python scripts/home_review.py [--out DIR] [--shots] [--measure] [--video] [--cpu 1|4]
Only touches a temporary DATA_DIR. AI is offline.
"""
import argparse
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
VIEWPORTS = {"1280": (1280, 720), "390": (390, 844)}
# name, icon, files, latest day, description, chapters
SUBJECTS = (
    ("DSA", "🧠", 18, 4, "Phân tích độ phức tạp Big-O, cây nhị phân, tìm kiếm & sắp xếp.", ("Big-O", "BST", "Sorting")),
    ("C++17", "💻", 14, 3, "Con trỏ, cấp phát động, OOP, template và chuẩn CMake.", ("Pointers", "OOP", "STL")),
    ("Luật ĐC", "📘", 9, 2, "Hệ thống pháp luật, hiến pháp và quy phạm cơ bản.", ("Hiến pháp", "Dân sự")),
    ("Tiếng Nhật", "🇯🇵", 22, 6, "Từ vựng sơ cấp Việt-Nhật, bảng chữ và mẫu câu giao tiếp.", ("Từ vựng", "Kana")),
    ("PPCS", "⚡", 11, 1, "Kiến trúc máy tính, bộ nhớ, thanh ghi & hệ điều hành.", ("Memory", "CPU")),
)


def seed(db_path, user="user-0"):
    """5 subjects with files, chapters, finished days, a streak and today's half-done day."""
    from backend.app.sync import record_change

    today = date.today()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    with conn:
        for s_idx, (name, icon, files, latest, desc, chapters) in enumerate(SUBJECTS):
            sid = conn.execute("INSERT INTO subjects (user_id, name, description, icon) VALUES (?,?,?,?)",
                               (user, name, desc, icon)).lastrowid
            record_change(conn, user, "subject", sid, "create")
            docs = []
            for n in range(files):
                docs.append(conn.execute(
                    """INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
                       VALUES (?,?,?,?,?,?,?)""",
                    (user, sid, f"{name}-{n + 1}.md", f"demo/{sid}-{n}.md", "md", 400, 1)).lastrowid)
            chunks = [conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, content) VALUES (?,?,?,?,?,?)",
                (user, sid, docs[i % len(docs)], i, chapter,
                 f"{chapter} là một phần của môn {name}. Nội dung mẫu số {i} dùng để sinh câu hỏi khi học thử.")).lastrowid
                for i, chapter in enumerate(chapters)]
            for day in range(latest + 1):
                # Finished days end yesterday; only the first subject has an open day, dated today: 2 of 5 done.
                is_open = s_idx == 0 and day == latest
                when = (today - timedelta(days=0 if is_open else latest - day + (s_idx > 0))).isoformat()
                done = 2 if is_open else 5
                sess = conn.execute(
                    """INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions,
                       completed_questions, correct_count, status, completed_at) VALUES (?,?,?,?,5,?,?,?,?)""",
                    (user, sid, day, when, done, done, "active" if is_open else "completed",
                     None if is_open else when + "T12:00:00")).lastrowid
                record_change(conn, user, "session", sess, "create")
                for q in range(5):
                    answered = q < done
                    qid = conn.execute(
                        """INSERT INTO questions (user_id, subject_id, chunk_id, session_id, question, options_json, correct_index,
                           explanation, flashcard_front, flashcard_back, gen_source, repetitions, last_result, next_review_date)
                           VALUES (?,?,?,?,?,?,0,?,?,?,'offline',?,?,?)""",
                        (user, sid, chunks[q % len(chunks)], sess, f"{name}: câu mẫu {day}.{q + 1}?",
                         json.dumps(["Đúng", "Sai", "Gần đúng", "Không rõ"], ensure_ascii=False), "Giải thích mẫu.",
                         f"{name} {day}.{q + 1}", "Mặt sau", int(answered), "1" if answered else None,
                         (today + timedelta(days=30)).isoformat() if answered else today.isoformat())).lastrowid
                    record_change(conn, user, "question", qid, "create")
                    if answered:
                        conn.execute(
                            """INSERT INTO study_logs (user_id, subject_id, question_id, mode, is_correct, quality, study_date, created_at)
                               VALUES (?,?,?,'quiz',1,4,?,?)""", (user, sid, qid, when, when + " 05:00:00"))
                        conn.execute(
                            """INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour)
                               VALUES (?,?,?,'answer',1,?,8)""", (str(uuid.uuid4()), user, sid, when))
    conn.close()


class Demo:
    def __init__(self, port=0, password=None):
        self.port, self.password = port, password or secrets.token_urlsafe(24)

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix="focusdesk-home-demo.")
        own = socket.socket()  # handed to the server: a port only looked up and closed can go to another server
        own.bind(("127.0.0.1", self.port))
        self.port = own.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        env = dict(os.environ, DATA_DIR=self.dir, BACKUP_DIR=self.dir + "/backups", AI_PROVIDER="offline", GEMINI_API_KEY="",
                   OPENAI_API_KEY="", FOCUSDESK_REQUIRE_VAULT="0", PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT),
                   PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring")
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app", "--fd", str(own.fileno()),
                                      "--log-level", "warning"], cwd=ROOT, env=env, pass_fds=(own.fileno(),))
        own.close()
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(self.url + "/api/health", timeout=0.5).close()
                    break
                except OSError:
                    time.sleep(0.1)
            body = json.dumps({"username": "user-0", "password": self.password, "device_name": "demo"}).encode()
            req = urllib.request.Request(self.url + "/api/auth/setup", data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as resp:
                self.token = json.loads(resp.read())["token"]
            seed(Path(self.dir) / "moodlearn.db")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        self.proc.terminate()
        self.proc.wait(timeout=10)
        shutil.rmtree(self.dir, ignore_errors=True)

    def page(self, browser, size, **kw):
        ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, **kw)
        ctx.add_init_script(f"""localStorage.setItem('auth_token', '{self.token}');
            localStorage.setItem('auth_user', JSON.stringify({{id: 'user-0', username: 'user-0'}}));
            localStorage.setItem('today_mood', 'normal');""")
        page = ctx.new_page()
        page.errors = []
        page.on("console", lambda m: m.type == "error" and page.errors.append(m.text))
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(self.url, wait_until="networkidle")
        page.evaluate("() => { closeModal('authModal'); closeModal('moodModal'); }")
        page.wait_for_function("() => document.querySelectorAll('.subject-tile').length === 5")
        page.wait_for_timeout(900)
        return ctx, page


def shots(demo, browser, out):
    info = {}
    for name, size in VIEWPORTS.items():
        ctx, page = demo.page(browser, size, device_scale_factor=2)
        page.screenshot(path=out / f"home-{name}.png")
        page.locator(".bottom-nav").screenshot(path=out / f"dock-home-{name}.png")
        page.evaluate("showSWUpdateNotice()")
        page.screenshot(path=out / f"notice-{name}.png")
        page.evaluate("document.querySelector('#updateNotice').classList.add('hidden')")
        page.evaluate("() => { const g = document.querySelector('#subjectGrid'); g.scrollTop = 1e6; window.scrollTo(0, 1e6); }")
        page.wait_for_timeout(200)
        page.screenshot(path=out / f"home-{name}-end.png")
        info[name] = page.evaluate("""() => ({
            chips: [...document.querySelectorAll('.subject-tile')].map((t) =>
                [t.querySelector('.tile-title-text').textContent, [...t.querySelectorAll('.tile-topic-chip')].map((c) => c.textContent),
                 t.querySelector('.tile-meta-mobile').textContent]),
            chaptersOnDevice: state.subjectChapters, progress: document.querySelector('#topProgress').textContent,
            streak: document.querySelector('#sidebarStreakCount').textContent,
            xp: document.querySelector('#homeExpNextText').textContent, overflowX: document.documentElement.scrollWidth - innerWidth})""")
        page.evaluate("() => { window.scrollTo(0, 0); return switchTab('path'); }")
        page.wait_for_timeout(700)
        page.locator(".bottom-nav").screenshot(path=out / f"dock-path-{name}.png")
        info[name]["consoleErrors"] = page.errors
        ctx.close()
    print(json.dumps(info, ensure_ascii=False, indent=1))


OBSERVE = """() => {
  window.__ev = []; window.__long = []; window.__props = {};
  new PerformanceObserver((l) => l.getEntries().forEach((e) => e.interactionId && __ev.push([e.name, e.duration])))
    .observe({type: 'event', durationThreshold: 16, buffered: false});
  new PerformanceObserver((l) => l.getEntries().forEach((e) => __long.push(Math.round(e.duration)))).observe({type: 'longtask'});
  const scan = () => { document.getAnimations().forEach((a) => (a.effect?.getKeyframes?.() || []).forEach((k) => Object.keys(k)
    .filter((p) => !['offset', 'computedOffset', 'easing', 'composite'].includes(p))
    .forEach((p) => { (__props[p] ||= {})[a.animationName || a.transitionProperty || '?'] = 1; }))); requestAnimationFrame(scan); };
  scan();
}"""


def measure_one(demo, browser, rate, name, size):
    rows = []
    ctx, page = demo.page(browser, size)
    page.context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": rate})
    page.evaluate(OBSERVE)
    page.wait_for_timeout(400)
    # Self-check: a fixed amount of work in a click handler must show up, and grow with the throttling.
    page.evaluate("""() => { const b = document.createElement('button'); b.id = 'probe'; b.textContent = 'probe';
        b.style.cssText = 'position:fixed;top:0;left:0;z-index:9999';
        b.onclick = () => { let x = 0; for (let i = 0; i < 6e7; i++) x += Math.sqrt(i); window.__x = x; };
        document.body.append(b); }""")
    page.locator("#probe").click()
    page.wait_for_timeout(1500)
    ev, longs = page.evaluate("() => [__ev.map((e) => e[1]), __long.slice()]")
    assert longs and max(ev, default=0) >= max(longs) - 8, f"instrument is blind: {ev} {longs}"
    rows.append({"cpu": f"{rate}x", "view": name, "action": "(tự kiểm: chặn cố ý)", "inp_ms": max(ev), "long_ms": longs})
    page.evaluate("() => document.querySelector('#probe').remove()")
    tab = lambda t: page.locator(f".nav-item[data-tab={t}]").click()
    actions = [("tab Cá nhân", lambda: tab("profile")), ("tab Trang chủ", lambda: tab("home")),
               ("tab Chatbot", lambda: tab("chatbot")), ("tab Trang chủ 2", lambda: tab("home")),
               ("tab Luyện tập", lambda: tab("path")), ("tab Trang chủ 3", lambda: tab("home")),
               ("gõ tìm kiếm", lambda: page.locator("#subjectSearchInput").press_sequentially("big", delay=60)),
               ("xoá tìm kiếm", lambda: [page.keyboard.press("Backspace") for _ in range(3)]),
               ("bấm Học", lambda: page.locator(".tile-study-btn").first.click())]
    for label, act in actions:
        page.evaluate("() => { __ev.length = 0; __long.length = 0; }")
        act()
        page.wait_for_timeout(900 if rate == 1 else 1600)
        ev, longs = page.evaluate("() => [__ev.map((e) => e[1]), __long.slice()]")
        rows.append({"cpu": f"{rate}x", "view": name, "action": label, "inp_ms": max(ev, default=0), "long_ms": longs})
    props = page.evaluate("() => __props")
    rows.append({"cpu": f"{rate}x", "view": name, "animated": {k: sorted(v) for k, v in props.items()}})
    ctx.close()
    return rows


def measure(demo, browser, out, rates=(1, 4)):
    """Per action: input-to-next-paint (Event Timing, 8 ms steps, <16 = below threshold) and long tasks."""
    rows = [r for rate in rates for name, size in VIEWPORTS.items() for r in measure_one(demo, browser, rate, name, size)]
    (out / f"measure-{'-'.join(map(str, rates))}x.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))


def video(demo, browser, out):
    for name, size in VIEWPORTS.items():
        tmp = tempfile.mkdtemp(prefix="focusdesk-home-video.")
        ctx, page = demo.page(browser, size, record_video_dir=tmp, record_video_size={"width": size[0], "height": size[1]})
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(900)
        for t in ("profile", "chatbot", "home", "path", "notes", "home"):
            page.locator(f".nav-item[data-tab={t}]").click()
            page.wait_for_timeout(800)
        ctx.close()
        shutil.move(page.video.path(), out / f"home-{name}.webm")
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / ".shots" / "home")
    for flag in ("shots", "measure", "video"):
        ap.add_argument("--" + flag, action="store_true")
    ap.add_argument("--cpu", type=int, choices=(1, 4), help="measure only this CPU slowdown")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with Demo() as demo, sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for name, fn in (("shots", shots), ("measure", measure), ("video", video)):
            if getattr(args, name):
                fn(demo, browser, args.out, *([(args.cpu,)] if name == "measure" and args.cpu else []))
        browser.close()


if __name__ == "__main__":
    main()
