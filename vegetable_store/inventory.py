from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select, union_all
from sqlalchemy.orm import Session

from .db import write_transaction
from .models import Batch, Product, Sale, WriteOff
from .schemas import BatchCreate, ProductCreate, SaleCreate, WriteOffCreate

CENT = Decimal("0.01")


class ProductNotFound(Exception):
    pass


class InvalidMovement(Exception):
    pass


def list_products(session: Session) -> list[Product]:
    return list(session.scalars(select(Product).order_by(Product.id)))


def create_product(session: Session, data: ProductCreate) -> Product:
    with write_transaction(session):
        product = Product(**data.model_dump())
        session.add(product)
    return product


def receive_batch(session: Session, data: BatchCreate) -> Batch:
    with write_transaction(session):
        product = _require_product(session, data.product_id)
        _check_date(session, product.id, data.received_on)
        batch = Batch(
            **data.model_dump(),
            quantity_left=data.quantity,
            purchase_price=product.purchase_price,
        )
        session.add(batch)
    return batch


def record_sale(session: Session, data: SaleCreate) -> Sale:
    with write_transaction(session):
        product = _require_product(session, data.product_id)
        _check_date(session, product.id, data.sold_on)
        cost = _consume_batches(session, product.id, data.sold_on, data.quantity)
        revenue = (product.sale_price * data.quantity).quantize(CENT, ROUND_HALF_UP)
        sale = Sale(**data.model_dump(), revenue=revenue, cost=cost)
        session.add(sale)
    return sale


def record_write_off(session: Session, data: WriteOffCreate) -> WriteOff:
    with write_transaction(session):
        product = _require_product(session, data.product_id)
        _check_date(session, product.id, data.written_off_on)
        _consume_batches(session, product.id, data.written_off_on, data.quantity)
        write_off = WriteOff(**data.model_dump())
        session.add(write_off)
    return write_off


def _require_product(session: Session, product_id: int) -> Product:
    product = session.get(Product, product_id)
    if product is None:
        raise ProductNotFound("Товар не найден.")
    return product


def _check_date(session: Session, product_id: int, day: date) -> None:
    movement_dates = union_all(
        select(Batch.received_on.label("day")).where(Batch.product_id == product_id),
        select(Sale.sold_on).where(Sale.product_id == product_id),
        select(WriteOff.written_off_on).where(WriteOff.product_id == product_id),
    ).subquery()
    last_day = session.scalar(select(func.max(movement_dates.c.day)))
    if last_day is not None and day < last_day:
        raise InvalidMovement(
            "Дата операции не может быть раньше последнего движения этого товара."
        )


def _consume_batches(
    session: Session, product_id: int, day: date, quantity: Decimal
) -> Decimal:
    batches = session.scalars(
        select(Batch)
        .where(
            Batch.product_id == product_id,
            Batch.received_on <= day,
            Batch.quantity_left > 0,
        )
        .order_by(Batch.received_on, Batch.id)
    )
    remaining = quantity
    cost = Decimal(0)
    for batch in batches:
        consumed = min(remaining, batch.quantity_left)
        batch.quantity_left -= consumed
        cost += consumed * batch.purchase_price
        remaining -= consumed
        if remaining == 0:
            return cost.quantize(CENT, ROUND_HALF_UP)
    raise InvalidMovement("Недостаточно товара на выбранную дату.")
