"""`FocusDesk --self-test`: học thử một buổi trong app thật, không cửa sổ, không mạng, với dữ liệu tạm.

Hai lượt, mỗi lượt một tiến trình: lượt 1 tạo tên, môn, tài liệu, trả lời, ghi chú, đặt PIN; lượt 2 mở lại, mở khoá, xem còn đủ không, xuất và nhập bản sao lưu.
Sai ở bước nào thì `Sai` mang tên bước đó.
"""
import base64
import hashlib
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BAI = """Ngăn xếp là cấu trúc dữ liệu hoạt động theo nguyên tắc vào sau ra trước.
Hàng đợi là cấu trúc dữ liệu hoạt động theo nguyên tắc vào trước ra trước.
Bảng băm là cấu trúc dữ liệu ánh xạ khóa tới giá trị thông qua hàm băm.
Đồ thị là cấu trúc dữ liệu gồm các đỉnh và các cạnh nối chúng.
Ma trận là cấu trúc dữ liệu xếp các phần tử theo hàng và cột.
Cấu trúc dữ liệu tuyến tính bao gồm ngăn xếp, hàng đợi và danh sách liên kết.""".splitlines()
SINH = """Osmosis is the movement of water across a membrane from low to high solute concentration.
Diffusion is the movement of particles from high to low concentration.
The three types of muscle are skeletal muscle, cardiac muscle, and smooth muscle.
Meiosis was first described in 1876 by Oscar Hertwig.
Mitosis is the division of a cell into two identical cells.""".splitlines()
# SM-2 tính tay cho câu mới (số lần 0, hệ số 2,5): điểm -> (số lần, số ngày, hệ số)
LAN_DAU = {5: (1, 1, 2.6), 4: (1, 1, 2.5), 3: (1, 1, 2.36), 1: (0, 1, 2.5)}


class Sai(Exception):
    pass


def chan_mang() -> None:
    """Từ đây tiến trình này chỉ nối được tới 127.0.0.1."""
    def nghe(ten, tham_so):
        if ten == "socket.connect":
            dia_chi = tham_so[1]
            may = dia_chi[0] if isinstance(dia_chi, tuple) else "127.0.0.1"                # ổ cắm trong máy (AF_UNIX) có địa chỉ là chuỗi
        elif ten == "socket.getaddrinfo":
            may = tham_so[0]
        else:
            return
        if may not in ("127.0.0.1", b"127.0.0.1", None):
            raise OSError(f"self-test: app định nối ra ngoài, tới {may}")
    sys.addaudithook(nghe)


def _docx() -> bytes:
    import docx
    d = docx.Document()
    d.add_heading("Cell biology", 1)
    for cau in SINH:
        d.add_paragraph(cau)
    ra = io.BytesIO()
    d.save(ra)
    return ra.getvalue()


def _pptx() -> bytes:
    import pptx
    p = pptx.Presentation()
    trang = p.slides.add_slide(p.slide_layouts[1])
    trang.shapes.title.text = "Cấu trúc dữ liệu"
    trang.placeholders[1].text = "\n".join(BAI)
    ra = io.BytesIO()
    p.save(ra)
    return ra.getvalue()


def _pdf() -> bytes:
    """Một trang PDF có chữ, viết tay vì không thư viện nào của app tạo được."""
    chu = b"BT /F1 9 Tf 20 780 Td 11 TL " + b" ".join(b"(%s) Tj T*" % cau.encode() for cau in SINH) + b" ET"
    vat = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
           b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
           b"<</Length %d>>stream\n%s\nendstream" % (len(chu), chu), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    ra, vi_tri = b"%PDF-1.4\n", []
    for so, noi_dung in enumerate(vat, 1):
        vi_tri.append(len(ra))
        ra += b"%d 0 obj%s endobj\n" % (so, noi_dung)
    bang = b"".join(b"%010d 00000 n \n" % v for v in vi_tri)
    return ra + b"xref\n0 6\n0000000000 65535 f \n" + bang + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(ra)


# Tạo từ _pdf() bằng pypdf với AES-256, user_password="", khoá quyền in/sao chép/sửa (P=0).
_PDF_AES_B64 = (
    "JVBERi0xLjQKJeLjz9MKMSAwIG9iago8PAovUHJvZHVjZXIgPGMxZWNlOWQzNjk5MDQ3YjI2ZTAwNTk1NTQ4MzY2NGQ4MTIzYWQ0MjVjODRmMTE5M2ZkOTVjY2I4ZjM1YzViNGQ+Cj4+CmVuZG9iagoyIDAgb2JqCjw8Ci9UeXBlIC9QYWdlcwovQ291bnQgMQovS2lkcyBbIDQgMCBSIF0KPj4KZW5kb2JqCjMgMCBvYmoKPDwKL1R5cGUgL0NhdGFsb2cKL1BhZ2VzIDIgMCBSCi9PdXRsaW5lcyA3IDAgUgo+PgplbmRvYmoKNCAwIG9iago8PAovVHlwZSAvUGFnZQovTWVkaWFCb3ggWyAwIDAgNjAwIDgwMCBdCi9Db250ZW50cyA1IDAgUgovUmVzb3VyY2VzIDw8Ci9Gb250IDw8Ci9GMSA2IDAgUgo+Pgo+PgovUGFyZW50IDIgMCBSCj4+CmVuZG9iago1IDAgb2JqCjw8Ci9MZW5ndGggNDQ4Cj4+CnN0cmVhbQqlbLxBMSOSMzUyZRLJJmvNEVosHocJk31lmFMI/FQK4Zvbj2zqwwguXICWIFMzhZyn5/ch1VaCwAjokKdN7a/guTg7Wrx/vf0DexyxLuxoxVF4KbldhNa6uDowzNlUEH5E+8A2YyU2T+cUKvqZsPAnXDqABANeEjtGbmOS9KJi0d3DNn5Ngub5EmgGx2LogkL+r1pu0p1aV9rAVwnPlwukOVk9ckb9cYxaZophsfyTRgNx2aR5DXFyIkQg4M73WxQFiA+G9fTD5SFC5dTr08xYNwH3qCM1s6B+sdNF9FiiEw19yA1xOrytQoXMtehUMzLm8vzq6sJYHRyOMVd1Di2F2kXRkhhNMWW30LP6GgESufwzhTyWexIdfYCxChIP0DmydqKBwJ/rSjgmrOQf4oPCZunVYSIkohbbo1DdjnVgksPBcKtmxYLkueLyTOmHqceIZewkF7u8Dq7/WNN0IeCyt5jhy9ksiEMRLmJ+kNE4TT0TeatXxbbxXOI2p8d8ETJQEF7cT86tUizruoxsdxrb7z4FM7s+sSlZO5rr8RkzCbUzrajOql4h3W0LoFIQjAVZlS98SZdvM/sjewEH6y7+CmVuZHN0cmVhbQplbmRvYmoKNiAwIG9iago8PAovVHlwZSAvRm9udAovU3VidHlwZSAvVHlwZTEKL0Jhc2VGb250IC9IZWx2ZXRpY2EKPj4KZW5kb2JqCjcgMCBvYmoKPDwKPj4KZW5kb2JqCjggMCBvYmoKPDwKL1YgNQovUiA2Ci9MZW5ndGggMjU2Ci9QIDAKL0ZpbHRlciAvU3RhbmRhcmQKL08gPDViMzc0YTIwNGQxNGExYTY2ZmM1ZjFiMjBkYzU4MDVhM2MxMzAzMzJhMzcxMjE0MzM0M2MzNGQxYWZhOGFjOGU0MDdmYmQxOTJiZmQ2Y2Q3N2VmYTVlMDIzNTIzZTQxYz4KL1UgPGFhMDA3ZTI0YTgxYWU5NTZhNWNmYTc2MzA4ZDBiNmYyYzFhYzlkNjg2YzdiM2UyOTdhNzJkNDcwN2YyZTFkZDBmMmY1YTc1MTU5NzIwYTc3Y2Y3OTY2MDVlOWE3YWFiMT4KL0NGIDw8Ci9TdGRDRiA8PAovQXV0aEV2ZW50IC9Eb2NPcGVuCi9DRk0gL0FFU1YzCi9MZW5ndGggMzIKPj4KPj4KL1N0bUYgL1N0ZENGCi9TdHJGIC9TdGRDRgovT0UgPDg5MzZjOTAxN2QwYWRmYWY4YWI4MWI3NDE5ZGRkNjExNTdjZGEwMTQ3ZDM2YzI3YmFiN2NlMjQ4ZTkwOWFjNWI+Ci9VRSA8NzM1OGU0ZmQ5YWRkOTBmOGM0NGY1ODU2OWI5OThmMDk4Y2M3MWZkMzk3OGNiNmJjOWEyMzk3MWU1YWIzYzZiND4KL1Blcm1zIDxjMWNiN2MyYzZiNjc3NDEzZWZjZmFiNWUxYjlmYzcyOD4KPj4KZW5kb2JqCnhyZWYKMCA5CjAwMDAwMDAwMDAgNjU1MzUgZiAKMDAwMDAwMDAxNSAwMDAwMCBuIAowMDAwMDAwMTEzIDAwMDAwIG4gCjAwMDAwMDAxNzIgMDAwMDAgbiAKMDAwMDAwMDIzNyAwMDAwMCBuIAowMDAwMDAwMzY1IDAwMDAwIG4gCjAwMDAwMDA4NjQgMDAwMDAgbiAKMDAwMDAwMDkzNCAwMDAwMCBuIAowMDAwMDAwOTU1IDAwMDAwIG4gCnRyYWlsZXIKPDwKL1NpemUgOQovUm9vdCAzIDAgUgovSW5mbyAxIDAgUgovSUQgWyA8MzUzNzMzMzEzODMzMzIzMjY0MzA2NjM4MzkzOTM2NjI2NDMyMzgzMTM2NjUzMDMyMzA2NTMwNjU2NTM2MzczMj4gPDM1MzczMzMxMzgzMzMyMzI2NDMwNjYzODM5MzkzNjYyNjQzMjM4MzEzNjY1MzAzMjMwNjUzMDY1NjUzNjM3MzI+IF0KL0VuY3J5cHQgOCAwIFIKPj4Kc3RhcnR4cmVmCjE1MDEKJSVFT0YK"
)


def _pdf_aes() -> bytes:
    """Bản PDF mã hoá AES-256 mở không cần mật khẩu (chỉ khoá in/sao chép/sửa)."""
    return base64.b64decode(_PDF_AES_B64)


class Goi:
    def __init__(self, cong: int, khoa: str):
        self.goc, self.khoa = f"http://127.0.0.1:{cong}", khoa

    def tho(self, cach, duong, du_lieu=None, loai=None, **dau):
        dau = {"Cookie": f"fd={self.khoa}", **({"Content-Type": loai} if loai else {}), **dau}
        yeu_cau = urllib.request.Request(self.goc + duong, data=du_lieu, headers=dau, method=cach)
        try:
            with urllib.request.urlopen(yeu_cau, timeout=30) as tra_loi:
                return tra_loi.status, tra_loi.read()
        except urllib.error.HTTPError as loi:
            return loi.code, loi.read()

    def __call__(self, cach, duong, than=None):
        ma, du_lieu = self.tho(cach, duong, None if than is None else json.dumps(than).encode(), "application/json")
        if ma >= 300:
            raise Sai(f"{cach} {duong} trả {ma}: {du_lieu[:200].decode(errors='replace')}")
        return json.loads(du_lieu)

    def tai_len(self, mon, ten, du_lieu):
        ranh = uuid.uuid4().hex
        truong = {"subject_id": mon, "upload_id": str(uuid.uuid4()), "sha256": hashlib.sha256(du_lieu).hexdigest()}
        than = b"".join(f'--{ranh}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in truong.items())
        than += f'--{ranh}\r\nContent-Disposition: form-data; name="file"; filename="{ten}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
        ma, tra = self.tho("POST", "/api/uploads", than + du_lieu + f"\r\n--{ranh}--\r\n".encode(), f"multipart/form-data; boundary={ranh}")
        if ma != 202:
            raise Sai(f"tải {ten} lên trả {ma}: {tra[:200].decode(errors='replace')}")
        return json.loads(tra)["job_id"]


def _dung(dieu, buoc):
    if not dieu:
        raise Sai(buoc)


def _cho_xong(goi, viec, ten):
    han = time.monotonic() + 60
    while True:
        v = goi("GET", f"/api/jobs/{viec}")
        if v["status"] in ("ready", "failed"):
            return v
        if time.monotonic() > han:
            raise Sai(f"{ten}: quá 60 giây chưa tạo xong câu hỏi")
        time.sleep(0.05)


def _tra_loi(cau, phien, ngay, **them):
    luc = datetime.combine(ngay, datetime.now().time()).astimezone(timezone.utc).isoformat()
    return {"event_id": str(uuid.uuid4()), "type": "answer", "client_ts": luc,
            "payload": {"question_id": cau["id"], "session_id": phien, "local_date": ngay.isoformat(), **them}}


def _tuong(goi, khoa_sai):
    """Chỉ cửa sổ của app vào được, và mọi tệp giao diện có mặt trong gói."""
    for ten, dau in (("thiếu cookie", {"Cookie": ""}), ("sai cookie", {"Cookie": f"fd={khoa_sai}"}), ("sai Host", {"Host": "localhost"})):
        _dung(goi.tho("GET", "/api/health", **dau)[0] == 403, f"{ten} mà vẫn vào được")
    _dung(goi("GET", "/api/health")["desktop"] is True, "server không ở chế độ app máy tính")
    _dung(b"<html data-desktop " in goi.tho("GET", "/")[1], "trang chủ không phải của app máy tính")
    danh_sach = re.search(r"ASSETS = \[(.*?)\]", goi.tho("GET", "/sw.js")[1].decode(), re.S)
    tep = re.findall(r'"(/[^"]*)"', danh_sach.group(1)) if danh_sach else []
    _dung(len(tep) > 40, "không đọc được danh sách tệp giao diện")
    for t in tep:
        _dung(goi.tho("GET", t)[0] == 200, f"thiếu tệp giao diện {t}")


def luot_1(goi) -> dict:
    _tuong(goi, "x" * 43)
    _dung(goi("GET", "/api/desktop")["user"] is None, "dữ liệu mới mà đã có người dùng")
    goi("POST", "/api/desktop/name", {"name": "Người thử"})
    mon = goi("POST", "/api/subjects", {"name": "Tự kiểm tra"})["id"]

    so = {}
    for ten, du_lieu in (("bai.txt", "\n\n".join(BAI).encode()), ("bai.docx", _docx()), ("bai.pptx", _pptx()), ("bai.pdf", _pdf()), ("bai_aes.pdf", _pdf_aes())):
        viec = _cho_xong(goi, goi.tai_len(mon, ten, du_lieu), ten)
        _dung(viec["status"] == "ready", f"{ten} không đọc được: {viec['error']}")
        so[ten] = viec["result"]["questions_count"]
    _dung(so["bai.txt"] > 0 and so["bai.docx"] > 0 and so["bai_aes.pdf"] > 0, f"không có câu hỏi: {so}")
    hong = _cho_xong(goi, goi.tai_len(mon, "hong.pdf", b"%PDF-1.4 hong"), "hong.pdf")
    _dung(hong["status"] == "failed" and hong["error"]["detail"], "file hỏng mà không báo lỗi")

    cau = goi("GET", f"/api/subjects/{mon}/review")["questions"]
    _dung(len(cau) == sum(so.values()), f"xem lại thấy {len(cau)} câu, tài liệu tạo {so}")
    theo_dang = {}
    for c in cau:
        theo_dang.setdefault(c["dang"], []).append(c)
    _dung(set(theo_dang) == {"trac_nghiem", "tu_go", "lat_the", "liet_ke"}, f"chỉ có các dạng {sorted(theo_dang)}")

    buoi = goi("POST", f"/api/subjects/{mon}/sessions/start", {"mood": "normal"})
    _dung(len(buoi["questions"]) > 0, "buổi học không có câu nào")
    nay, qua = date.today(), date.today() - timedelta(days=1)
    chon, chon_sai = theo_dang["trac_nghiem"][:2]
    go, the, ke = theo_dang["tu_go"][0], theo_dang["lat_the"][0], theo_dang["liet_ke"][0]
    dau = [(_tra_loi(chon, None, nay, mode="quiz", selected_index=chon["correct_index"], confidence="sure", response_ms=9000), 5),
           (_tra_loi(chon_sai, None, nay, mode="quiz", selected_index=(chon_sai["correct_index"] + 1) % 4, response_ms=9000), 1),
           (_tra_loi(go, None, nay, mode="quiz", answer_text=go["options"][0]), 5),
           (_tra_loi(the, None, nay, mode="flashcard", quality=4), 4),
           (_tra_loi(ke, None, nay, mode="flashcard", quality=3), 3)]
    # Câu thứ sáu học hôm qua và hôm nay, đúng cả hai lần: lần hai cách 6 ngày.
    lap = theo_dang["lat_the"][1]
    hai_lan = [_tra_loi(lap, None, qua, mode="flashcard", quality=5), _tra_loi(lap, None, nay, mode="flashcard", quality=5)]

    ket_qua = {}
    for su_kien in [*(e for e, _ in dau), *hai_lan]:
        kq = goi("POST", "/api/sync/push", {"device_id": "tu-kiem-tra", "events": [su_kien]})
        _dung(kq["accepted"] == [su_kien["event_id"]], f"câu trả lời không được nhận: {kq}")
        ket_qua.update(kq["results"])
    for su_kien, diem in dau:
        kq, (lan, ngay, he_so) = ket_qua[su_kien["event_id"]], LAN_DAU[diem]
        co = (kq["quality"], kq["repetitions"], kq["interval_days"], round(kq["ease_factor"], 2), kq["next_review_date"])
        can = (diem, lan, ngay, he_so, (nay + timedelta(days=ngay)).isoformat())
        _dung(co == can, f"lịch ôn khác SM-2 tính tay: {co}, cần {can}")
    kq = ket_qua[hai_lan[1]["event_id"]]
    _dung((kq["repetitions"], kq["interval_days"], kq["next_review_date"]) == (2, 6, (nay + timedelta(days=6)).isoformat()), f"lần ôn thứ hai: {kq}")

    gui_lai = goi("POST", "/api/sync/push", {"device_id": "tu-kiem-tra", "events": [dau[0][0]]})
    _dung(gui_lai["duplicate"] == [dau[0][0]["event_id"]] and not gui_lai["accepted"], "gửi lại một câu trả lời thì bị tính hai lần")
    goi("POST", "/api/notes", {"title": "Ghi chú thử", "content_md": "Nội dung **đậm**", "subject_id": mon})
    man_hinh = _man_hinh(goi, mon)
    _dung(len(goi("POST", "/api/desktop/pin", {"pin": "2580"})["recovery"]) == 19, "đặt PIN mà không có mã khôi phục")
    return {"mon": mon, "so": so, "su_kien": dau[0][0], "man_hinh": man_hinh}


def _man_hinh(goi, mon) -> dict:
    """Những gì phải y nguyên ở lần mở sau."""
    trang_chu = goi("GET", "/api/bootstrap")
    return {"ten": goi("GET", "/api/desktop")["user"]["name"],
            "hom_nay": trang_chu["studied_today_count"], "chuoi": trang_chu["streak"],
            "cau": [(c["id"], c["question"], c["state"]) for c in goi("GET", f"/api/subjects/{mon}/review")["questions"]],
            "exp": goi("GET", "/api/game")["exp"],
            "ghi_chu": [(n["title"], n["content_md"]) for n in goi("GET", "/api/notes")],
            "tai_lieu": sorted(t["filename"] for t in goi("GET", f"/api/subjects/{mon}/documents")),
            "tien_do": goi("GET", "/api/progress")}


def luot_2(goi, truoc: dict) -> None:
    _dung(goi.tho("GET", "/api/bootstrap")[0] == 423, "chưa nhập PIN mà vẫn đọc được dữ liệu")
    _dung(goi.tho("POST", "/api/desktop/unlock", b'{"pin": "0000"}', "application/json")[0] == 403, "PIN sai mà không bị từ chối")
    goi("POST", "/api/desktop/unlock", {"pin": "2580"})
    _dung(json.loads(json.dumps(_man_hinh(goi, truoc["mon"]))) == truoc["man_hinh"], "mở lại app thì dữ liệu khác lúc tắt")
    _dung(truoc["man_hinh"]["hom_nay"] == 6, f"hôm nay học 6 câu nhưng app đếm {truoc['man_hinh']['hom_nay']}")
    lai = goi("POST", "/api/sync/push", {"device_id": "tu-kiem-tra", "events": [truoc["su_kien"]]})
    _dung(lai["duplicate"] == [truoc["su_kien"]["event_id"]], "sau khi mở lại, câu trả lời cũ bị tính thêm lần nữa")
    ma, ban_sao = goi.tho("GET", "/api/desktop/backup")
    _dung(ma == 200, "không xuất được bản sao lưu")
    ma, tra = goi.tho("POST", "/api/desktop/restore", ban_sao, "application/zip")
    _dung(ma == 200 and json.loads(tra)["documents"] == len(truoc["man_hinh"]["tai_lieu"]), f"không nhập được bản sao lưu vừa xuất: {tra[:200]!r}")


def chay(goi, thu_muc: Path, luot: int):
    tep = thu_muc / "tu_kiem_tra.json"
    if luot == 1:
        kq = luot_1(goi)
        tep.write_text(json.dumps(kq), encoding="utf-8")
        return kq["so"]
    return luot_2(goi, json.loads(tep.read_text(encoding="utf-8")))
