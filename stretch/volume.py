import math
import statistics
from datetime import datetime
from fractions import Fraction

_DIRECTIONS = {"drop", "spike", "both"}


def _number(value, name: str) -> float:
    """Chấp nhận int/float hữu hạn (loại bool); NaN và vô cực làm mọi phép so sai nên phải chặn."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} phải là số hữu hạn")
    return value


def _count(value, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} phải là số nguyên không âm")
    return value


def _aware(value: str, name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{name} phải là chuỗi ISO-8601")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{name} thiếu múi giờ")
    return parsed


def volume_check(baseline: int, observed: int, minimum: float = 0.75) -> dict:
    """Nhận số hàng nền, số quan sát cùng cửa sổ và ngưỡng tối thiểu.
    Trả {"volume_ratio": float hoặc None, "action": "WARN" hoặc "PASS"}.
    Mẫu số 0 cho tỷ lệ None. Báo lỗi với số hàng âm hoặc ngưỡng ngoài đoạn từ 0 đến 1.
    260/1.000 = 0,26, thấp hơn 0,75 nên WARN.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    _count(baseline, "baseline")
    _count(observed, "observed")
    _number(minimum, "minimum")
    if not 0 <= minimum <= 1:
        raise ValueError("minimum phải nằm trong [0, 1]")
    if baseline == 0:
        return {"volume_ratio": None, "action": "PASS"}
    ratio = observed / baseline
    return {"volume_ratio": ratio, "action": "WARN" if ratio < minimum else "PASS"}


def freshness_check(checked_at: str, latest_published_at: str, max_minutes: float = 15) -> dict:
    """Nhận thời điểm kiểm và mốc công bố mới nhất dạng ISO-8601 có múi giờ (chấp nhận hậu tố Z).
    Trả {"age_minutes": float, "action": "WARN" hoặc "PASS"}.
    WARN khi tuổi dữ liệu lớn hơn ngưỡng; đúng bằng ngưỡng vẫn PASS.
    Báo lỗi khi thiếu múi giờ, khi mốc công bố nằm sau thời điểm kiểm, hoặc ngưỡng không dương hay không hữu hạn.
    Kiểm 08:20, mốc mới nhất 08:01 cho 19 phút, lớn hơn 15 nên WARN.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    _number(max_minutes, "max_minutes")
    if max_minutes <= 0:
        raise ValueError("max_minutes phải dương")
    checked, latest = _aware(checked_at, "checked_at"), _aware(latest_published_at, "latest_published_at")
    age = (checked - latest).total_seconds() / 60
    if age < 0:
        raise ValueError("Mốc công bố nằm sau thời điểm kiểm")
    return {"age_minutes": round(age, 2), "action": "WARN" if age > max_minutes else "PASS"}


def baseline_band(history: list, observed, sensitivity: float = 3, direction: str = "drop") -> dict:
    """Nhận lịch sử cùng khung giờ, giá trị quan sát, hệ số nhạy và hướng theo dõi.
    Kỳ vọng là trung bình lịch sử, độ lệch chuẩn mẫu (n−1), dải là kỳ vọng ± sensitivity·std.
    Trả {"expected", "lower", "upper", "z_score", "action"} với các số làm tròn 2 chữ số.
    direction nhận "drop", "spike" hoặc "both"; WARN khi quan sát ra ngoài dải về phía theo dõi.
    Độ lệch chuẩn 0 cho z_score None và vẫn WARN nếu quan sát khác kỳ vọng theo hướng theo dõi.
    Báo lỗi khi lịch sử dưới 2 điểm, có giá trị âm, không phải số hoặc không hữu hạn (NaN, vô cực),
    sensitivity ≤ 0 hoặc không hữu hạn, direction lạ.
    Lịch sử 940, 984, 1.020 cho dải 861,13–1.101,53; hôm nay 260 nên z ≈ −18,0 và WARN.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    if direction not in _DIRECTIONS:
        raise ValueError(f"direction phải thuộc {sorted(_DIRECTIONS)}")
    _number(sensitivity, "sensitivity")
    if sensitivity <= 0:
        raise ValueError("sensitivity phải dương")
    if not isinstance(history, (list, tuple)) or len(history) < 2:
        raise ValueError("Cần ít nhất 2 điểm lịch sử")
    for value in history:
        if _number(value, "history") < 0:
            raise ValueError("Lịch sử không được âm")
    _number(observed, "observed")
    expected = statistics.mean(history)
    std = statistics.stdev(history)  # độ lệch chuẩn mẫu (n - 1)
    lower, upper = expected - sensitivity * std, expected + sensitivity * std
    if std == 0:
        z_score = None
        low_hit, high_hit = observed < expected, observed > expected
    else:
        z_score = round((observed - expected) / std, 2)
        low_hit, high_hit = observed < lower, observed > upper
    warn = {"drop": low_hit, "spike": high_hit, "both": low_hit or high_hit}[direction]
    return {"expected": round(expected, 2), "lower": round(lower, 2), "upper": round(upper, 2),
            "z_score": z_score, "action": "WARN" if warn else "PASS"}


def distribution_check(history: list, observed: dict, value: str = "paid", sensitivity: float = 3) -> dict:
    """Nhận lịch sử số hàng theo trạng thái của từng lô (kết quả GROUP BY status) và lô quan sát.
    Tính tỷ trọng của trạng thái value trong mỗi lô rồi so bằng baseline_band(direction="both").
    Trả {"share", "expected", "lower", "upper", "z_score", "action"}.
    Báo lỗi khi một lô có tổng 0, khi số hàng âm hoặc không phải số.
    Ba lô trước có paid 22 %, 23 %, 21 %; lô thứ tư còn 4 % nên WARN.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    def share(batch: dict) -> float:
        if not isinstance(batch, dict):
            raise ValueError("Mỗi lô là dict {trạng thái: số hàng}")
        counts = {key: _number(count, "count") for key, count in batch.items()}
        if any(count < 0 for count in counts.values()):
            raise ValueError("Số hàng không được âm")
        total = sum(counts.values())
        if total == 0:
            raise ValueError("Lô có tổng 0 không tính được tỷ trọng")
        return counts.get(value, 0) / total

    current = share(observed)
    band = baseline_band([share(batch) for batch in history], current, sensitivity, direction="both")
    return {"share": round(current, 2), **band}


def slo_check(good: int, total: int, target: float = 0.99) -> dict:
    """Nhận số lượt tốt, tổng số lượt và mục tiêu SLO trong khoảng (0, 1).
    Trả {"sli": float hoặc None, "budget_remaining": float hoặc None, "action": "PASS" hoặc "WARN"}.
    budget_remaining = 1 − bad/((1 − target)·total), có thể âm. Tổng 0 cho None và PASS.
    So tại đúng biên bằng Fraction. Báo lỗi khi good > total, khi số âm, khi target ngoài (0, 1).
    199/200 = 0,995 ≥ 0,99 nên PASS với budget_remaining 0,5.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    _count(good, "good")
    _count(total, "total")
    if good > total:
        raise ValueError("good không được lớn hơn total")
    _number(target, "target")
    if not 0 < target < 1:
        raise ValueError("target phải nằm trong (0, 1)")
    if total == 0:
        return {"sli": None, "budget_remaining": None, "action": "PASS"}
    goal = Fraction(str(target))  # 0.99 -> 99/100 chính xác, tránh sai số nhị phân tại biên
    sli = Fraction(good, total)
    budget = 1 - Fraction(total - good) / ((1 - goal) * total)
    return {"sli": float(sli), "budget_remaining": float(budget),
            "action": "PASS" if sli >= goal else "WARN"}
