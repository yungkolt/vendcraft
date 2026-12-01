"""ORM models. The API owns the schema (Alembic); the worker reads/writes the same tables.

Enumerated columns are stored as strings with a CHECK constraint, so the
database rejects values the domain doesn't know about even if application code
is bypassed. Order events and receipts are append-only, enforced by database
triggers created in the migrations.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from vendcraft_api.db import Base
from vendcraft_api.domain.states import FindingState, OrderOrigin, OrderState, Severity


def one_of(column: str, values: type[StrEnum], name: str) -> CheckConstraint:
    """CHECK constraint limiting ``column`` to the members of ``values``."""
    allowed = ", ".join(f"'{v.value}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _updated_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


def _jsonb_object() -> Mapped[dict[str, Any]]:
    return mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))


# ---- Job queue ----------------------------------------------------------------


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Job(Base):
    """A unit of background work, claimed by workers with ``FOR UPDATE SKIP LOCKED``."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')", name="status_valid"
        ),
        # The worker's claim query filters on status + run_after, ordered by created_at.
        Index("ix_jobs_claim", "status", "run_after", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    kind: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = _jsonb_object()
    status: Mapped[str] = mapped_column(
        String(20), default=JobStatus.QUEUED.value, server_default=JobStatus.QUEUED.value
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(200))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class WorkerHeartbeat(Base):
    """Last-seen record per worker process, used by /healthz."""

    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    hostname: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(50))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# ---- Tenants and findings -----------------------------------------------------


class ConsentLevel(StrEnum):
    NONE = "none"
    READER = "reader"
    OPERATOR = "operator"


class Tenant(Base):
    """A managed Microsoft Entra tenant, optionally with Azure subscriptions."""

    __tablename__ = "tenants"
    __table_args__ = (one_of("consent_level", ConsentLevel, "consent_level_valid"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    display_name: Mapped[str] = mapped_column(String(200))
    entra_tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True)
    default_region: Mapped[str] = mapped_column(
        String(50), default="westus3", server_default="westus3"
    )
    consent_level: Mapped[str] = mapped_column(
        String(20), default=ConsentLevel.NONE.value, server_default=ConsentLevel.NONE.value
    )
    # Identity-only tenants have no subscriptions.
    subscriptions: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    baseline_id: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class ScanRun(Base):
    """One run of one scanner against one tenant."""

    __tablename__ = "scan_runs"
    __table_args__ = (one_of("status", JobStatus, "status_valid"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(
        String(20), default=JobStatus.QUEUED.value, server_default=JobStatus.QUEUED.value
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[dict[str, Any]] = _jsonb_object()
    created_at: Mapped[datetime] = _created_at()


class Finding(Base):
    """A normalized scanner result, identified by (tenant, source, check, resource)."""

    __tablename__ = "findings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "source", "check_id", "resource_ref", name="uq_findings_key"),
        one_of("state", FindingState, "state_valid"),
        one_of("severity", Severity, "severity_valid"),
        # Accepting a risk is a decision someone owns, with a reason and an end date.
        CheckConstraint(
            "state <> 'ACCEPTED_RISK' OR (accepted_risk_reason IS NOT NULL "
            "AND accepted_risk_expires_at IS NOT NULL AND accepted_by IS NOT NULL)",
            name="accepted_risk_is_owned",
        ),
        Index("ix_findings_tenant_state_severity", "tenant_id", "state", "severity"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(50))
    check_id: Mapped[str] = mapped_column(String(200))
    # Empty string for tenant-wide findings, so the unique key still applies.
    resource_ref: Mapped[str] = mapped_column(String(1000), default="", server_default="")
    title: Mapped[str] = mapped_column(String(500))
    severity: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(
        String(30), default=FindingState.OPEN.value, server_default=FindingState.OPEN.value
    )
    evidence: Mapped[dict[str, Any]] = _jsonb_object()
    first_seen_at: Mapped[datetime] = _created_at()
    last_seen_at: Mapped[datetime] = _created_at()
    last_scan_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("scan_runs.id", ondelete="SET NULL")
    )
    accepted_risk_reason: Mapped[str | None] = mapped_column(Text)
    accepted_risk_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[str | None] = mapped_column(String(200))
    updated_at: Mapped[datetime] = _updated_at()


# ---- Catalog --------------------------------------------------------------------


class Pillar(StrEnum):
    AZURE = "azure"
    IDENTITY = "identity"


class Tier(StrEnum):
    STANDARD = "standard"
    ELEVATED = "elevated"
    CRITICAL = "critical"


class Product(Base):
    """A catalog product (loaded from /catalog). Versions hold the manifests."""

    __tablename__ = "products"
    __table_args__ = (
        one_of("pillar", Pillar, "pillar_valid"),
        one_of("tier", Tier, "tier_valid"),
    )

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    pillar: Mapped[str] = mapped_column(String(20))
    tier: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = _created_at()

    versions: Mapped[list["ProductVersion"]] = relationship(
        back_populates="product", order_by="ProductVersion.created_at.desc()"
    )


class ProductVersion(Base):
    __tablename__ = "product_versions"
    __table_args__ = (UniqueConstraint("product_id", "version", name="uq_product_versions_key"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"))
    version: Mapped[str] = mapped_column(String(50))
    manifest: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # ADR 0004: products whose changes can't be undone say so up front.
    reversible: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = _created_at()

    product: Mapped[Product] = relationship(back_populates="versions")


# ---- Orders -----------------------------------------------------------------------


class Order(Base):
    """A request to change a tenant, from an operator, agent, schedule or rollback."""

    __tablename__ = "orders"
    __table_args__ = (
        one_of("state", OrderState, "state_valid"),
        one_of("origin", OrderOrigin, "origin_valid"),
        # Retrying a POST with the same Idempotency-Key returns the original order.
        UniqueConstraint("created_by", "idempotency_key", name="uq_orders_idempotency"),
        # Revert orders must say what they revert, and only revert orders may.
        CheckConstraint(
            "(origin IN ('revert', 'auto_rollback')) = (reverts_order_id IS NOT NULL)",
            name="revert_has_target",
        ),
        # Agent orders always record which client asked.
        CheckConstraint(
            "origin <> 'agent' OR origin_client IS NOT NULL", name="agent_names_client"
        ),
        Index("ix_orders_tenant_state", "tenant_id", "state"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    product_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("product_versions.id", ondelete="RESTRICT")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    subscription_id: Mapped[str | None] = mapped_column(String(100))
    inputs: Mapped[dict[str, Any]] = _jsonb_object()
    state: Mapped[str] = mapped_column(
        String(30), default=OrderState.DRAFT.value, server_default=OrderState.DRAFT.value
    )
    origin: Mapped[str] = mapped_column(String(20))
    origin_client: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[str] = mapped_column(String(200))
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    finding_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("findings.id", ondelete="SET NULL")
    )
    reverts_order_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT")
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # ADR 0005: end of the watch window while the order is WATCHING.
    watch_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()

    version: Mapped[ProductVersion] = relationship(lazy="joined", innerjoin=True)

    @property
    def product_id(self) -> str:
        return self.version.product_id

    @property
    def product_version(self) -> str:
        return self.version.version


class OrderEvent(Base):
    """Append-only history of an order. A database trigger rejects UPDATE and DELETE."""

    __tablename__ = "order_events"
    __table_args__ = (Index("ix_order_events_order_id_id", "order_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"))
    from_state: Mapped[str | None] = mapped_column(String(30))
    to_state: Mapped[str | None] = mapped_column(String(30))
    actor: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text, default="", server_default="")
    payload: Mapped[dict[str, Any]] = _jsonb_object()
    created_at: Mapped[datetime] = _created_at()


class Receipt(Base):
    """Immutable record of what an order did. A database trigger rejects UPDATE and DELETE.

    ``previous_sha256`` chains receipts so history can't be edited quietly
    (tamper-evident receipts; the chain is computed when receipts are written).
    """

    __tablename__ = "receipts"

    id: Mapped[uuid.UUID] = _uuid_pk()
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), unique=True
    )
    body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    sha256: Mapped[str] = mapped_column(String(64))
    previous_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created_at()
