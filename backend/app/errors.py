"""领域错误与 HTTP 映射。"""
from __future__ import annotations


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


class ConflictError(ApiError):
    def __init__(self, message: str, code: str = "conflict", details: dict | None = None):
        super().__init__(409, code, message, details)


class PermissionError_(ApiError):
    def __init__(self, message: str = "无权执行该操作", code: str = "forbidden"):
        super().__init__(403, code, message)


class NotFoundError(ApiError):
    def __init__(self, what: str = "资源"):
        super().__init__(404, "not_found", f"{what}不存在或无权访问")


class ValidationError_(ApiError):
    def __init__(self, message: str, code: str = "validation_error", details: dict | None = None):
        super().__init__(400, code, message, details)
