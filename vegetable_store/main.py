from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import inventory, reports
from .db import get_session, open_database
from .models import Batch, Product, Sale, WriteOff
from .schemas import (
    BatchCreate,
    BatchRead,
    Margin,
    Movement,
    ProductCreate,
    ProductRead,
    SaleCreate,
    SaleRead,
    Spoilage,
    WriteOffCreate,
    WriteOffRead,
)

SessionDep = Annotated[Session, Depends(get_session)]
router = APIRouter()

CATALOG = "Товары"
OPERATIONS = "Движение товаров"
REPORTS = "Отчёты"


@router.get("/", include_in_schema=False)
def read_root() -> dict[str, str]:
    return {"service": "vegetable-store", "docs": "/docs"}


@router.get("/health", include_in_schema=False)
def health(session: SessionDep) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/products", response_model=list[ProductRead], tags=[CATALOG])
def read_products(session: SessionDep) -> list[Product]:
    """Показать справочник товаров."""
    return inventory.list_products(session)


@router.post(
    "/products",
    response_model=ProductRead,
    status_code=status.HTTP_201_CREATED,
    tags=[CATALOG],
)
def add_product(data: ProductCreate, session: SessionDep) -> Product:
    """Добавить товар с единицей измерения и ценами."""
    return inventory.create_product(session, data)


@router.post(
    "/batches",
    response_model=BatchRead,
    status_code=status.HTTP_201_CREATED,
    tags=[OPERATIONS],
)
def add_batch(data: BatchCreate, session: SessionDep) -> Batch:
    """Зафиксировать поступление партии."""
    return inventory.receive_batch(session, data)


@router.post(
    "/sales",
    response_model=SaleRead,
    status_code=status.HTTP_201_CREATED,
    tags=[OPERATIONS],
)
def add_sale(data: SaleCreate, session: SessionDep) -> Sale:
    """Оформить продажу. Ранние партии расходуются первыми."""
    return inventory.record_sale(session, data)


@router.post(
    "/write-offs",
    response_model=WriteOffRead,
    status_code=status.HTTP_201_CREATED,
    tags=[OPERATIONS],
)
def add_write_off(data: WriteOffCreate, session: SessionDep) -> WriteOff:
    """Списать брак с указанием причины."""
    return inventory.record_write_off(session, data)


@router.get("/stock", tags=[REPORTS])
def read_stock(on: date, session: SessionDep) -> list[Movement]:
    """Показать приход, расход и остаток на конец выбранного дня."""
    return reports.stock_on(session, on)


@router.get("/spoilage", tags=[REPORTS])
def read_spoilage(session: SessionDep) -> Spoilage:
    """Показать долю списанного товара по каждому наименованию."""
    return reports.spoilage(session)


@router.get("/margin", tags=[REPORTS])
def read_margin(session: SessionDep) -> list[Margin]:
    """Рассчитать маржу и маржинальность продаж по группам."""
    return reports.margin_by_group(session)


def create_app(database_path: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine, app.state.session_factory = open_database(database_path)
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(
        title="Овощной магазин",
        version="1.0.0",
        description=(
            "Справочник товаров, приёмка, продажи, списания и отчёты. "
            "Операции выполняет сотрудник магазина. "
            "Движения каждого товара вносятся по порядку дат."
        ),
        lifespan=lifespan,
    )

    @app.exception_handler(inventory.ProductNotFound)
    async def product_not_found(
        _request: Request, error: inventory.ProductNotFound
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @app.exception_handler(inventory.InvalidMovement)
    async def invalid_movement(
        _request: Request, error: inventory.InvalidMovement
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(error)})

    app.include_router(router)
    return app


app = create_app()
