"""Family and family membership Pydantic schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FamilyCreateRequest(BaseModel):
    family_name: str = Field(..., min_length=2, max_length=120)

    @field_validator("family_name")
    @classmethod
    def clean_family_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Family name must be at least 2 characters.")
        return cleaned


class FamilyJoinRequest(BaseModel):
    invite_code: str = Field(..., min_length=6, max_length=16)

    @field_validator("invite_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        cleaned = value.strip().upper().replace(" ", "").replace("-", "")
        if not cleaned.isalnum():
            raise ValueError("Invitation code must contain only letters and numbers.")
        return cleaned


class FamilySettingsUpdateRequest(BaseModel):
    family_name: str = Field(..., min_length=2, max_length=120)

    @field_validator("family_name")
    @classmethod
    def clean_family_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Family name must be at least 2 characters.")
        return cleaned


class FamilyMemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int  # family_members.id
    user_id: int
    full_name: str
    email: str
    profile_image: str | None = None
    role: str
    joined_at: datetime


class FamilyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    family_name: str
    invite_code: str
    created_by: int | None = None
    member_count: int = 0
    current_user_role: str
    created_at: datetime
    updated_at: datetime
