import pytest

from app.security.rbac import Role, can, require


def test_employee_cannot_read_any():
    assert not can(Role.EMPLOYEE, "records.read_any")
    assert can(Role.HR, "records.read_any")


def test_require_raises():
    with pytest.raises(PermissionError):
        require(Role.EMPLOYEE, "gdpr.erase")
    require(Role.HR, "gdpr.erase")  # no raise
