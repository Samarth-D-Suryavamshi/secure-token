import pytest

from src.domain.processor import execute_task


def test_execute_task_strips_none_and_returns_result():
    res = execute_task(" job-1 ", " transform ", {"x": 10, "y": None}, dry_run=False)
    assert res.task_id == "job-1"
    assert res.status == "COMPLETED"
    assert res.output == {"operation": "transform", "data": {"x": 10}}


def test_execute_task_dry_run_flag():
    res = execute_task("job-2", "validate", {"ok": True}, dry_run=True)
    assert res.status == "DRY_RUN_OK"


@pytest.mark.parametrize(
    "bad_id,bad_op",
    [("", "op"), ("   ", "op"), ("id1", ""), ("id1", "   ")],
)
def test_execute_task_rejects_empty_identifiers(bad_id, bad_op):
    with pytest.raises(ValueError):
        execute_task(bad_id, bad_op, {})
