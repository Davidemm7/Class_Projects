import pytest

from app.security.rbac import Principal, Role
from app.services.records import answer_record_question, validate_readonly_sql


def test_leave_balance_for_self(session):
    p = Principal(sub="alice", name="Alice", role=Role.EMPLOYEE, external_id="E1001")
    ans = answer_record_question(session, "How many leave days do I have left?", p)
    assert ans.matched
    # Alice has 26 entitlement and 10 used in seed -> 16 remain
    assert ans.data["remaining"] == 16


def test_employee_scope_blocks_others(session):
    p = Principal(sub="alice", name="Alice", role=Role.EMPLOYEE, external_id="E1001")
    # employee scope is pinned to their own external_id; cannot widen
    ans = answer_record_question(session, "who is my manager?", p)
    assert ans.matched and "Carol" in ans.text


def test_sql_guard_rejects_writes():
    with pytest.raises(ValueError):
        validate_readonly_sql("DELETE FROM employees")
    safe = validate_readonly_sql("SELECT full_name FROM employees WHERE id = 1")
    assert "LIMIT" in safe.upper()


def test_sql_guard_rejects_unknown_table():
    with pytest.raises(ValueError):
        validate_readonly_sql("SELECT * FROM secrets")
