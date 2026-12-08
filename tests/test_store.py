import sqlite3
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vegetable_store.main import create_app

DAY_1 = "2026-10-01"
DAY_2 = "2026-10-02"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "store.sqlite3")) as test_client:
        yield test_client


def product(client: TestClient, *, name: str = "Картофель", unit: str = "кг") -> int:
    result = client.post(
        "/products",
        json={
            "name": name,
            "group_name": "Овощи",
            "unit": unit,
            "purchase_price": 20,
            "sale_price": 40,
        },
    )
    assert result.status_code == 201, result.text
    return result.json()["id"]


def receive(client: TestClient, item: int, qty: float, day: str = DAY_1) -> dict:
    response = client.post(
        "/batches", json={"product_id": item, "received_on": day, "quantity": qty}
    )
    assert response.status_code == 201, response.text
    return response.json()


def sell(client: TestClient, item: int, qty: float, day: str = DAY_2):
    return client.post(
        "/sales", json={"product_id": item, "sold_on": day, "quantity": qty}
    )


def write_off(client: TestClient, item: int, qty: float):
    return client.post(
        "/write-offs",
        json={
            "product_id": item,
            "written_off_on": DAY_2,
            "quantity": qty,
            "reason": "Брак",
        },
    )


def test_service_and_catalog(client: TestClient) -> None:
    assert client.get("/").json()["docs"] == "/docs"
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    assert "X-Role" not in client.get("/openapi.json").text
    item = product(client)
    assert client.get("/products").json()[0]["id"] == item


def test_fractional_sale_write_off_and_reports(client: TestClient) -> None:
    item = product(client)
    receive(client, item, 10.5)
    sale = sell(client, item, 4.25)
    assert sale.status_code == 201
    assert sale.json()["revenue"] == 170
    assert sale.json()["cost"] == 85
    assert write_off(client, item, 1.05).status_code == 201

    day1 = client.get("/stock", params={"on": DAY_1}).json()[0]
    assert (day1["incoming"], day1["outgoing"], day1["balance"]) == (10.5, 0, 10.5)
    day2 = client.get("/stock", params={"on": DAY_2}).json()[0]
    assert (day2["incoming"], day2["outgoing"], day2["balance"]) == (0, 5.3, 5.2)

    spoilage = client.get("/spoilage").json()
    assert spoilage["spoilage_percent"] == 10
    assert spoilage["items"][0]["written_off"] == 1.05
    margin = client.get("/margin").json()[0]
    assert margin["margin"] == 85
    assert margin["margin_percent"] == 50


def test_spoilage_does_not_add_different_units(client: TestClient) -> None:
    potatoes = product(client)
    cucumbers = product(client, name="Огурцы", unit="шт")
    receive(client, potatoes, 10)
    receive(client, cucumbers, 20)
    assert write_off(client, potatoes, 1).status_code == 201
    report = client.get("/spoilage").json()
    assert report["received"] is None
    assert report["spoilage_percent"] is None
    assert [row["spoilage_percent"] for row in report["items"]] == [10, 0]


def test_short_stock_rolls_back_partial_consumption(client: TestClient) -> None:
    item = product(client)
    receive(client, item, 2)
    receive(client, item, 1)
    denied = sell(client, item, 4)
    assert denied.status_code == 400
    assert client.get("/stock", params={"on": DAY_2}).json()[0]["balance"] == 3
    assert sell(client, item, 3).status_code == 201
    assert client.get("/stock", params={"on": DAY_2}).json()[0]["balance"] == 0


def test_fifo_uses_cost_saved_when_the_batch_arrived(
    client: TestClient, tmp_path: Path
) -> None:
    item = product(client)
    receive(client, item, 2)
    with sqlite3.connect(tmp_path / "store.sqlite3") as connection:
        connection.execute(
            "UPDATE products SET purchase_price = 30 WHERE id = ?", (item,)
        )
    receive(client, item, 3, DAY_2)
    sale = sell(client, item, 3)
    assert sale.status_code == 201
    assert sale.json()["cost"] == 70


def test_backdated_operation_does_not_change_history(client: TestClient) -> None:
    item = product(client)
    receive(client, item, 10)
    assert sell(client, item, 1).status_code == 201
    assert sell(client, item, 1, DAY_1).status_code == 400
    assert client.get("/stock", params={"on": DAY_1}).json()[0]["balance"] == 10


def test_concurrent_sales_cannot_oversell(client: TestClient) -> None:
    item = product(client)
    receive(client, item, 5)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: sell(client, item, 4).status_code, range(2)))
    assert sorted(results) == [201, 400]
    assert client.get("/stock", params={"on": DAY_2}).json()[0]["balance"] == 1


def test_legacy_sqlite_file_keeps_its_data(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as old:
        old.executescript(
            """
            CREATE TABLE products (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                group_name TEXT NOT NULL, unit TEXT NOT NULL,
                purchase_price INTEGER NOT NULL, sale_price INTEGER NOT NULL
            );
            CREATE TABLE batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL,
                received_on TEXT NOT NULL, quantity INTEGER NOT NULL,
                quantity_left INTEGER NOT NULL, purchase_price INTEGER NOT NULL,
                FOREIGN KEY (product_id) REFERENCES products(id)
            );
            INSERT INTO products VALUES (7, 'Potato', 'Vegetables', 'kg', 20, 40);
            INSERT INTO batches VALUES (5, 7, '2026-10-01', 10, 10, 20);
            """
        )
    with TestClient(create_app(path)) as old_store:
        assert old_store.get("/products").json()[0]["id"] == 7
        sold = sell(old_store, 7, 0.125)
        assert sold.status_code == 201
        assert sold.json()["cost"] == 2.5
        assert (
            old_store.get("/stock", params={"on": DAY_2}).json()[0]["balance"] == 9.875
        )
