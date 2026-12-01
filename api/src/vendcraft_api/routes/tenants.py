import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vendcraft_api.auth import Action, Principal, require
from vendcraft_api.db import get_session
from vendcraft_api.models import Tenant
from vendcraft_api.schemas import TenantCreate, TenantOut, TenantUpdate

router = APIRouter(prefix="/api/v1/tenants", tags=["tenants"])


def _get(session: Session, tenant_id: uuid.UUID) -> Tenant:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "tenant not found")
    return tenant


@router.get("", response_model=list[TenantOut], summary="List tenants")
def list_tenants(
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
) -> list[Tenant]:
    return list(session.scalars(select(Tenant).order_by(Tenant.display_name)))


@router.post(
    "", response_model=TenantOut, status_code=status.HTTP_201_CREATED, summary="Add a tenant"
)
def create_tenant(
    body: TenantCreate,
    _: Principal = require(Action.MANAGE_TENANTS),
    session: Session = Depends(get_session),
) -> Tenant:
    # consent_level always starts at 'none'; only consent verification raises it.
    tenant = Tenant(**body.model_dump())
    session.add(tenant)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "a tenant with this Entra tenant ID already exists"
        ) from None
    session.refresh(tenant)
    return tenant


@router.get("/{tenant_id}", response_model=TenantOut, summary="Get a tenant")
def get_tenant(
    tenant_id: uuid.UUID,
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
) -> Tenant:
    return _get(session, tenant_id)


@router.patch("/{tenant_id}", response_model=TenantOut, summary="Update a tenant")
def update_tenant(
    tenant_id: uuid.UUID,
    body: TenantUpdate,
    _: Principal = require(Action.MANAGE_TENANTS),
    session: Session = Depends(get_session),
) -> Tenant:
    tenant = _get(session, tenant_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(tenant, key, value)
    session.commit()
    session.refresh(tenant)
    return tenant
