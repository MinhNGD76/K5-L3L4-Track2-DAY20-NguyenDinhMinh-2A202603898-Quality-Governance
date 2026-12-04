"""S13: xuất kết quả chất lượng thành metric Prometheus (Track 5 / Module 6: Prometheus + Grafana).

Job batch không sống đủ lâu để Prometheus scrape, nên mẫu chuẩn là đẩy lên Pushgateway
rồi Prometheus scrape Pushgateway với honor_labels: true. Bài này viết định dạng text exposition
bằng tay để hiểu nó; khi làm thật có thể dùng prometheus-client (CollectorRegistry + push_to_gateway).
"""

import math
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from lib.clock import parse_utc

ACTION_LEVEL = {"PASS": 0, "WARN": 1, "QUARANTINE": 2, "HOLD": 3}


def _escape(value) -> str:
    # Thứ tự quan trọng: thoát \ trước để không nhân đôi dấu \ vừa thêm cho " và \n.
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _labels(rule: dict) -> str:
    pairs = sorted({"dimension": rule["dimension"], "rule_id": rule["rule_id"]}.items())
    return "{" + ",".join(f'{name}="{_escape(value)}"' for name, value in pairs) + "}"


def _family(lines: list, name: str, help_text: str, samples: list) -> None:
    lines += [f"# HELP {name} {help_text}", f"# TYPE {name} gauge"]
    lines += [f"{name}{labels} {value}" for labels, value in samples]


def render_metrics(rules: list, batch_action: str, finished_at: str) -> str:
    """Nhận kết quả luật [{"rule_id", "dimension", "pass_rate" (0–100 hoặc None), "eligible_count"}],
    hành động của batch (PASS/WARN/QUARANTINE/HOLD) và mốc kết thúc UTC "...Z".
    Trả văn bản text exposition 0.0.4, mỗi họ metric có dòng # HELP và # TYPE gauge:
    - n20_quality_rule_pass_ratio{dimension,rule_id}: pass_rate / 100, làm tròn 4 chữ số.
      Luật có pass_rate None (không có hàng đủ điều kiện) thì bỏ qua, không phát NaN.
    - n20_quality_rule_eligible_rows{dimension,rule_id}: eligible_count (mọi luật).
    - n20_quality_batch_action_level: theo ACTION_LEVEL.
    - n20_quality_last_success_timestamp_seconds: epoch giây của finished_at, chỉ khi batch PASS hoặc WARN.
    Nhãn sắp theo tên; giá trị nhãn thoát \\ thành \\\\, " thành \\" và xuống dòng thành \\n.
    Mẫu trong cùng họ sắp theo rule_id. Văn bản kết thúc bằng một ký tự xuống dòng.
    """
    if batch_action not in ACTION_LEVEL:
        raise ValueError(f"batch_action phải thuộc {sorted(ACTION_LEVEL)}")
    ordered = sorted(rules, key=lambda rule: str(rule["rule_id"]))
    ratios = []
    for rule in ordered:
        rate = rule.get("pass_rate")
        if rate is None or isinstance(rate, bool) or not math.isfinite(rate):
            continue  # không có hàng đủ điều kiện: bỏ mẫu thay vì phát NaN
        ratios.append((_labels(rule), repr(round(rate / 100, 4))))
    lines: list = []
    _family(lines, "n20_quality_rule_pass_ratio", "Ty le dat cua luat chat luong (0-1).", ratios)
    _family(lines, "n20_quality_rule_eligible_rows", "So don vi du dieu kien cua luat.",
            [(_labels(rule), str(int(rule["eligible_count"]))) for rule in ordered])
    _family(lines, "n20_quality_batch_action_level",
            "Muc hanh dong cua batch: 0 PASS, 1 WARN, 2 QUARANTINE, 3 HOLD.",
            [("", str(ACTION_LEVEL[batch_action]))])
    if batch_action in ("PASS", "WARN"):
        _family(lines, "n20_quality_last_success_timestamp_seconds",
                "Epoch giay cua lan batch PASS hoac WARN gan nhat.",
                [("", repr(parse_utc(finished_at).timestamp()))])
    return "\n".join(lines) + "\n"


def push_metrics(text: str, gateway_url: str, job: str = "n20_quality") -> int:
    """Tùy chọn, cần Pushgateway (compose profile obs). Gửi PUT {gateway_url}/metrics/job/{job}
    với Content-Type "text/plain; version=0.0.4". Trả mã HTTP. Chỉ chạy với địa chỉ 127.0.0.1.
    """
    url = urlparse(gateway_url)
    if url.scheme != "http" or url.hostname != "127.0.0.1":
        raise ValueError("Chỉ đẩy metric tới Pushgateway cục bộ http://127.0.0.1")
    request = Request(f"{gateway_url.rstrip('/')}/metrics/job/{quote(job, safe='')}",
                      data=text.encode("utf-8"), method="PUT",
                      headers={"Content-Type": "text/plain; version=0.0.4"})
    with urlopen(request, timeout=10) as response:
        return response.status
