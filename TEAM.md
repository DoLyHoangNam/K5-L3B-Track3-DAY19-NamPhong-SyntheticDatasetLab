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

Phần 2 — Sinh dữ liệu bằng Gemini API, chấm lại, lọc/dedupe, xuất dataset và tổng hợp số liệu: `src/generate.py`, `src/evaluate_filter.py`, thư mục `data/`.

### Đóng góp cụ thể

- Cài đặt pipeline gọi Gemini API (`src/generate.py`, pure Python stdlib, có backoff/retry và resume) và script chấm/lọc/thống kê tái lập (`src/evaluate_filter.py`).
- Chạy pilot đo pass rate để chọn độ khó phù hợp, sau đó chạy sinh chính thức: `[điền số task N × k lượt, model Gemini, ngày chạy, số PASS v1/v2, số giữ sau dedupe, số loại và lý do loại phổ biến nhất]`.
- Kiểm tra chéo thủ công `[điền số mẫu, vd: 25/25]` mẫu ngẫu nhiên với verifier v2 và viết phần số liệu/giới hạn trong `README.md`.
- Ghi nhận sử dụng AI coding assistant (Antigravity) hỗ trợ thiết kế khung pipeline.

### Bằng chứng

- File: `src/generate.py`, `src/evaluate_filter.py`, `data/raw_runs.jsonl`, `data/dataset_kept.jsonl`, `data/dataset_rejected.jsonl`, `data/summary.json`.
- Lệnh tính lại toàn bộ số liệu:
  - `python -m src.evaluate_filter --input data/raw_runs.jsonl`
- Mã commit: `[điền sau khi commit kết quả sinh dataset]`
