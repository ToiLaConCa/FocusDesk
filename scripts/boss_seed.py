"""Demo lessons for the boss battle and the rail: every subject of the demo stands at another point (used by try_app.py)."""
import json
import random
import sqlite3
import uuid
from datetime import date, timedelta

# question, right answer, three wrong ones, explanation, Bloom level
DSA = (
    ("Độ phức tạp trung bình của tìm kiếm nhị phân trên mảng đã sắp xếp?", "O(log n)", "O(n)", "O(n log n)", "O(1)", "Mỗi bước bỏ đi một nửa phần còn lại.", 1),
    ("Duyệt đồ thị theo chiều rộng (BFS) dùng cấu trúc nào?", "Hàng đợi", "Ngăn xếp", "Heap", "Bảng băm", "Đỉnh được thăm theo đúng thứ tự phát hiện.", 1),
    ("Heap sort trong trường hợp tệ nhất là bao nhiêu?", "O(n log n)", "O(n²)", "O(n)", "O(log n)", "Dựng heap O(n), rồi n lần lấy phần tử lớn nhất, mỗi lần O(log n).", 1),
    ("Duyệt trung tố cây BST cho ra dãy thế nào?", "Tăng dần", "Giảm dần", "Theo thứ tự chèn", "Ngẫu nhiên", "Trái nhỏ hơn gốc, phải lớn hơn gốc.", 2),
    ("Quick sort tệ nhất khi nào?", "Chốt luôn là phần tử lớn nhất hoặc nhỏ nhất", "Mảng toàn số chẵn", "Mảng có độ dài lẻ", "Chốt luôn là trung vị", "Mỗi lần chia chỉ bớt được một phần tử.", 2),
    ("Cấu trúc nào cho phép thêm và lấy phần tử cùng ở một đầu?", "Ngăn xếp", "Hàng đợi", "Danh sách kề", "Cây đỏ đen", "Vào sau ra trước (LIFO).", 1),
    ("Dijkstra không dùng được khi đồ thị có gì?", "Cạnh trọng số âm", "Chu trình", "Nhiều hơn một thành phần liên thông", "Đỉnh bậc 1", "Đỉnh đã chốt có thể còn đường ngắn hơn đi qua cạnh âm.", 2),
    ("Bảng băm dùng chuỗi: tìm một khoá mất bao lâu ở trường hợp tệ nhất?", "O(n)", "O(1)", "O(log n)", "O(n²)", "Mọi khoá rơi vào cùng một ô thì phải dò cả chuỗi.", 2),
    ("Cây AVL giữ chênh lệch chiều cao hai cây con tối đa là mấy?", "1", "0", "2", "log n", "Lệch 2 thì phải xoay.", 1),
    ("Merge sort cần thêm bao nhiêu bộ nhớ với mảng?", "O(n)", "O(1)", "O(log n)", "O(n²)", "Bước trộn cần một mảng phụ.", 1),
    ("DFS đệ quy trên đồ thị V đỉnh, E cạnh (danh sách kề) chạy trong bao lâu?", "O(V + E)", "O(V · E)", "O(V²) luôn luôn", "O(E log V)", "Mỗi đỉnh thăm một lần, mỗi cạnh xét tối đa hai lần.", 2),
    ("Muốn lấy phần tử nhỏ nhất nhiều lần và vẫn thêm mới, chọn cấu trúc nào?", "Heap nhỏ nhất", "Mảng đã sắp xếp", "Danh sách liên kết đơn", "Ngăn xếp", "Thêm và lấy đều O(log n); mảng đã sắp xếp phải dời phần tử khi thêm.", 3),
    ("Quy hoạch động hợp với bài toán có hai đặc điểm nào?", "Bài toán con lặp lại và cấu trúc con tối ưu", "Dữ liệu ngẫu nhiên và nhiều chiều", "Đồ thị có chu trình và trọng số âm", "Dãy đã sắp xếp và không trùng", "Lặp lại thì lưu kết quả có lợi; cấu trúc con tối ưu thì ghép được lời giải.", 2),
    ("Xoá nút có hai con trong BST: thay nó bằng nút nào?", "Nút nhỏ nhất của cây con phải", "Nút gốc của cây con trái", "Lá bất kỳ", "Nút lớn nhất của cây con phải", "Nút kế tiếp theo thứ tự trung tố giữ nguyên tính chất BST.", 3),
    ("Chèn lần lượt 1, 2, 3, 4, 5 vào BST thường thì cây cao mấy tầng?", "5", "3", "2", "4", "Mỗi khoá mới đều đi sang phải: cây thành một đường thẳng.", 3),
    ("Kruskal dùng cấu trúc nào để biết cạnh mới có tạo chu trình không?", "Tập rời nhau (Union–Find)", "Hàng đợi ưu tiên", "Ngăn xếp", "Ma trận kề", "Hai đầu cùng một tập thì thêm cạnh sẽ tạo chu trình.", 2),
    ("Dãy gần như đã sắp xếp, thuật toán nào chạy gần O(n)?", "Insertion sort", "Selection sort", "Heap sort", "Quick sort với chốt đầu dãy", "Mỗi phần tử chỉ phải dời vài bước.", 3),
    ("Mảng động nhân đôi khi đầy: thêm vào cuối tốn bao nhiêu, tính trung bình nhiều lần?", "O(1)", "O(n)", "O(log n)", "O(n log n)", "Chi phí chép chia đều cho các lần thêm trước đó.", 3),
    ("Tìm đường ngắn nhất trên đồ thị không trọng số, cách nào gọn nhất?", "BFS từ đỉnh nguồn", "Dijkstra với heap", "Bellman–Ford", "Floyd–Warshall", "BFS thăm theo số cạnh tăng dần nên lần đầu tới là ngắn nhất.", 3),
    ("Cần dãy con tăng dài nhất của 10⁵ số trong 1 giây, chọn độ phức tạp nào?", "O(n log n)", "O(n²)", "O(2ⁿ)", "O(n³)", "n² là 10¹⁰ phép tính; tìm nhị phân trên dãy đuôi đưa về n log n.", 4),
    ("Đệ quy tính Fibonacci ngây thơ chậm vì lý do nào?", "Tính lại cùng một bài toán con rất nhiều lần", "Dùng phép cộng số lớn", "Tràn ngăn xếp ngay từ n = 5", "Không có điều kiện dừng", "Cây gọi có khoảng 1,6ⁿ nút nhưng chỉ n giá trị khác nhau.", 2),
    ("Đồ thị có hướng sắp xếp tô-pô được khi nào?", "Không có chu trình", "Liên thông mạnh", "Mọi đỉnh có bậc chẵn", "Có đúng một đỉnh nguồn", "Có chu trình thì không đỉnh nào đứng trước được.", 2),
)
# subject: study days before today, answered today, share of right answers, fights before (number, attempt, result, stars, days ago)
PLANS = {
    "DSA": (14, 0, 0.84, ()),  # today is day 15: the minor boss
    "C++17": (11, 2, 0.78, ()),  # day 12 has begun
    "Luật ĐC": (29, 0, 0.9, ((1, 1, "won", 3, 14),)),  # today is day 30: the main boss
    "Tiếng Nhật": (17, 0, 0.7, ((1, 1, "lost", 0, 3),)),  # a rematch
    "PPCS": (3, 0, 0.95, ()),
}


def seed_boss(db_path, user="user-0"):
    """Replaces the lessons of the demo subjects with days of real answers, so stars, cards and bosses are worked out by the app."""
    from backend.app.answering import record_answer
    from backend.app.logic.exp import load_game_config

    rng, today, rules = random.Random(24), date.today(), load_game_config()["boss"]
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        for subject in conn.execute("SELECT id, name FROM subjects WHERE user_id = ? ORDER BY id", (user,)).fetchall():
            sid, (days, open_answers, share, fights) = subject["id"], PLANS[subject["name"]]
            for delete in ("DELETE FROM questions WHERE subject_id = ?", "DELETE FROM daily_sessions WHERE subject_id = ?",
                           "DELETE FROM study_logs WHERE subject_id = ?", "DELETE FROM activity_log WHERE subject_id = ?"):
                conn.execute(delete, (sid,))
            chunks = [r["id"] for r in conn.execute("SELECT id FROM chunks WHERE subject_id = ? ORDER BY id", (sid,))]
            pool = [conn.execute(
                """INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index, explanation,
                   flashcard_front, flashcard_back, gen_source, bloom, next_review_date) VALUES (?,?,?,?,?,0,?,?,?,'offline',?,?)""",
                (user, sid, chunks[n % len(chunks)], text, json.dumps([right, *wrong], ensure_ascii=False), why, text, right, level,
                 today.isoformat())).lastrowid for n, (text, right, *wrong, why, level) in enumerate(_bank(subject["name"]))]
            for number in range(days + bool(open_answers)):
                back = days - number
                when = (today - timedelta(days=back)).isoformat()
                lesson = conn.execute(
                    "INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, status, created_at) VALUES (?,?,?,?,10,'active',?)",
                    (user, sid, number, when, when + " 01:00:00")).lastrowid
                asked = [pool[(number * 10 + n) % len(pool)] for n in range(10)]
                for minute, question in enumerate(asked[: 10 if back else open_answers]):
                    conn.execute("UPDATE questions SET session_id = ? WHERE id = ?", (lesson, question))
                    record_answer(conn, user, question, event_id=str(uuid.uuid4()), selected_index=0 if rng.random() < share else 1,
                                  confidence="sure", session_id=lesson, local_date=when, local_hour=8, client_ts=f"{when}T01:{minute:02d}:00Z")
            for number, attempt, result, stars, ago in fights:
                kind = "minor" if number % 2 else "main"
                conn.execute(
                    """INSERT INTO boss_battles (user_id, subject_id, number, attempt, kind, questions, hp, hearts, started_on, finished_on,
                       result, stars, score, bonus_exp) VALUES (?,?,?,?,?,'[]',?,?,?,?,?,?,?,?)""",
                    (user, sid, number, attempt, kind, rules[kind]["hp"], rules[kind]["hearts"], *[(today - timedelta(days=ago)).isoformat()] * 2,
                     result, stars, 3500 if stars else 1300, rules[kind]["win_exp"] + 20 if stars else 0))


def _bank(name):
    if name == "DSA":
        return DSA
    return [(f"{name}: câu mẫu {n + 1}, đâu là đáp án đúng?", "Đáp án đúng", "Đáp án gần đúng", "Đáp án sai", "Không câu nào đúng",
             "Giải thích mẫu.", n % 4 + 1) for n in range(24)]
