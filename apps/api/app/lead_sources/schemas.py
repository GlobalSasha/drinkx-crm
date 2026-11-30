"""Pydantic schemas for the lead-source dictionary."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field


class LeadSourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    is_active: bool
    is_paid: bool
    is_system: bool
    sort_order: int
    utm_key: str | None = None


class LeadSourceCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    is_paid: bool = False
    sort_order: int = 0
    utm_key: str | None = Field(default=None, max_length=120)


class LeadSourceUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None
    is_paid: bool | None = None
    sort_order: int | None = None
    # "" clears the key; omitted leaves it unchanged.
    utm_key: str | None = Field(default=None, max_length=120)
