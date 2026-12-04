import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import duckdb
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.harness import ci_matrix
from lib.io import read_jsonl, read_yaml, write_json
from lib.paths import CONTRACTS, FIXTURES, RESULTS, ROOT, SCHEMAS


DCC_VERSION = "1.2.12"
CASES = {  # cùng ba ca với ci_matrix của CP3
    "minor_rename": "minor_rename",
    "major_unapproved": "major",
    "major_approved": "major",
}
EXPLANATION = (
    "datacontract-cli chỉ thấy hai tệp hợp đồng và dữ liệu: breaking so cấu trúc base với candidate, "
    "ci kiểm schema và chất lượng của dữ liệu fixture trên server lab. Nó không biết registry phê duyệt "
    "của consumer, không kiểm SHA-256 của candidate và không kiểm migration alias, nên major_unapproved "
    "và major_approved cho cùng kết quả DCC vì dùng chung tệp major.odcs.yaml. Cổng core thêm các điều kiện "
    "quản trị đó, nên cùng tệp có thể BLOCK (thiếu phê duyệt) hoặc PASS (đủ phê duyệt khớp digest). "
    "Với minor_rename, ci của DCC vẫn có thể đạt vì dữ liệu khớp schema mới; còn cổng core chặn vì đổi tên "
    "cột là breaking mà version chỉ tăng minor."
)


def _cli():
    explicit = os.environ.get("LAB_DCC_BIN")
    if explicit:
        if not Path(explicit).is_file():
            raise RuntimeError(f"LAB_DCC_BIN={explicit} không tồn tại")
        return [explicit]
    if shutil.which("datacontract"):
        return [shutil.which("datacontract")]
    if shutil.which("uv"):
        return [shutil.which("uv"), "tool", "run", "--python", "3.12",
                "--from", f"datacontract-cli[duckdb]=={DCC_VERSION}", "datacontract"]
    raise RuntimeError("Thiếu datacontract-cli: cài uv hoặc đặt LAB_DCC_BIN trỏ tới lệnh datacontract "
                       f"(xem docs/STRETCH.md mục S2, bản {DCC_VERSION})")


def _fixture_db(path, rows_path):
    # DCC đóng gói DuckDB riêng; ghi file theo định dạng lưu trữ v1.4.0 để bản đó mở được.
    con = duckdb.connect(str(path), config={"storage_compatibility_version": "v1.4.0"})
    try:
        con.execute(
            "CREATE OR REPLACE TABLE orders AS SELECT * FROM read_json(?, format='newline_delimited', "
            "columns={'order_id': 'VARCHAR', 'customer_id': 'VARCHAR', 'order_status': 'VARCHAR', "
            "'amount_vnd': 'BIGINT', 'currency': 'VARCHAR'})", [str(rows_path)])
        return con.execute("SELECT count(*) FROM orders").fetchone()[0]
    finally:
        con.close()


def _junit_counts(path):
    from xml.etree import ElementTree
    if not path.is_file():
        return None
    root = ElementTree.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    return {key: sum(int(s.get(key, 0)) for s in suites) for key in ("tests", "failures", "errors", "skipped")}


def run(out):
    """Nhận thư mục đích cho JUnit và JSON parity.
    Trả danh sách kết quả DCC và core theo ca, đồng thời ghi out/dcc_parity.json dạng
    {"cases": [{"case", "core", "breaking_exit", "ci_exit", ...}], "explanation": "..."}.
    Báo lỗi rõ nếu thiếu CLI. Ghi kết quả CLI kể cả khi phát hiện breaking.
    Ghi 3 ca đối chiếu cho 1 minor và 2 major.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s38–s44.
    """
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    cli = _cli()
    base = CONTRACTS / "orders.odcs.yaml"
    rows = FIXTURES / "cp3/orders_v2.jsonl"
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        core = ci_matrix(tmp / "core")
        row_count = _fixture_db(tmp / "orders.duckdb", rows)
        cases = []
        for case, candidate in CASES.items():
            source = FIXTURES / "cp3" / f"{candidate}.odcs.yaml"
            document = read_yaml(source)
            # Trỏ server lab vào file DuckDB fixture; bản gốc dùng :memory: nên không có bảng để kiểm.
            document["servers"] = [{"server": "lab", "type": "duckdb",
                                    "database": str(tmp / "orders.duckdb"), "schema": "main"}]
            patched = tmp / f"{case}.odcs.yaml"
            patched.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8")
            breaking = subprocess.run([*cli, "breaking", str(base), str(source)],
                                      capture_output=True, text=True, cwd=ROOT)
            junit = out / f"dcc_{case}.xml"
            ci = subprocess.run([*cli, "ci", "--server", "lab", "--json-schema", str(SCHEMAS / "odcs-3.2.0.json"),
                                 "--output-format", "junit", "--output", str(junit), str(patched)],
                                capture_output=True, text=True, cwd=ROOT)
            if not junit.is_file() and ci.returncode not in (0, 1):
                raise RuntimeError(f"datacontract ci lỗi thực thi ở ca {case}: {ci.stderr.strip()[-500:]}")
            result = core[case]
            cases.append({"case": case, "candidate": source.relative_to(ROOT).as_posix(),
                          "core": result.decision, "core_reason": result.reason,
                          "breaking_exit": breaking.returncode, "ci_exit": ci.returncode,
                          "junit": junit.relative_to(out).as_posix() if junit.is_file() else None,
                          "ci_checks": _junit_counts(junit)})
    write_json(out / "dcc_parity.json", {"dcc_version": DCC_VERSION, "fixture_rows": row_count,
                                         "cases": cases, "explanation": EXPLANATION})
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chạy so chéo datacontract-cli")
    parser.add_argument("--out", type=Path, default=RESULTS / "stretch")
    run(parser.parse_args().out)
