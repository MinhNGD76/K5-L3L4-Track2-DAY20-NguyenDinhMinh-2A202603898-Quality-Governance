# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trên 4.262 envelope tích hợp, `results/quality.json` ghi Q01 lỗi 32/4.054 khóa `order_id/source_seq` (HOLD), Q02 lỗi 8/2.000 đơn tại cutoff (HOLD), Q03 lỗi 9/4.252 lần nhận (QUARANTINE), Q04 lỗi 27/4.252 (QUARANTINE), Q05 lỗi 162/4.090 khóa (WARN), còn Q06 có 60/4.252 lần nhận trễ, tỷ lệ đạt 98,6 % ≥ 95 % nên outcome là PASS và chỉ phát `late_receipt_notice = WARN`. Vì Q01 và Q02 cho HOLD nên lần công bố đầu bị giữ (`naive_decision = HOLD`). Lần phục hồi loại 107 lần nhận vào `results/quarantine.jsonl` (10 BRONZE_ENVELOPE, 24 SILVER_CONFLICT, 20 Q01, 17 Q02, 9 Q03, 27 Q04), rồi công bố 1.630 hàng, 42 nhóm, 358.429.000 VND (`silver_decision = PUBLISH`). Q05 và Q06 dùng WARN vì khóa trùng phần lớn là replay at-least-once (150 replay) đã được `deduplicate` khử, còn nhận trễ không làm sai giá trị. Nếu nâng Q05 lên HOLD thì lô nào có replay cũng bị chặn, Gold đứng yên dù dữ liệu đúng. Gold so theo nhóm `(cutoff_utc, order_date_utc, region, currency)` vì tổng lô che được lỗi bù trừ giữa các nhóm. Ở ca hold, nhóm NORTH 2026-12-03 có Silver 2 hàng / 460.000 VND nhưng ứng viên có 3 hàng / 700.000 VND, và `order_diffs` chỉ ra O-1042 có 240.000 ở Silver nhưng 480.000 ở ứng viên. Do đó kết quả là `GROUP_MISMATCH` và con trỏ giữ `gold-prev`.

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Dòng Q01 đầu tiên trong `results/quarantine.jsonl` là `ingest_id = orders:2:369`, `code = ACCURACY_MISMATCH`, `raw_ref = order_events.jsonl#L370`. Dòng L370 là đơn O-01136, `source_seq = 2`, `status = paid`, `amount_vnd = 256500`, kiểu số nguyên không âm, trạng thái thuộc miền hợp lệ, nên qua Q04. Ledger thanh toán lại ghi `O-01136,2,256000`, lệch 500 VND, nên Q01 bắt được. Validity chỉ kiểm hình dạng và miền giá trị của chính bản ghi, không biết con số đó có khớp sự thật nghiệp vụ hay không. Hệ thật cần một nguồn đối chứng độc lập với producer, nối đúng khóa `(order_id, source_seq)`. Ví dụ là sổ cái cổng thanh toán hoặc file đối soát ngân hàng cho số tiền, và snapshot trạng thái của hệ OMS tại cùng cutoff cho Q02.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

Cả ba ca trong `results/ci/summary.json` đều phát hiện hai thay đổi BREAKING là `status REMOVE` và `order_status ADD`, nên mức bump tối thiểu là major. Ca `minor_rename` (1.4.0 → 1.5.0) bị JUnit ghi `failure message="BREAKING_REQUIRES_MAJOR"` vì không tăng major, nên fixture `SKIPPED`. Ca `major_unapproved` (2.0.0) đã tăng major nhưng registry phê duyệt lấy từ base rỗng, nên bị `MISSING_CONSUMER_APPROVAL`, fixture cũng `SKIPPED`. Ca `major_approved` có đủ ba phê duyệt khớp `to_version = 2.0.0` và SHA-256 của chính tệp candidate, migration khớp alias `status → order_status`, fixture đạt, nên kết quả là `PASS / MIGRATION_VERIFIED`. Đề xuất phát hành 2.0.0 và giữ song song cả `status` lẫn `order_status` qua bản 1.5.0 (thêm cột optional, thay đổi minor) trong ít nhất 30 ngày, đủ một chu kỳ huấn luyện của `cancel_training_set`, rồi mới xóa `status` ở 2.0.0. Người duyệt bắt buộc là ba consumer `revenue_dashboard`, `cancel_training_set`, `orders_agent`. Dòng RACI: *Đổi status → order_status: A = orders_owner; R = orders_steward, platform_custodian; C = privacy_officer, revenue_dashboard, cancel_training_set, orders_agent*.

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Trong `results/lineage/deck/events.jsonl`, `normalize_orders` có runId `7924f02e-8cad-5692-bb04-7b3993fccb16`. Input `bronze.order_events` của run này mang facet version `delta:14` lấy từ manifest Day 19. Đường cột là `source.orders/status → bronze.order_events/after.status → silver.orders/status → serving.orders_agent/order_status`. Ca deck chỉ quan sát 2/3 cạnh kỳ vọng (Bronze → Silver và Silver → view), vì không có run `ingest_orders`. Vì vậy `impact.json` ghi `serving.orders_agent/order_status` là `POSSIBLE_IMPACT` khi đi từ `source.orders/status`, nhưng là `CONFIRMED_IMPACT` khi đi từ Bronze. Nói cách khác, ta biết chắc view phụ thuộc Bronze, còn đoạn nguồn → Bronze chỉ là kỳ vọng chưa có bằng chứng. Để xác nhận cần cặp sự kiện `START` rồi `COMPLETE` của job `ingest_orders` (runId `9b7f7fdf-d7fc-4ad5-8d52-652cb5c1ad15` trong ca full), có facet `columnLineage` `source.orders.status → bronze.order_events.after.status`. Khi có cặp đó, `results/lineage/full/impact.json` đạt 3/3 và mọi tác động thành `CONFIRMED_IMPACT`.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

`req-01` (agent_north, NORTH) được `ALLOW / ALLOW_REGION`, chạy đúng 1 truy vấn có tham số vùng và trả 1 hàng O-1042 với `masked_email = n***@orders.invalid`, ghi chú `Gọi [PHONE] trước khi giao.`. `req-03` cũng của agent_north nhưng xin vùng SOUTH, bị `DENY / REGION_DENIED` với `sql_calls = 0`, `row_count = 0`. Tổng cộng có 2 allow và 6 deny. Trên 120 câu công khai, `results/pii.json` cho precision = recall = 1,0, `errors = []`. Tuy vậy, khi thử thêm, detector bỏ sót số viết có hai dấu cách liền (`0912  345 678`) và CCCD có gạch nối (`031-000-000-000`). Nhãn `restricted` trong `customers.odcs.yaml` cùng projection cố định của view vẫn bảo vệ được trong trường hợp này: `full_name`, `phone`, `national_id` không bao giờ vào view dù detector không nhận ra, nên rủi ro chỉ còn ở văn bản tự do `delivery_note`. Theo Luật 91/2025/QH15 Điều 2 khoản 1 và Nghị định 356/2025/NĐ-CP Điều 3 khoản 1, 7, 11, các trường họ tên, điện thoại, số định danh và email cần bảo vệ, cả `customer_id` vì liên kết được với người cụ thể. View đáp ứng nguyên tắc đúng mục đích và phạm vi (Luật 91 Điều 3 khoản 2–4) qua lọc vùng, che email và thay span, nhưng email đã che cùng mã đơn vẫn có thể hỗ trợ liên kết. Em đề xuất giữ quarantine 30 ngày cho đối soát và phát lại, xóa sớm khi xong mục đích (Luật 91 Điều 14 khoản 1, 3). Ngoại lệ legal hold phải ghi lý do và người duyệt. Thời hạn chính thức cần Pháp chế xác nhận.
