"""Layer 5/7/8: NL-to-SQL over the structured HR records.

Safety model:
  * Intent + slot extraction maps a natural-language question to a *fixed*,
    parameterised SQL template (no free-form SQL from the model).
  * Optional LLM-generated SQL is accepted ONLY if it passes a strict guard
    (single read-only SELECT, allow-listed tables, mandatory LIMIT) validated
    with sqlglot. Disabled by default.
  * RBAC scopes rows: an employee may only read their own records.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.security.rbac import Principal, can

ALLOWED_TABLES = {"employees", "leave_records"}


@dataclass
class RecordAnswer:
    text: str
    data: dict
    matched: bool


def _employee_scope(principal: Principal) -> str | None:
    """Return the external_id an employee is restricted to, or None for HR/admin."""
    if can(principal.role, "records.read_any"):
        return None
    return principal.external_id


def answer_record_question(session: Session, question: str, principal: Principal) -> RecordAnswer:
    q = question.lower()
    scope = _employee_scope(principal)
    year = dt.date.today().year
    ym = re.search(r"(20\d{2})", q)
    if ym:
        year = int(ym.group(1))

    # --- intent: remaining annual leave balance ---
    bal_q = re.search(r"\b(leave|holiday|vacation|urlop)\b", q) and re.search(
        r"\b(left|remaining|balance|saldo|ile)\b", q)
    if bal_q:
        return _leave_balance(session, scope, year)

    # --- intent: how many leave days taken ---
    if re.search(r"\b(leave|urlop|days off)\b", q) and re.search(r"\b(taken|used|wykorzyst)\b", q):
        return _leave_taken(session, scope, year)

    # --- intent: who is my manager ---
    if re.search(r"\b(manager|przełożony|kierownik)\b", q):
        return _manager(session, scope)

    return RecordAnswer(text="", data={}, matched=False)


def _resolve_employee(session: Session, scope: str | None):
    if scope is None:
        return None  # HR/admin without a named subject -> caller should ask which employee
    row = session.execute(
        text("SELECT id, full_name, annual_leave_entitlement, manager_external_id "
             "FROM employees WHERE external_id = :eid"),
        {"eid": scope},
    ).first()
    return row


def _leave_balance(session: Session, scope: str | None, year: int) -> RecordAnswer:
    emp = _resolve_employee(session, scope)
    if scope is None:
        return RecordAnswer("Please specify which employee (external id) to look up.", {}, True)
    if emp is None:
        return RecordAnswer("I couldn't find your employee record.", {}, True)
    used = session.execute(
        text("SELECT COALESCE(SUM(days),0) FROM leave_records lr "
             "WHERE lr.employee_id = :id AND lr.leave_type='annual' AND lr.status='approved' "
             "AND CAST(strftime('%Y', lr.start_date) AS INTEGER) = :yr"
             if session.bind.dialect.name == "sqlite" else
             "SELECT COALESCE(SUM(days),0) FROM leave_records lr "
             "WHERE lr.employee_id = :id AND lr.leave_type='annual' AND lr.status='approved' "
             "AND EXTRACT(YEAR FROM lr.start_date) = :yr"),
        {"id": emp.id, "yr": year},
    ).scalar_one()
    remaining = float(emp.annual_leave_entitlement) - float(used)
    data = {"entitlement": emp.annual_leave_entitlement, "used": float(used),
            "remaining": remaining, "year": year}
    return RecordAnswer(
        text=(f"{emp.full_name}, in {year} you have used {float(used):g} of "
              f"{emp.annual_leave_entitlement} annual-leave days, so {remaining:g} remain."),
        data=data, matched=True,
    )


def _leave_taken(session: Session, scope: str | None, year: int) -> RecordAnswer:
    bal = _leave_balance(session, scope, year)
    if not bal.data:
        return bal
    return RecordAnswer(text=f"You have taken {bal.data['used']:g} annual-leave days in {year}.",
                        data=bal.data, matched=True)


def _manager(session: Session, scope: str | None) -> RecordAnswer:
    emp = _resolve_employee(session, scope)
    if scope is None:
        return RecordAnswer("Please specify which employee to look up.", {}, True)
    if emp is None or not emp.manager_external_id:
        return RecordAnswer("No manager is recorded for you.", {}, True)
    mgr = session.execute(text("SELECT full_name FROM employees WHERE external_id=:eid"),
                          {"eid": emp.manager_external_id}).first()
    name = mgr.full_name if mgr else emp.manager_external_id
    return RecordAnswer(text=f"Your manager is {name}.", data={"manager": name}, matched=True)


# ---- optional strict guard for LLM-generated SQL (off by default) ----
def validate_readonly_sql(sql: str) -> str:
    import sqlglot
    from sqlglot import exp

    parsed = sqlglot.parse(sql, read="postgres")
    if len(parsed) != 1 or not isinstance(parsed[0], exp.Select):
        raise ValueError("only a single SELECT statement is allowed")
    stmt = parsed[0]
    for t in stmt.find_all(exp.Table):
        if t.name not in ALLOWED_TABLES:
            raise ValueError(f"table not allow-listed: {t.name}")
    for bad in (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Alter, exp.Command):
        if stmt.find(bad):
            raise ValueError("write/DDL statements are forbidden")
    if not stmt.args.get("limit"):
        stmt.limit(100, copy=False)
    return stmt.sql(dialect="postgres")
