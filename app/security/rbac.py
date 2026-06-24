"""Layer 9 (Security & Governance): role-based access control."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Role(str, Enum):
    EMPLOYEE = "employee"
    MANAGER = "manager"
    HR = "hr"
    ADMIN = "admin"


@dataclass(frozen=True)
class Principal:
    sub: str
    name: str
    role: Role
    external_id: str | None = None


# capability -> roles allowed
_POLICY: dict[str, set[Role]] = {
    "rag.query": {Role.EMPLOYEE, Role.MANAGER, Role.HR, Role.ADMIN},
    "records.read_self": {Role.EMPLOYEE, Role.MANAGER, Role.HR, Role.ADMIN},
    "records.read_any": {Role.HR, Role.ADMIN},
    "ingest.write": {Role.HR, Role.ADMIN},
    "gdpr.erase": {Role.HR, Role.ADMIN},
    "audit.read": {Role.HR, Role.ADMIN},
}


def can(role: Role, capability: str) -> bool:
    return role in _POLICY.get(capability, set())


def require(role: Role, capability: str) -> None:
    if not can(role, capability):
        raise PermissionError(f"role '{role.value}' lacks capability '{capability}'")
