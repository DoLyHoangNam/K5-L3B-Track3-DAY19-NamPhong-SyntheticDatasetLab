# LAB 19 · ShiftGrid — Synthetic Dataset từ Environment Xếp Lịch Ca Làm Việc

- **Nhóm:** `NamPhong` · **Lớp:** `L3B` · **Thành viên:** Đỗ Lý Hoàng Nam (`2A202603777`), Hoàng Thế Phong (`2A202603832`) — chi tiết phân công tại [TEAM.md](TEAM.md).
- **Trạng thái hiện tại:** Phần 1 (Environment, Reference Solver, Verifier v1/v2, Red-team & Unit tests) đã hoàn tất và kiểm chứng; Phần 2 (sinh dataset bằng Gemini API và chấm lọc) đang chờ Phong hoàn tất chạy thật và cập nhật số liệu từ `data/summary.json`.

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

> **Tình trạng:** Chưa có file `data/raw_runs.jsonl` từ Gemini API (Phong — TV2 đang chạy sinh dữ liệu). Khi hoàn tất, chạy `python -m src.evaluate_filter --input data/raw_runs.jsonl` và điền đúng số liệu từ `data/summary.json` vào bảng dưới đây (không ước lượng hoặc bịa số).

| Hạng mục | Giá trị thực đo |
|---|---|
| Model & ngày chạy | `[chờ chạy Gemini API]` |
| Cấu hình (`difficulty`, `temperature`, `seeds`, `k`) | `[chờ chạy]` |
| Tổng lượt sinh (`N × k`) | `[chờ chạy]` |
| PASS trên `v1` / PASS trên `v2` (chặn thêm bởi `v2`) | `[chờ chạy]` |
| Giữ lại sau dedupe (`data/dataset_kept.jsonl`) | `[chờ chạy]` |
| Bị loại kèm lý do (`data/dataset_rejected.jsonl`) | `[chờ chạy]` |
| Phân nhóm task (`≥1 PASS` / `MIXED` / `ALL_PASS` / `ALL_FAIL`) | `[chờ chạy]` |
| Kiểm tra chéo thủ công (`src/spot_check.py`) | `[chờ chạy]` |

---

## 4. Lệnh chạy lại & Kiểm chứng (thuần Python 3.11+, không cần `pip install`)

```powershell
# 1. Kiểm chứng 50/50 seed giải được và pass verify_v2
python -m src.reference_solver --difficulty medium --num-seeds 50

# 2. Chạy bảng red-team v1 vs v2 và bộ unit test
python -m tests.test_redteam
python -m unittest tests/test_env_and_verifier.py -v

# 3. Sinh dữ liệu bằng Gemini API (tạo .env từ .env.example trước)
python -m src.generate --model gemma-3-12b-it --difficulty medium --num-tasks 40 --k 5 --output data/raw_runs.jsonl

# 4. Chấm lại toàn bộ pool, dedupe, xuất kept/rejected/dpo & in lại đúng mọi số liệu
python -m src.evaluate_filter --input data/raw_runs.jsonl

# 5. Xuất phiếu chấm tay kiểm tra chéo 20 mẫu ngẫu nhiên
python -m src.spot_check --n 20
```

---

## 5. Giới hạn còn thiếu & Ghi nhận công cụ

- **Chỉ kiểm ràng buộc cứng (outcome check):** `verify_v2` kiểm tra 100% tính hợp lệ của lịch cuối, **chưa** kiểm chứng lập luận trung gian (CoT — model có thể đoán trúng hoặc lý giải sai nhưng lịch vẫn hợp lệ) và **chưa** tối ưu tiêu chí mềm (công bằng số ca giữa nhân viên, ưu tiên nguyện vọng).
- **Ép định dạng marker chặt:** `verify_v2` loại các mẫu không dùng đúng `<<<SCHEDULE_JSON>>>...<<<END_SCHEDULE_JSON>>>` (đánh đổi một số mẫu giải đúng nhưng viết tự do để chặn hoàn toàn lối tắt in nhiều khối JSON).
- **Tính bất định khi gọi API:** Model API có thể đổi hành vi theo thời gian; nhóm lưu nguyên văn `raw_runs.jsonl` để người chấm luôn chạy lại `evaluate_filter.py` ra đúng cùng một bộ số liệu.
- **AI coding assistant:** Nhóm có sử dụng Antigravity hỗ trợ dựng khung code, bộ test red-team và rà soát tài liệu; nhóm đã tự chạy kiểm chứng từng điều kiện verifier và hiểu rõ toàn bộ logic chấm.

---

*Đề gốc và hướng dẫn tương tác của LAB 19 vẫn được giữ nguyên tại [RUBRIC.md](RUBRIC.md) và [guide/index.html](guide/index.html).*
