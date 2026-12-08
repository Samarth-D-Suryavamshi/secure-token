
import pytest

from src.st_app import insurance

# Chat/document helper behaviour moved to core_llm and is covered through the metered gateway in
# tests/integration/test_gateway.py::test_core_helpers_go_through_the_gateway.


@pytest.mark.parametrize(("result", "verified", "eligible", "expected"), [
    ({"confidence": 0.69, "evaluation_status": "COMPLETED"}, True, True, "MANUAL_REVIEW"),
    ({"confidence": 0.70, "evaluation_status": "PARTIAL"}, True, True, "MANUAL_REVIEW"),
    ({"confidence": 0.70, "evaluation_status": "COMPLETED"}, False, True, "MANUAL_REVIEW"),
    ({"confidence": 0.70, "evaluation_status": "COMPLETED"}, True, False, "REJECTED"),
    ({"confidence": 0.70, "evaluation_status": "COMPLETED"}, True, True, "APPROVED_PENDING_SETTLEMENT"),
])
def test_advisory_gates(result, verified, eligible, expected):
    assert insurance.apply_advisory_gates(result, verified_usage=verified, eligible=eligible)[0] == expected
