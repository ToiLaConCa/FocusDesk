"""Đoạn văn đệm và hàm lọc dùng chung cho các test luật 7 (câu tự viết, không lấy từ bộ câu đã chấm)."""
from backend.qgen import sinh_tai_lieu

VI = ("Sử học nghiên cứu các nguồn tư liệu còn lại để dựng lại đời sống của người xưa. "
      "Khảo cổ học là ngành khai quật và phân tích hiện vật nằm trong lòng đất để hiểu các nền văn hoá đã mất. "
      "Bản đồ học trình bày bề mặt trái đất lên mặt phẳng nhờ các phép chiếu toán học.")
EN = ("Historians compare written sources with physical remains in order to rebuild the daily life of past societies. "
      "Cartography is the discipline that represents the surface of the earth on a flat sheet with mathematical projections. "
      "Archivists protect fragile manuscripts from moisture and light inside sealed storage rooms.")


def cau_tu(dem, dong):
    """Các câu hỏi sinh ra từ đúng dòng văn này, đặt sau đoạn đệm."""
    kq, _ = sinh_tai_lieu(f"{dem}\n\n{dong}")
    cu, _ = sinh_tai_lieu(dem)
    da_co = {(q["hoi"], q["dap_an"]) for q in cu}
    return [q for q in kq if (q["hoi"], q["dap_an"]) not in da_co]


def loai(kq, *dang):
    return [q for q in kq if q["dang"].split(",")[0] in dang]
