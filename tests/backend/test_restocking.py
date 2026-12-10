"""
Tests for restocking API endpoints.
"""
from datetime import datetime, timedelta

import pytest

from mock_data import restock_orders

TREND_ORDER = {"increasing": 0, "stable": 1, "decreasing": 2}


@pytest.fixture(autouse=True)
def reset_restock_orders():
    """Submitted orders live in a module-level list, so clear it around each
    test to keep tests independent of run order."""
    restock_orders.clear()
    yield
    restock_orders.clear()


class TestRestockRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_get_recommendations_structure(self, client):
        """Test the recommendation response has every field."""
        response = client.get("/api/restocking/recommendations?budget=30000")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, dict)
        for field in ["budget", "max_budget", "total_cost", "remaining_budget", "items", "skipped"]:
            assert field in data

        assert len(data["items"]) > 0
        for line in data["items"]:
            for field in ["item_sku", "item_name", "trend", "quantity",
                          "unit_cost", "line_total", "lead_time_days"]:
                assert field in line
            assert isinstance(line["quantity"], int)
            assert isinstance(line["lead_time_days"], int)
            assert isinstance(line["unit_cost"], (int, float))

    def test_recommendations_stay_within_budget(self, client):
        """Test total cost never exceeds the budget, across a range of budgets."""
        for budget in [0, 500, 5000, 20000, 50000, 100000]:
            data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
            assert data["total_cost"] <= budget + 0.01
            assert abs(data["remaining_budget"] - (budget - data["total_cost"])) < 0.01

    def test_recommendation_totals_calculation(self, client):
        """Test line totals and total cost add up."""
        data = client.get("/api/restocking/recommendations?budget=40000").json()

        for line in data["items"] + data["skipped"]:
            assert abs(line["line_total"] - line["quantity"] * line["unit_cost"]) < 0.01

        assert abs(data["total_cost"] - sum(line["line_total"] for line in data["items"])) < 0.01

    def test_recommendations_use_full_forecasted_quantity(self, client):
        """Test each item is ordered at its forecasted demand."""
        forecasts = {f["item_sku"]: f for f in client.get("/api/demand").json()}
        data = client.get("/api/restocking/recommendations?budget=100000").json()

        for line in data["items"]:
            assert line["quantity"] == forecasts[line["item_sku"]]["forecasted_demand"]

    def test_recommendations_cover_every_forecast(self, client):
        """Test each forecast item appears once, as selected or skipped."""
        forecasts = client.get("/api/demand").json()
        data = client.get("/api/restocking/recommendations?budget=20000").json()

        skus = [line["item_sku"] for line in data["items"] + data["skipped"]]
        assert sorted(skus) == sorted(f["item_sku"] for f in forecasts)

    def test_max_budget_selects_everything(self, client):
        """Test a budget equal to max_budget restocks every forecast item."""
        max_budget = client.get("/api/restocking/recommendations").json()["max_budget"]
        data = client.get(f"/api/restocking/recommendations?budget={max_budget}").json()

        assert data["skipped"] == []
        assert abs(data["total_cost"] - max_budget) < 0.01

    def test_zero_budget_selects_nothing(self, client):
        """Test a zero budget recommends no items."""
        data = client.get("/api/restocking/recommendations?budget=0").json()
        assert data["items"] == []
        assert data["total_cost"] == 0

    def test_recommendations_priority_order(self, client):
        """Test selected items are ranked by trend, then by demand gap."""
        forecasts = {f["item_sku"]: f for f in client.get("/api/demand").json()}
        data = client.get("/api/restocking/recommendations?budget=100000").json()

        keys = [
            (TREND_ORDER[line["trend"]],
             -(forecasts[line["item_sku"]]["forecasted_demand"]
               - forecasts[line["item_sku"]]["current_demand"]))
            for line in data["items"]
        ]
        assert keys == sorted(keys)

    def test_skipped_items_did_not_fit(self, client):
        """Test every skipped item costs more than the budget left over."""
        data = client.get("/api/restocking/recommendations?budget=15000").json()
        assert len(data["skipped"]) > 0

        for line in data["skipped"]:
            assert line["line_total"] > data["remaining_budget"]

    def test_negative_budget_rejected(self, client):
        """Test a negative budget returns a validation error."""
        response = client.get("/api/restocking/recommendations?budget=-100")
        assert response.status_code == 422


class TestRestockOrders:
    """Test suite for GET and POST /api/restocking/orders."""

    def test_get_restock_orders_empty(self, client):
        """Test the list is empty before any order is placed."""
        response = client.get("/api/restocking/orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_restock_order(self, client):
        """Test placing an order returns 201 with the recommended items."""
        recommendation = client.get("/api/restocking/recommendations?budget=30000").json()

        response = client.post("/api/restocking/orders", json={"budget": 30000})
        assert response.status_code == 201

        order = response.json()
        assert order["status"] == "Submitted"
        assert order["budget"] == 30000
        assert order["order_number"].startswith("RST-")
        assert order["items"] == recommendation["items"]
        assert abs(order["total_cost"] - recommendation["total_cost"]) < 0.01

    def test_restock_order_lead_time_calculation(self, client):
        """Test the order lead time is the longest item lead time, and
        expected delivery is submitted date plus that many days."""
        order = client.post("/api/restocking/orders", json={"budget": 50000}).json()

        assert order["lead_time_days"] == max(line["lead_time_days"] for line in order["items"])

        submitted = datetime.fromisoformat(order["submitted_date"])
        expected = datetime.fromisoformat(order["expected_delivery"])
        assert expected - submitted == timedelta(days=order["lead_time_days"])

    def test_created_order_appears_in_list(self, client):
        """Test submitted orders are listed, newest first."""
        first = client.post("/api/restocking/orders", json={"budget": 10000}).json()
        second = client.post("/api/restocking/orders", json={"budget": 20000}).json()

        data = client.get("/api/restocking/orders").json()
        assert [o["id"] for o in data] == [second["id"], first["id"]]
        assert first["order_number"] != second["order_number"]

    def test_create_restock_order_budget_too_low(self, client):
        """Test a budget that fits no item returns 400 and stores nothing."""
        response = client.post("/api/restocking/orders", json={"budget": 1})
        assert response.status_code == 400
        assert "detail" in response.json()

        assert client.get("/api/restocking/orders").json() == []

    def test_create_restock_order_invalid_budget(self, client):
        """Test zero, negative and missing budgets return validation errors."""
        for payload in [{"budget": 0}, {"budget": -50}, {}]:
            response = client.post("/api/restocking/orders", json=payload)
            assert response.status_code == 422

    def test_restock_orders_do_not_change_customer_orders(self, client):
        """Test restock orders are kept apart from customer orders."""
        before = len(client.get("/api/orders").json())
        client.post("/api/restocking/orders", json={"budget": 30000})
        assert len(client.get("/api/orders").json()) == before
