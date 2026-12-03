# Team

LAB 19 · Dataset từ environment của bạn. Nhóm 1–3 người · 105 phút trong buổi · nộp 12:45–13:00.

Hai phần: **environment** (task + verifier) và **dataset** (sinh → chấm → lọc). Nộp ba thứ: code, dataset, README một trang. Cách chấm: [RUBRIC.md](RUBRIC.md).

## Thông tin nhóm

- Tên nhóm (`TenNhom`, không dấu, không khoảng trắng): `NamPhong`
- Lớp: `L3B`
- Nơi nộp (repo, notebook hoặc thư mục; hình thức tự do, miễn người khác mở ra và hiểu được): `https://github.com/DoLyHoangNam/K5-L3B-Track3-DAY19-NamPhong-SyntheticDatasetLab`
- Task nhóm chọn: **ShiftGrid** — Environment xếp lịch ca làm việc có ràng buộc cứng (`reset`/`actions`/`step`/`verify` + Gemini API sinh & lọc synthetic dataset).

## Thành viên

Họ tên đầy đủ và MSSV của mọi thành viên. Nhóm một người chỉ điền dòng 1; nhóm hai người để trống dòng 3.

Vai do nhóm tự chia theo hai phần của lab:

- **Environment:** task, `reset` / action / `step`, chỗ model làm việc.
- **Verifier:** code trả PASS hoặc FAIL kèm lý do, và một ca đã thử lừa verifier (kết quả, và cách vá nếu lách được).
- **Dataset và README:** số lượt sinh, số giữ, vài mẫu bị loại kèm lý do, giới hạn còn thiếu.

| STT | Họ và tên | MSSV | Vai |
| --: | --------- | ---- | --- |
|   1 | Đỗ Lý Hoàng Nam | 2A202603777 | Phần 1: Environment (`env.py`, `reference_solver.py`), Verifier (`verifier.py` v1→v2) & Red-team (`test_redteam.py`) |
|   2 | Hoàng Thế Phong | 2A202603832 | Phần 2: Sinh dữ liệu bằng Gemini API (`generate.py`), Chấm/Lọc/Thống kê (`evaluate_filter.py`), Dataset & Báo cáo số liệu |
|   3 |           |      |     |

## Cá nhân

Mỗi thành viên tự viết một mục bên dưới (chép mẫu, đổi tiêu đề thành họ tên không dấu và MSSV, ví dụ `## NguyenVanAn-20241234`).

## DoLyHoangNam-2A202603777

### Phần việc phụ trách

Phần 1 — Environment, Reference Solver, Verifier, Red-team, Unit tests, công cụ Spot-check và phần báo cáo Environment/Verifier/Red-team trong `README.md`: `src/schema.py`, `src/env.py`, `src/reference_solver.py`, `src/verifier.py`, `src/spot_check.py`, `tests/test_redteam.py`, `tests/test_env_and_verifier.py`, `README.md`.

### Đóng góp cụ thể

- Thiết kế và cài đặt environment **ShiftGrid** (`reset(seed)`, `actions`, `step(action)`, `replay_schedule`) cho bài toán xếp lịch ca làm việc với 7 ràng buộc cứng (đủ nhân sự, đủ lead, không xếp ngày nghỉ, không làm 2 ca liên tiếp kể cả qua đêm, giới hạn `max_shifts`, không xếp cặp xung đột, đúng tập ca yêu cầu).
- Viết `reference_solver.py` (backtracking): phát hiện lỗi thiết kế ban đầu ở mức `medium` (`seed=27` vô nghiệm khi chỉ có 3 lead cho 10 ca), hiệu chỉnh lại số lead/nhân viên và kiểm chứng **50/50 seed** giải được & pass `verify_v2` ở cả 3 mức `easy`, `medium`, `hard`.
- Xây dựng verifier v1 (baseline) và thử lừa bằng 8 ca biên/exploit trong `tests/test_redteam.py`: phát hiện 6/8 ca lọt qua v1 (lịch rỗng `{}`, bỏ sót ca cuối, lặp nhân viên `["E1","E1"]`, nhân viên ảo `"E99"`, in nhiều khối JSON, vi phạm nghỉ qua đêm `D_evening -> D+1_morning`), sau đó vá triệt để trong `verify_v2` (0/8 ca lọt).
- Bổ sung 11 unit test chi tiết (`tests/test_env_and_verifier.py`), công cụ xuất phiếu chấm tay ngẫu nhiên (`src/spot_check.py`), và viết sẵn các mục Ý tưởng, Environment, Red-team, Lệnh kiểm chứng, Giới hạn trong `README.md`.
- Ghi nhận sử dụng AI coding assistant (Antigravity) hỗ trợ thiết kế khung code và kiểm thử.

### Bằng chứng

- File: `src/schema.py`, `src/env.py`, `src/reference_solver.py`, `src/verifier.py`, `src/spot_check.py`, `tests/test_redteam.py`, `tests/test_env_and_verifier.py`, `README.md`.
- Lệnh kiểm chứng:
  - `python -m src.reference_solver --difficulty medium --num-seeds 50`
  - `python -m tests.test_redteam`
  - `python -m unittest tests/test_env_and_verifier.py -v`
- Mã commit: `b56e725`, `d9a60eb` (và commit hoàn thiện Phần 1)

## HoangThePhong-2A202603832

### Phần việc phụ trách

Phần 2 — Sinh dữ liệu bằng Gemini API, hiệu chỉnh pilot, chấm lại, lọc/dedupe, xuất dataset, kiểm tra chéo (spot-check) và hoàn thiện báo cáo số liệu trong `README.md`: `src/generate.py`, `src/evaluate_filter.py`, thư mục `data/`, `README.md`.

### Đóng góp cụ thể

- Vận hành pipeline gọi Google AI Studio REST API (`src/generate.py`, pure Python stdlib, xử lý chứng chỉ SSL trên macOS bằng `SSL_CERT_FILE=/etc/ssl/cert.pem`) và kiểm tra danh sách model khả dụng trên `v1beta` sau khi `gemma-3-12b-it` và `gemini-2.5-flash-lite` báo `404` và `gemma-4-26b-a4b-it` chạm `MAX_TOKENS` 6/6 lần.
- Chạy 2 vòng pilot với `gemini-3.5-flash-lite` (`temperature=0.8`, `max_tokens=4096`) để chọn độ khó phù hợp:
  - Pilot 1 (`data/pilot_medium_runs.jsonl`, `medium`, 10 tasks × 4 = 40 runs): `v2 PASS = 6/40 (15.0%)`, `6/10 ALL_FAIL`, `23/40` chạm `MAX_TOKENS`.
  - Pilot 2 (`data/pilot_easy_runs.jsonl`, `easy`, 10 tasks × 4 = 40 runs): `v1 PASS = 31/40 (77.5%)`, `v2 PASS = 30/40 (75.0%)`, `6/10` task MIXED → đạt ngưỡng vàng 20%–75%.
- Chạy sinh chính thức ngày `2026-12-03`: **40 tasks (seeds 0..39) × 5 lượt = 200 runs** (`gemini-3.5-flash-lite`, `easy`, `temperature=0.8`, `max_tokens=4096`) lưu tại `data/raw_runs.jsonl`, rồi chạy `src/evaluate_filter.py`:
  - `v1 PASS = 159/200 (79.5%)`, `v2 PASS = 153/200 (76.5%)` — **`v2` chặn được 6 false positive thật từ output của LLM** (4 ca nghỉ qua đêm `CONSECUTIVE_SHIFT`, 1 ca `MULTIPLE_JSON_BLOCKS`, 1 ca `MISSING_FORMAT_MARKERS`).
  - Giữ lại **125 mẫu** sau dedupe (`data/dataset_kept.jsonl`, loại 28 bản PASS trùng lịch), xuất **28 cặp DPO** (`data/dpo_pairs.jsonl`, từ 28/40 task MIXED), loại **47 mẫu** (`data/dataset_rejected.jsonl` — phổ biến nhất là `UNAVAILABLE_VIOLATION`: 19 và `MISSING_FORMAT_MARKERS` do `MAX_TOKENS`: 19, tiếp theo `CONSECUTIVE_SHIFT`: 4, `CONFLICT_PAIR`: 4, `MULTIPLE_JSON_BLOCKS`: 1).
- Thực hiện kiểm tra chéo độc lập **20/20 mẫu** (10 PASS + 10 FAIL, `src/spot_check.py --n 20 --seed 19`, ghi nhận tại `data/spot_check_sheet.md`) khớp 100% với `verify_v2`, và cập nhật phần số liệu/giới hạn vào `README.md`.
- Ghi nhận sử dụng AI coding assistant (Antigravity) hỗ trợ vận hành pipeline, kiểm tra chéo độc lập và tổng hợp báo cáo.

### Bằng chứng

- File: `src/generate.py`, `src/evaluate_filter.py`, `data/raw_runs.jsonl`, `data/pilot_medium_runs.jsonl`, `data/pilot_easy_runs.jsonl`, `data/dataset_kept.jsonl`, `data/dataset_rejected.jsonl`, `data/dpo_pairs.jsonl`, `data/summary.json`, `data/spot_check_sheet.md`, `README.md`.
- Lệnh tính lại toàn bộ số liệu và xuất phiếu kiểm tra chéo:
  - `python3 -m src.evaluate_filter --input data/raw_runs.jsonl`
  - `python3 -m src.spot_check --n 20`
- Mã commit: (xem commit Phần 2 trên nhánh `main` sau khi push kết quả sinh dataset)
