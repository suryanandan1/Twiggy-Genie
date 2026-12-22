"""Response models for the shared error format (see app/core/errors.py)."""

from typing import Any

from pydantic import BaseModel


class FieldErrorDetail(BaseModel):
    field: str
    message: str
    type: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[Any] | None = None
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
