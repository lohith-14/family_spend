"""Category Pydantic schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CategoryCreateRequest(BaseModel):
    category_name: str = Field(..., min_length=2, max_length=60)
    icon: str = Field(default="more_horiz", min_length=2, max_length=40)

    @field_validator("category_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Category name must be at least 2 characters.")
        return cleaned

    @field_validator("icon")
    @classmethod
    def clean_icon(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not all(ch.isalnum() or ch == "_" for ch in cleaned):
            raise ValueError("Icon identifier may only contain lowercase letters, digits, and underscores.")
        return cleaned


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    family_id: int | None = None
    category_name: str
    icon: str
    is_default: bool
    created_at: datetime
