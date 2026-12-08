from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import case, func, literal, select, type_coerce, union_all
from sqlalchemy.orm import Session

from .models import MONEY, QUANTITY, Batch, Product, Sale, WriteOff
from .schemas import Margin, Movement, ProductSpoilage, Spoilage

ZERO = Decimal(0)
PERCENT = Decimal("0.01")


def stock_on(session: Session, day: date) -> list[Movement]:
    zero = literal(ZERO, type_=QUANTITY)
    movements = union_all(
        select(
            Batch.product_id,
            Batch.received_on.label("day"),
            Batch.quantity.label("incoming"),
            zero.label("outgoing"),
        ),
        select(Sale.product_id, Sale.sold_on, zero, Sale.quantity),
        select(WriteOff.product_id, WriteOff.written_off_on, zero, WriteOff.quantity),
    ).subquery()
    summary = (
        select(
            movements.c.product_id,
            _quantity_sum(
                case((movements.c.day == day, movements.c.incoming), else_=zero)
            ).label("incoming"),
            _quantity_sum(
                case((movements.c.day == day, movements.c.outgoing), else_=zero)
            ).label("outgoing"),
            _quantity_sum(movements.c.incoming - movements.c.outgoing).label("balance"),
        )
        .where(movements.c.day <= day)
        .group_by(movements.c.product_id)
        .subquery()
    )
    rows = session.execute(
        select(
            Product.id,
            Product.name,
            Product.group_name,
            Product.unit,
            summary.c.incoming,
            summary.c.outgoing,
            summary.c.balance,
        )
        .outerjoin(summary, summary.c.product_id == Product.id)
        .order_by(Product.id)
    )
    return [
        Movement(
            product_id=row.id,
            name=row.name,
            group_name=row.group_name,
            unit=row.unit,
            incoming=row.incoming or ZERO,
            outgoing=row.outgoing or ZERO,
            balance=row.balance or ZERO,
        )
        for row in rows
    ]


def spoilage(session: Session) -> Spoilage:
    incoming = (
        select(Batch.product_id, _quantity_sum(Batch.quantity).label("received"))
        .group_by(Batch.product_id)
        .subquery()
    )
    write_offs = (
        select(
            WriteOff.product_id, _quantity_sum(WriteOff.quantity).label("written_off")
        )
        .group_by(WriteOff.product_id)
        .subquery()
    )
    rows = session.execute(
        select(
            Product.id,
            Product.name,
            Product.unit,
            incoming.c.received,
            write_offs.c.written_off,
        )
        .outerjoin(incoming, incoming.c.product_id == Product.id)
        .outerjoin(write_offs, write_offs.c.product_id == Product.id)
        .order_by(Product.id)
    )
    items = [
        ProductSpoilage(
            product_id=row.id,
            name=row.name,
            unit=row.unit,
            received=row.received or ZERO,
            written_off=row.written_off or ZERO,
            spoilage_percent=_percent(row.written_off or ZERO, row.received or ZERO),
        )
        for row in rows
    ]
    units = {item.unit for item in items if item.received or item.written_off}
    if len(units) > 1:
        return Spoilage(
            unit=None,
            received=None,
            written_off=None,
            spoilage_percent=None,
            items=items,
        )
    received = sum((item.received for item in items), ZERO)
    written_off = sum((item.written_off for item in items), ZERO)
    return Spoilage(
        unit=next(iter(units), None),
        received=received,
        written_off=written_off,
        spoilage_percent=_percent(written_off, received),
        items=items,
    )


def margin_by_group(session: Session) -> list[Margin]:
    rows = session.execute(
        select(
            Product.group_name,
            type_coerce(func.sum(Sale.revenue), MONEY).label("revenue"),
            type_coerce(func.sum(Sale.cost), MONEY).label("cost"),
        )
        .outerjoin(Sale, Sale.product_id == Product.id)
        .group_by(Product.group_name)
        .order_by(Product.group_name)
    )
    result = []
    for row in rows:
        revenue = row.revenue or ZERO
        cost = row.cost or ZERO
        profit = revenue - cost
        result.append(
            Margin(
                group_name=row.group_name,
                revenue=revenue,
                cost=cost,
                margin=profit,
                margin_percent=_percent(profit, revenue),
            )
        )
    return result


def _quantity_sum(column):
    return type_coerce(func.sum(column), QUANTITY)


def _percent(part: Decimal, total: Decimal) -> Decimal:
    if total == 0:
        return ZERO
    return (part * 100 / total).quantize(PERCENT, ROUND_HALF_UP)
