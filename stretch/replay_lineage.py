import argparse
import os
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.io import canonical, read_jsonl, write_json
from lib.paths import RESULTS
from lib.runevent import NAMESPACE, validate


def replay(events, url, out):
    """Nhận đường dẫn JSONL, địa chỉ API và tệp JSON kết quả.
    Trả danh sách mã HTTP đã nhận (theo thứ tự event) và ghi kèm danh sách job vào tệp out.
    Xác thực schema mỗi event trước khi gửi. Phân biệt lỗi HTTP với mã 200 hoặc 201.
    Ca full gửi 8 event. Run A nhận 8 mã HTTP 201.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s75–s82.
    """
    from urllib.error import HTTPError, URLError

    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(f"URL Marquez không hợp lệ: {url}")
    events = read_jsonl(events)
    for event in events:  # xác thực toàn bộ trước, không gửi nửa chừng
        validate(event)
    codes = []
    for index, event in enumerate(events, 1):
        request = Request(url, data=canonical(event).encode("utf-8"), method="POST",
                          headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=30) as response:
                code = response.status
        except HTTPError as error:
            raise RuntimeError(f"Marquez trả HTTP {error.code} cho event {index}") from error
        except URLError as error:
            raise RuntimeError(f"Không kết nối được Marquez tại {url}: {error.reason}") from error
        if code not in (200, 201):
            raise RuntimeError(f"Mã HTTP không mong đợi {code} cho event {index}")
        codes.append(code)
    sent = {}
    for event in events:
        sent.setdefault(event["job"]["name"], set()).add(event["run"]["runId"])
    base = f"{parts.scheme}://{parts.netloc}"
    jobs_url = f"{base}/api/v1/namespaces/{quote(NAMESPACE, safe='')}/jobs"
    try:
        with urlopen(jobs_url, timeout=30) as response:
            listed = json.loads(response.read().decode("utf-8")).get("jobs", [])
        jobs = [{"name": job.get("name"), "latest_run_id": (job.get("latestRun") or {}).get("id"),
                 "matches_events": (job.get("latestRun") or {}).get("id") in sent.get(job.get("name"), set())}
                for job in sorted(listed, key=lambda item: item.get("name") or "")]
        jobs_error = None
    except (HTTPError, URLError, ValueError) as error:
        jobs, jobs_error = [], str(error)
    write_json(out, {"url": url, "events": len(events), "codes": codes,
                     "sent_runs": {job: sorted(ids) for job, ids in sorted(sent.items())},
                     "jobs": jobs, "jobs_error": jobs_error})
    return codes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Phát lại RunEvent vào Marquez")
    parser.add_argument("--events", type=Path, default=RESULTS / "lineage/full/events.jsonl")
    port = int(os.environ.get("LAB_PORT_BASE", 29200)) + 1
    parser.add_argument("--url", default=f"http://127.0.0.1:{port}/api/v1/lineage")
    parser.add_argument("--out", type=Path, default=RESULTS / "stretch/marquez_jobs.json")
    args = parser.parse_args()
    replay(args.events, args.url, args.out)
