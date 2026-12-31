# Mô phỏng v2

Git commit `e0580ed`

Chạy từ thư mục gốc với Python của dự án.

```sh
python -m backend.sim.run --out docs/results/sim-v2 --seed 1
python -m backend.sim.benchmark --out docs/results/sim-v2 --seed 1 --repeats 1
python -m backend.sim.sensitivity --out docs/results/sim-v2 --seeds 10 --items 100 --days 60
```

Lần chạy chuẩn dùng seed 1, 100 thẻ, 60 ngày và `lapse_model=reset`. Cấu hình đầy đủ trong [params.json](params.json).

Cột `lapse_model` trong `summary.csv`, `daily_retention.csv`, `seeds10_runs.csv` và `seeds10_summary.csv` ghi cách cập nhật S khi quên (`reset` hoặc `halve`).

| Bộ tham số | s0 | growth | s_reset |
|---|---:|---:|---:|
| fast-forget | 0.5 | 1.5 | 0.25 |
| medium | 1 | 2 | 0.5 |
| slow-forget | 2 | 2.5 | 1 |

Các lịch gồm leitner, fixed-expanding (1, 3, 7, 14, 30, 60 ngày), sm2 và fixed-3 (extra).
SM-2 dùng graded=True. Quên cho q = 1. Nhớ cho q = 5 khi R ≥ 0.9, 4 khi 0.7 ≤ R < 0.9, 3 khi R < 0.7. R được tính trước khi ôn.

Phân tích độ nhạy dùng seed 1..10 cho từng tổ hợp 100 thẻ, 60 ngày, ba bộ tham số trên, bốn lịch và hai cách cập nhật S khi quên. `reset` đặt S về max(0.1, 0.5 × s0), còn `halve` đặt S về max(0.1, 0.5 × S hiện tại). Khi nhớ, cả hai nhân S với growth.

[240 lần chạy](seeds10_runs.csv) tạo [24 dòng tổng hợp](seeds10_summary.csv) và [biểu đồ R](sensitivity_mean_retention.png). Mỗi cặp cột `_mean` và `_std` ghi trung bình và độ lệch chuẩn mẫu (ddof = 1). `days_above_0.9` là tỷ lệ ngày đạt R ≥ 0.9. Riêng `reviews_to_hold_0.9` chỉ tính trên `reached_n` seed giữ được ngưỡng đến ngày cuối. Trung bình để trống khi không seed nào đạt, độ lệch chuẩn để trống khi có dưới hai giá trị.

[seeds10_before_after.csv](seeds10_before_after.csv) được thêm ngày 26/12/2026, sau khi đã xem các kết quả trên: nhớ trước và sau khi ôn, cho ba nhóm trên và hai nhóm mới (s0 = 4 và 8, growth 2.5). Chạy bằng `python -m backend.sim.before_review --out docs/results/sim-v2`, tham số chốt ở commit `e8b8f2c`.

Benchmark dùng seed 1, 30 ngày cho A và B, n ban đầu bằng 1000, 10000, 100000. B thêm n // 50 và lấy 20 mỗi ngày. C lấy 1000 lần từ mỗi heap. Mỗi phép đo chạy một lần. Thời gian phụ thuộc máy.
