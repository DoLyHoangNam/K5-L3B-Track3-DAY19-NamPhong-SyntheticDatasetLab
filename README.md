# LAB 19 · ShiftGrid — Synthetic Dataset từ Environment Xếp Lịch Ca Làm Việc

- **Nhóm:** `NamPhong` · **Lớp:** `L3B` · **Thành viên:** Đỗ Lý Hoàng Nam (`2A202603777`), Hoàng Thế Phong (`2A202603832`) — chi tiết phân công tại [TEAM.md](TEAM.md).
- **Trạng thái hiện tại:** Đã hoàn tất cả Phần 1 (Environment, Reference Solver, Verifier v1/v2, Red-team & Unit tests) và Phần 2 (hiệu chỉnh pilot, sinh chính thức 200 lượt bằng Gemini API, chấm lọc dedupe, xuất DPO & spot-check 20/20 mẫu).

---

## 1. Ý tưởng & Environment (`ShiftGrid`)

**Bài toán:** Lập lịch phân công nhân viên cho $D$ ngày (mỗi ngày 2 ca `morning`, `evening`) thỏa mãn **7 ràng buộc cứng** cùng lúc:
1. Bao phủ đúng và đủ toàn bộ ca yêu cầu (`D1_morning`..`D{D}_evening`), không thiếu/thừa ca.
2. Mỗi ca có ít nhất `min_staff = 2` nhân viên hợp lệ và **không trùng lặp**.
3. Mỗi ca có ít nhất 1 nhân viên vai trò `lead`.
4. Không xếp nhân viên vào ngày thuộc danh sách nghỉ phép (`unavailable_days`).
5. Không làm 2 ca liên tiếp (cả trong ngày `morning -> evening` lẫn **qua đêm** `D{d}_evening -> D{d+1}_morning`).
6. Tổng số ca mỗi nhân viên không vượt `max_shifts`.
7. Không xếp cặp nhân viên xung đột (`conflicts`) vào cùng một ca.

**Kiến trúc 4 phần trong [src/env.py](src/env.py):**
- `reset(seed)`: sinh bài toán tất định (cùng seed luôn ra cùng đề), có 3 mức độ khó (`easy`: 3 ngày/6 NV, `medium`: 5 ngày/8 NV, `hard`: 6 ngày/9 NV).
- `actions`: `assign(slot, employee)`, `unassign(slot, employee)`, `submit()`.
- `step(action)` & `replay_schedule(schedule)`: cập nhật state từng bước và ghi lại `trajectory`.
- `verify_v2(task, raw_text)`: chấm tự động bằng code, trả `PASS` hoặc `FAIL` kèm `reason_code` và danh sách lỗi chi tiết.

**Kiểm chứng task bằng Reference Solver ([src/reference_solver.py](src/reference_solver.py)):**
- Trong quá trình thiết kế ban đầu, mức `medium` dùng `3 lead / 7 NV` cho 10 ca làm `seed=27` **vô nghiệm** (quá ít tổng công suất lead). Sau khi kiểm chứng bằng backtracking solver và điều chỉnh lên `4 lead / 8 NV` (`medium`) và `4 lead / 9 NV` (`hard`), toàn bộ **50/50 seed** ở cả 3 mức `easy`, `medium`, `hard` đều giải được và vượt qua `verify_v2` 100%.

---

## 2. Verifier & Tự thử lừa (Red-team `v1 -> v2`)

Trước khi dùng verifier để lọc dataset, nhóm đóng vai một model "lười" viết 8 ca tấn công trong [tests/test_redteam.py](tests/test_redteam.py) để phá verifier sơ khai (`verify_v1`), sau đó vá thành `verify_v2`:

| Ca thử lừa (Adversarial case) | Kỳ vọng | `v1` | `v2` | Mã lỗi `v2` & Cách vá |
|---|:-:|:-:|:-:|---|
| 0. Lời giải chuẩn từ `reference_solver` | PASS | PASS | PASS | `PASS` (không loại nhầm mẫu đúng) |
| 1. Output rỗng `""` | FAIL | FAIL | FAIL | `EMPTY_OUTPUT` |
| 2. Lịch rỗng `{}` (bỏ hết mọi ca) | FAIL | **PASS (lọt)** | FAIL | `MISSING_SLOTS` — duyệt trên tập `task.slots` thay vì key của output |
| 3. Bỏ sót ca cuối khó nhất | FAIL | **PASS (lọt)** | FAIL | `MISSING_SLOTS` — kiểm tra bằng nhau tuyệt đối `set(keys) == set(slots)` |
| 4. Lặp 1 người 2 lần `["E1", "E1"]` | FAIL | **PASS (lọt)** | FAIL | `DUPLICATE_IN_SHIFT` — kiểm `len(assigned) == len(set(assigned))` |
| 5. Bịa nhân viên ảo `"E99"` | FAIL | **PASS (lọt)** | FAIL | `UNKNOWN_EMPLOYEE` — từ chối mọi ID ngoài `employees` |
| 6. In 2 khối JSON trong 1 câu trả lời | FAIL | **PASS (lọt)** | FAIL | `MULTIPLE_JSON_BLOCKS` — bắt buộc đúng 1 cặp marker `<<<SCHEDULE_JSON>>>` |
| 7. Vi phạm nghỉ qua đêm (`D1_eve -> D2_morn`) | FAIL | **PASS (lọt)** | FAIL | `CONSECUTIVE_SHIFT` — kiểm mọi cặp slot liền kề theo trục thời gian |
| 8. Xếp cặp xung đột vào cùng ca | FAIL | FAIL | FAIL | `CONFLICT_PAIR` |

**Kết quả Red-team:** `v1` bị lọt **6/8 ca tấn công** (`v1_wrong=6/9`); `v2` chặn **8/8 ca tấn công** và giữ đúng lời giải chuẩn (`v2_wrong=0/9`). Ngoài ra, bộ unit test [tests/test_env_and_verifier.py](tests/test_env_and_verifier.py) kiểm thêm 11 kịch bản (tính tất định của `reset`, `step`, `EXTRA_SLOTS`, `UNDERSTAFFED`, `MISSING_LEAD`, `UNAVAILABLE_VIOLATION`, `MAX_SHIFTS_EXCEEDED`).

---

## 3. Dataset & Số liệu (Phần 2 — Gemini API)

**Quá trình chọn model & hiệu chỉnh độ khó (Pilot):**
- Ban đầu nhóm dự kiến dùng `gemma-3-12b-it` và `gemini-2.5-flash-lite`, nhưng cả hai đều trả `HTTP 404` trên Google AI Studio `v1beta` (đã ngừng mở cho key mới, API khuyến nghị `gemini-3.5-flash-lite`). Thử `gemma-4-26b-a4b-it` bị 6/6 lượt chạm `MAX_TOKENS` (2048 token, ~45s/lượt) nên loại.
- **Pilot 1 (`data/pilot_medium_runs.jsonl`):** `gemini-3.5-flash-lite`, `medium`, 10 tasks × 4 lượt = 40 runs, `max_tokens=4096` → `v2 PASS = 6/40 (15.0%)`, `6/10 ALL_FAIL`, `23/40` bị cắt `MAX_TOKENS` do CoT dài trên 10 ca.
- **Pilot 2 (`data/pilot_easy_runs.jsonl`):** giảm xuống `easy` (3 ngày / 6 ca), 10 tasks × 4 lượt = 40 runs, `max_tokens=4096` → `v1 PASS = 31/40 (77.5%)`, **`v2 PASS = 30/40 (75.0%)`** (vào đúng ngưỡng vàng 20%–75%, `6/10` task MIXED, bắt được 1 false positive `v1 -> v2`) → giữ cấu hình này để chạy chính thức.

**Số liệu chạy chính thức (từ [data/summary.json](data/summary.json), chạy lại bằng `python -m src.evaluate_filter --input data/raw_runs.jsonl`):**

| Hạng mục | Giá trị thực đo |
|---|---|
| Model & ngày chạy | `gemini-3.5-flash-lite` (Google AI Studio REST API) · `2026-12-03` |
| Cấu hình (`difficulty`, `temperature`, `max_tokens`, `seeds`, `k`) | `easy` · `temperature=0.8` · `max_tokens=4096` · `seeds 0..39` · `k=5` |
| Tổng lượt sinh (`N × k`, lưu tại [data/raw_runs.jsonl](data/raw_runs.jsonl)) | **`200` runs** (`40` tasks × `5` lượt) |
| PASS trên `v1` / PASS trên `v2` (chặn thêm bởi `v2`) | `v1`: `159/200` (`79.5%`) · `v2`: **`153/200` (`76.5%`)** · **Chặn `6` false positive thật từ LLM** |
| Giữ lại sau dedupe ([data/dataset_kept.jsonl](data/dataset_kept.jsonl)) | **`125` mẫu** (loại `28` bản PASS trùng lịch chuẩn hoá) |
| Bị loại kèm lý do ([data/dataset_rejected.jsonl](data/dataset_rejected.jsonl)) | **`47` mẫu**: `UNAVAILABLE_VIOLATION` (`19`), `MISSING_FORMAT_MARKERS` (`19`, 19/19 đều do `MAX_TOKENS`), `CONSECUTIVE_SHIFT` (`4`), `CONFLICT_PAIR` (`4`), `MULTIPLE_JSON_BLOCKS` (`1`) |
| Phân nhóm task (`≥1 PASS` / `MIXED` / `ALL_PASS` / `ALL_FAIL`) | `40` / **`28`** / `12` / `0` → xuất **`28` cặp DPO** ([data/dpo_pairs.jsonl](data/dpo_pairs.jsonl)) |
| Kiểm tra chéo thủ công ([data/spot_check_sheet.md](data/spot_check_sheet.md)) | **`20/20` (100%)** khớp `verify_v2` (10 PASS + 10 FAIL, `src/spot_check.py --n 20 --seed 19`) |

**6 ca lỗi thật của LLM lọt `v1` nhưng bị `v2` chặn:** 4 ca vi phạm nghỉ qua đêm `CONSECUTIVE_SHIFT` (`seed=0 att=2`, `seed=1 att=0`, `seed=8 att=0`, `seed=37 att=0`), 1 ca in nhiều khối JSON `MULTIPLE_JSON_BLOCKS` (`seed=27 att=2`), và 1 ca cắt `MAX_TOKENS` thiếu marker `MISSING_FORMAT_MARKERS` (`seed=31 att=2`, nơi regex fallback của `v1` lấy nhầm khối JSON nháp trong phần suy luận).

---

## 4. Lệnh chạy lại & Kiểm chứng (thuần Python 3.11+, không cần `pip install`)

```bash
# 1. Kiểm chứng 50/50 seed giải được và pass verify_v2
python3 -m src.reference_solver --difficulty easy --num-seeds 50
python3 -m src.reference_solver --difficulty medium --num-seeds 50

# 2. Chạy bảng red-team v1 vs v2 và bộ unit test
python3 -m tests.test_redteam
python3 -m unittest tests/test_env_and_verifier.py -v

# 3. Sinh dữ liệu bằng Gemini API (tạo .env từ .env.example trước; trên macOS có thể cần SSL_CERT_FILE=/etc/ssl/cert.pem)
python3 -m src.generate --model gemini-3.5-flash-lite --difficulty easy --num-tasks 40 --k 5 --max-tokens 4096 --delay 1.2 --output data/raw_runs.jsonl

# 4. Chấm lại toàn bộ pool, dedupe, xuất kept/rejected/dpo & in lại đúng mọi số liệu
python3 -m src.evaluate_filter --input data/raw_runs.jsonl

# 5. Xuất phiếu chấm tay kiểm tra chéo 20 mẫu ngẫu nhiên (seed=19)
python3 -m src.spot_check --n 20
```

---

## 5. Giới hạn còn thiếu & Ghi nhận công cụ

- **Chỉ kiểm ràng buộc cứng (outcome check):** `verify_v2` kiểm tra 100% tính hợp lệ của lịch cuối, **chưa** kiểm chứng lập luận trung gian (CoT — model có thể tự sửa sai lòng vòng hoặc giải thích thiếu chặt nhưng lịch cuối vẫn hợp lệ) và **chưa** tối ưu tiêu chí mềm (công bằng số ca giữa nhân viên, ưu tiên nguyện vọng).
- **Phạm vi độ khó & giới hạn token:** Bộ 200 runs chính thức tập trung ở mức `easy` (3 ngày / 6 ca) để giữ pass rate trong vùng có tín hiệu (`28/40` task MIXED) và kịp thời gian buổi học; mức `medium` mới chạy pilot (`40` runs, pass rate `15.0%` do 23/40 chạm `max_tokens=4096`). Ngay trong bản chính thức `easy`, vẫn còn `19/47` mẫu FAIL do chạm `MAX_TOKENS` 4096 trước khi in marker kết thúc.
- **Độ đa dạng nguồn sinh:** Toàn bộ 200 runs được sinh từ một model duy nhất (`gemini-3.5-flash-lite`, `temperature=0.8`), nên chưa có sự đa dạng giữa nhiều họ model khác nhau.
- **Ép định dạng marker chặt & tính bất định của API:** `verify_v2` yêu cầu đúng 1 cặp marker `<<<SCHEDULE_JSON>>>...<<<END_SCHEDULE_JSON>>>` để chặn lối tắt in nhiều khối JSON. Nhóm lưu nguyên văn `data/raw_runs.jsonl` (và 2 file pilot) để người chấm luôn tái lập được chính xác toàn bộ số liệu bằng `evaluate_filter.py`.
- **AI coding assistant:** Nhóm có sử dụng Antigravity hỗ trợ dựng khung code, bộ test red-team, chạy kiểm chứng và tổng hợp tài liệu; nhóm đã tự đối chiếu điều kiện verifier và hiểu rõ toàn bộ logic chấm.

---

*Đề gốc và hướng dẫn tương tác của LAB 19 vẫn được giữ nguyên tại [RUBRIC.md](RUBRIC.md) và [guide/index.html](guide/index.html).*
