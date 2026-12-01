from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from vendcraft_api.auth import Action, Principal, require
from vendcraft_api.db import get_session
from vendcraft_api.models import Product
from vendcraft_api.schemas import ProductDetail, ProductOut

router = APIRouter(prefix="/api/v1/products", tags=["catalog"])


@router.get("", response_model=list[ProductOut], summary="List catalog products")
def list_products(
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
) -> list[Product]:
    return list(session.scalars(select(Product).order_by(Product.pillar, Product.name)))


@router.get("/{product_id}", response_model=ProductDetail, summary="Get a product and versions")
def get_product(
    product_id: str,
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
) -> Product:
    product = session.scalars(
        select(Product).where(Product.id == product_id).options(selectinload(Product.versions))
    ).first()
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "product not found")
    return product
