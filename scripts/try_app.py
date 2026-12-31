"""Runs the app with throwaway demo data, to try it by hand. usage: python scripts/try_app.py [port]  (Ctrl-C stops it and deletes the data)

Never touches the real data: own DATA_DIR in /tmp, AI offline, 127.0.0.1 only. The page asks you to create the account:
the password is typed there and nowhere else.
"""
import signal
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import home_review as H
from boss_seed import seed_boss

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with H.Demo(port=int(sys.argv[1]) if len(sys.argv) > 1 else 8899) as demo:
        seed_boss(Path(demo.dir) / "moodlearn.db")
        # The demo account only served to make the data: the visitor creates the real one.
        with sqlite3.connect(Path(demo.dir) / "moodlearn.db") as conn:
            conn.execute("DELETE FROM auth_tokens")
            conn.execute("DELETE FROM users")
        print(f"{demo.url}  |  tự tạo tài khoản khi mở lần đầu  |  dữ liệu tạm: {demo.dir}", flush=True)
        try:
            demo.proc.wait()
        except KeyboardInterrupt:
            pass
