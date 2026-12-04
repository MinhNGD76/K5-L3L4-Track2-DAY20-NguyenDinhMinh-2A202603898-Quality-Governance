import logging
from uuid import uuid4

from lib.db import STATUSES

_BLANK = r"^\s*$"  # Q03: NULL đã kiểm riêng; regex bắt chuỗi chỉ gồm khoảng trắng (cả tab, xuống dòng).


def _frame(rows):
    import pandas as pd

    frame = pd.DataFrame(list(rows))
    for column in ("order_id", "source_seq", "customer_id", "status", "amount_vnd"):
        if column not in frame:
            frame[column] = None
    amounts = frame["amount_vnd"].astype(object)
    # Q04 xét kiểu gốc: số nguyên thật (không phải bool, float hay chuỗi số).
    frame["amount_is_integer"] = [type(v) is int and -(2**63) <= v < 2**63 for v in amounts]
    frame["amount_number"] = [float(v) if type(v) is int else None for v in amounts]
    frame["customer_id"] = frame["customer_id"].astype(object)
    return frame


def check(rows):
    """Nhận các hàng mẫu trong phạm vi Q03–Q05.
    Trả success boolean của GX Checkpoint.
    Xét cả số tiền sai kiểu và khóa ghép.
    Hai hàng trùng một khóa tạo 1 nhóm lỗi.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch3 s20–s31.
    """
    import great_expectations as gx
    import great_expectations.expectations as gxe

    logging.getLogger("great_expectations").setLevel(logging.ERROR)
    frame = _frame(rows)
    context = gx.get_context(mode="ephemeral")
    try:  # tắt thanh tiến trình để log CI gọn
        from great_expectations.data_context.types.base import ProgressBarsConfig
        context.variables.progress_bars = ProgressBarsConfig(globally=False)
    except (ImportError, AttributeError):
        pass
    name = f"s1_{uuid4().hex[:8]}"
    batch = (context.data_sources.add_pandas(name)
             .add_dataframe_asset("scope")
             .add_batch_definition_whole_dataframe("all_rows"))
    suite = context.suites.add(gx.ExpectationSuite(name=f"{name}_q03_q05"))
    for expectation in (
        # Q03 completeness
        gxe.ExpectColumnValuesToNotBeNull(column="customer_id"),
        gxe.ExpectColumnValuesToNotMatchRegex(column="customer_id", regex=_BLANK),
        # Q04 validity: kiểu gốc, số tiền không âm, trạng thái trong miền
        gxe.ExpectColumnValuesToBeInSet(column="amount_is_integer", value_set=[True]),
        gxe.ExpectColumnValuesToNotBeNull(column="amount_number"),
        gxe.ExpectColumnValuesToBeBetween(column="amount_number", min_value=0),
        gxe.ExpectColumnValuesToNotBeNull(column="status"),
        gxe.ExpectColumnValuesToBeInSet(column="status", value_set=list(STATUSES)),
        # Q05 uniqueness trên khóa ghép nguồn
        gxe.ExpectCompoundColumnsToBeUnique(column_list=["order_id", "source_seq"]),
    ):
        suite.add_expectation(expectation)
    definition = context.validation_definitions.add(
        gx.ValidationDefinition(name=f"{name}_validation", data=batch, suite=suite))
    checkpoint = context.checkpoints.add(
        gx.Checkpoint(name=f"{name}_checkpoint", validation_definitions=[definition]))
    result = checkpoint.run(batch_parameters={"dataframe": frame})
    return bool(result.success)
