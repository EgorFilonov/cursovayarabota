from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints

Amount = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=3)]
Price = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
ProductId = Annotated[int, Field(gt=0)]


class ProductCreate(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    group_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
    ]
    unit: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)
    ]
    purchase_price: Price
    sale_price: Price


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    group_name: str
    unit: str
    purchase_price: Amount
    sale_price: Amount


class BatchCreate(BaseModel):
    product_id: ProductId
    received_on: date
    quantity: Quantity


class BatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    received_on: date
    quantity: Amount
    quantity_left: Amount
    purchase_price: Amount


class SaleCreate(BaseModel):
    product_id: ProductId
    sold_on: date
    quantity: Quantity


class SaleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    sold_on: date
    quantity: Amount
    revenue: Amount
    cost: Amount


class WriteOffCreate(BaseModel):
    product_id: ProductId
    written_off_on: date
    quantity: Quantity
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]


class WriteOffRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    written_off_on: date
    quantity: Amount
    reason: str


class Movement(BaseModel):
    product_id: int
    name: str
    group_name: str
    unit: str
    incoming: Amount
    outgoing: Amount
    balance: Amount


class ProductSpoilage(BaseModel):
    product_id: int
    name: str
    unit: str
    received: Amount
    written_off: Amount
    spoilage_percent: Amount


class Spoilage(BaseModel):
    unit: str | None
    received: Amount | None
    written_off: Amount | None
    spoilage_percent: Amount | None
    items: list[ProductSpoilage]


class Margin(BaseModel):
    group_name: str
    revenue: Amount
    cost: Amount
    margin: Amount
    margin_percent: Amount
