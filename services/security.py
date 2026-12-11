from dataclasses import dataclass, field
import time
import threading
from storage.database import uid


class DomainError(Exception):
    def __init__(self, code, message, status=409, details=None):
        super().__init__(message)
        self.code, self.message, self.status, self.details = (
            code,
            message,
            status,
            details or {},
        )


SCOPES = {
    "viewer": {"read", "knowledge:read"},
    "analyst": {
        "read",
        "knowledge:read",
        "dataset:write",
        "plan:write",
        "run:write",
        "wiki:draft",
    },
    "owner": {
        "read",
        "knowledge:read",
        "dataset:write",
        "plan:write",
        "run:write",
        "wiki:draft",
        "wiki:publish",
        "project:manage",
    },
}


@dataclass
class Context:
    db: object
    user_id: str
    project_id: str
    trace_id: str = field(default_factory=uid)
    deadline: float = field(default_factory=lambda: time.monotonic() + 30)
    calls: int = 0
    max_calls: int = 12
    parent_span_id: str | None = None
    model_timeout: float = 12
    session_id: str | None = None
    _lock: object = field(default_factory=threading.Lock, repr=False)

    def require(self, scope):
        role = self.db.role(self.project_id, self.user_id)
        if not role or scope not in SCOPES[role]:
            raise DomainError("FORBIDDEN", "当前主体没有该项目操作权限。", 403)
        project = self.db.get("project", self.project_id, self.project_id)
        if project and project.get("deleted"):
            raise DomainError("PROJECT_DELETED", "项目已移入回收站，请先恢复。", 410)

    def object(self, kind, object_id, scope="read"):
        self.require(scope)
        value = self.db.get(kind, object_id, self.project_id)
        if not value:
            raise DomainError("NOT_FOUND", "对象不存在或不属于当前项目。", 404)
        return value

    def consume(self):
        with self._lock:
            if self.calls >= self.max_calls or time.monotonic() >= self.deadline:
                raise DomainError(
                    "BUDGET_EXCEEDED", "调用次数或总deadline已用尽。", 429
                )
            self.calls += 1
