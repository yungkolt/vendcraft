"""Request and response models for the HTTP API."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from vendcraft_api.domain.states import FindingState, OrderOrigin, OrderState, Severity
from vendcraft_api.models import ConsentLevel, Pillar, Tier


class _FromORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- tenants ---------------------------------------------------------------------


class TenantCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
    entra_tenant_id: uuid.UUID
    default_region: str = Field(default="westus3", max_length=50)
    subscriptions: list[str] = Field(default_factory=list)
    baseline_id: str | None = None


class TenantUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    default_region: str | None = Field(default=None, max_length=50)
    subscriptions: list[str] | None = None
    baseline_id: str | None = None


class TenantOut(_FromORM):
    id: uuid.UUID
    display_name: str
    entra_tenant_id: uuid.UUID
    default_region: str
    # Set by consent verification (Phase 3), never by a client.
    consent_level: ConsentLevel
    subscriptions: list[str]
    baseline_id: str | None
    created_at: datetime
    updated_at: datetime


# ---- catalog ---------------------------------------------------------------------


class ProductVersionOut(_FromORM):
    version: str
    reversible: bool
    manifest: dict[str, Any]
    created_at: datetime


class ProductOut(_FromORM):
    id: str
    name: str
    pillar: Pillar
    tier: Tier
    description: str


class ProductDetail(ProductOut):
    versions: list[ProductVersionOut]


# ---- findings --------------------------------------------------------------------


class FindingOut(_FromORM):
    id: uuid.UUID
    tenant_id: uuid.UUID
    source: str
    check_id: str
    resource_ref: str
    title: str
    severity: Severity
    state: FindingState
    evidence: dict[str, Any]
    first_seen_at: datetime
    last_seen_at: datetime
    accepted_risk_reason: str | None
    accepted_risk_expires_at: datetime | None
    accepted_by: str | None


class AcceptRisk(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)
    expires_at: datetime


# ---- orders ----------------------------------------------------------------------


class OrderCreate(BaseModel):
    product_id: str
    version: str | None = Field(default=None, description="Defaults to the newest version")
    tenant_id: uuid.UUID
    subscription_id: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    finding_id: uuid.UUID | None = Field(default=None, description="The finding this fixes")
    expires_at: datetime | None = None


class OrderOut(_FromORM):
    id: uuid.UUID
    product_id: str
    product_version: str
    tenant_id: uuid.UUID
    subscription_id: str | None
    inputs: dict[str, Any]
    state: OrderState
    origin: OrderOrigin
    origin_client: str | None
    created_by: str
    finding_id: uuid.UUID | None
    reverts_order_id: uuid.UUID | None
    expires_at: datetime | None
    watch_until: datetime | None
    created_at: datetime
    updated_at: datetime


class OrderEventOut(_FromORM):
    id: int
    order_id: uuid.UUID
    from_state: OrderState | None
    to_state: OrderState | None
    actor: str
    message: str
    payload: dict[str, Any]
    created_at: datetime


class Decision(BaseModel):
    reason: str = Field(default="", max_length=2000)


class Rejection(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)
