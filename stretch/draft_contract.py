import argparse
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.contracts import load_contract
from lib.io import canonical, read_jsonl, write_json, write_text
from lib.llm import draft
from lib.paths import CONTRACTS, DATA, RESULTS
from stretch.draft_review import review

import re

# Chỉ gửi trường nghiệp vụ có cấu trúc; bỏ delivery_note (văn bản tự do có thể chứa PII).
FIELDS = ("order_id", "customer_id", "status", "amount_vnd", "currency", "event_at")
MAX_SAMPLES = 50
FENCE = re.compile(r"```(?:ya?ml)?[ \t]*\n(.*?)```", re.DOTALL | re.IGNORECASE)
PROMPT = (
    "Bạn soạn bản nháp hợp đồng dữ liệu Open Data Contract Standard (ODCS) 3.2.0 cho bảng orders. "
    "Chỉ trả về YAML, không giải thích. Cấu trúc: apiVersion: v3.2.0, kind: DataContract, id, version, "
    "schema: [{name: orders, properties: [{name, logicalType, required, primaryKey, enum: [{value}], "
    "classification}]}]. Suy ra kiểu, cột bắt buộc, miền giá trị và khóa chính từ các mẫu sau:\n"
)


def _samples():
    rows = []
    for raw in read_jsonl(DATA / "integration/order_events.jsonl"):
        after = raw.get("after") if isinstance(raw, dict) else None
        if isinstance(after, dict):
            rows.append({key: after.get(key) for key in FIELDS})
        if len(rows) == MAX_SAMPLES:
            break
    return rows


def _parse(reply: str):
    match = FENCE.search(reply)
    text = match.group(1) if match else reply
    document = yaml.safe_load(text)
    if not isinstance(document, dict):
        raise ValueError("Bản nháp không phải object YAML")
    return document


def run(out):
    """Nhận thư mục results cần ghi bản nháp, đối chiếu và usage.
    Trả danh sách vấn đề từ bản nháp so với hợp đồng chuẩn.
    Xử lý YAML sai hoặc YAML bọc trong code fence. Mặc định mock.
    Mẫu tối đa 50 lần nhận cho bản nháp mock có 4 sai lệch.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và B-M1 s97.
    """
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    samples = _samples()
    messages = [{"role": "user", "content": PROMPT + canonical(samples)}]
    reply = draft(messages, out)
    write_text(out / "stretch/draft.odcs.yaml", reply if reply.endswith("\n") else reply + "\n")
    try:
        document = _parse(reply)
        issues = review(document, load_contract(CONTRACTS / "orders.odcs.yaml"),
                        load_contract(CONTRACTS / "customers.odcs.yaml"))
    except (yaml.YAMLError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        # Mô hình thật có thể trả YAML hỏng hoặc sai cấu trúc: ghi nhận, không dừng chương trình.
        issues = ["INVALID_DRAFT"]
    write_json(out / "stretch/draft_review.json", {"samples": len(samples), "fields": list(FIELDS),
                                                   "issues": issues})
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="So bản nháp ODCS với hợp đồng chuẩn")
    parser.add_argument("--out", type=Path, default=RESULTS)
    print("\n".join(run(parser.parse_args().out)))
