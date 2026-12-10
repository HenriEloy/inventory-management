"""
Tests for restocking API endpoints.
"""
from datetime import datetime, timedelta

import pytest

import mock_data


@pytest.fixture(autouse=True)
def clear_restocking_orders():
    """Reset the in-memory restocking orders around each test."""
    mock_data.restocking_orders.clear()
    yield
    mock_data.restocking_orders.clear()


class TestRestockingRecommendations:
    """Test suite for the restocking recommendations endpoint."""

    def test_get_recommendations_structure(self, client):
        """Test the recommendation response structure."""
        response = client.get("/api/restocking/recommendations?budget=50000&warehouse=Tokyo")
        assert response.status_code == 200

        data = response.json()
        for field in ["budget", "items", "skipped", "total_cost", "remaining_budget",
                      "total_needed", "warehouse", "lead_time_days", "expected_delivery"]:
            assert field in data
        assert data["warehouse"] == "Tokyo"
        assert data["lead_time_days"] == 7

        for item in data["items"]:
            for field in ["sku", "name", "trend", "forecasted_demand", "quantity_on_hand",
                          "quantity", "unit_cost", "line_total"]:
                assert field in item

    def test_zero_budget_recommends_nothing(self, client):
        """Test that a zero budget recommends no items."""
        response = client.get("/api/restocking/recommendations?budget=0")
        assert response.status_code == 200

        data = response.json()
        assert data["items"] == []
        assert data["total_cost"] == 0
        assert len(data["skipped"]) > 0

    def test_full_budget_recommends_all_shortfalls(self, client):
        """Test that a budget covering total need recommends every shortfall item."""
        total_needed = client.get("/api/restocking/recommendations?budget=0").json()["total_needed"]

        data = client.get(f"/api/restocking/recommendations?budget={total_needed}").json()
        forecasts = client.get("/api/demand").json()
        shortfall_skus = {f["item_sku"] for f in forecasts if f["forecasted_demand"] > f["quantity_on_hand"]}

        assert {i["sku"] for i in data["items"]} == shortfall_skus
        assert data["skipped"] == []
        assert abs(data["total_cost"] - total_needed) < 0.01

    def test_recommendation_quantity_calculation(self, client):
        """Test that quantity is the shortfall and line total is quantity times unit cost."""
        data = client.get("/api/restocking/recommendations?budget=1000000").json()

        for item in data["items"]:
            assert item["quantity"] == item["forecasted_demand"] - item["quantity_on_hand"]
            assert abs(item["line_total"] - item["quantity"] * item["unit_cost"]) < 0.01

    def test_recommendations_sorted_by_shortfall(self, client):
        """Test that items are ranked by largest shortfall first."""
        data = client.get("/api/restocking/recommendations?budget=1000000").json()

        quantities = [i["quantity"] for i in data["items"]]
        assert quantities == sorted(quantities, reverse=True)

    def test_total_cost_within_budget(self, client):
        """Test that allocated cost never exceeds the budget."""
        for budget in [1000, 10000, 25000, 60000]:
            data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
            assert data["total_cost"] <= budget
            assert abs(data["remaining_budget"] - (budget - data["total_cost"])) < 0.01

    def test_greedy_skips_item_that_does_not_fit(self, client):
        """Test that an unaffordable item is skipped while a later cheaper item is taken."""
        ranked = client.get("/api/restocking/recommendations?budget=1000000").json()["items"]
        first, second = ranked[0], ranked[1]
        # Pick two items where the second is cheaper than the first, budget fits only the second
        assert second["line_total"] < first["line_total"]
        budget = second["line_total"]

        data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
        skus = [i["sku"] for i in data["items"]]
        assert first["sku"] not in skus
        assert second["sku"] in skus
        assert first["sku"] in [s["sku"] for s in data["skipped"]]

    def test_negative_budget(self, client):
        """Test that a negative budget is rejected."""
        response = client.get("/api/restocking/recommendations?budget=-1")
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_unknown_warehouse(self, client):
        """Test that an unknown warehouse is rejected."""
        response = client.get("/api/restocking/recommendations?budget=1000&warehouse=Paris")
        assert response.status_code == 400
        assert "warehouse" in response.json()["detail"].lower()


class TestRestockingOrders:
    """Test suite for submitting and listing restocking orders."""

    def test_get_restocking_orders_empty(self, client):
        """Test that no restocking orders exist initially."""
        response = client.get("/api/restocking/orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_restocking_order(self, client):
        """Test submitting a restocking order."""
        response = client.post("/api/restocking/orders", json={
            "warehouse": "London",
            "items": [{"sku": "WDG-001", "quantity": 10}]
        })
        assert response.status_code == 201

        order = response.json()
        assert order["order_number"] == "RST-0001"
        assert order["warehouse"] == "London"
        assert order["status"] == "Submitted"
        assert order["lead_time_days"] == 10
        assert order["items"][0]["name"] == "Industrial Widget Type A"

    def test_create_order_recomputes_prices(self, client):
        """Test that unit cost and totals come from forecast data, not the client."""
        forecast = next(f for f in client.get("/api/demand").json() if f["item_sku"] == "VLV-506")

        order = client.post("/api/restocking/orders", json={
            "warehouse": "Tokyo",
            "items": [{"sku": "VLV-506", "quantity": 3, "unit_cost": 0.01}]
        }).json()

        assert order["items"][0]["unit_cost"] == forecast["unit_cost"]
        assert abs(order["total_value"] - 3 * forecast["unit_cost"]) < 0.01

    def test_create_order_expected_delivery(self, client):
        """Test that expected delivery is submission date plus warehouse lead time."""
        order = client.post("/api/restocking/orders", json={
            "warehouse": "San Francisco",
            "items": [{"sku": "GSK-203", "quantity": 5}]
        }).json()

        submitted = datetime.fromisoformat(order["submitted_date"])
        expected = datetime.fromisoformat(order["expected_delivery"])
        assert order["lead_time_days"] == 5
        assert expected - submitted == timedelta(days=5)

    def test_created_order_is_listed(self, client):
        """Test that a submitted order appears in the list."""
        created = client.post("/api/restocking/orders", json={
            "warehouse": "Tokyo",
            "items": [{"sku": "FLT-405", "quantity": 100}]
        }).json()

        data = client.get("/api/restocking/orders").json()
        assert len(data) == 1
        assert data[0]["id"] == created["id"]

    def test_get_restocking_orders_by_warehouse(self, client):
        """Test filtering restocking orders by warehouse."""
        for warehouse in ["Tokyo", "London"]:
            client.post("/api/restocking/orders", json={
                "warehouse": warehouse,
                "items": [{"sku": "SNR-420", "quantity": 1}]
            })

        data = client.get("/api/restocking/orders?warehouse=Tokyo").json()
        assert len(data) == 1
        assert data[0]["warehouse"] == "Tokyo"

        assert len(client.get("/api/restocking/orders?warehouse=all").json()) == 2

    def test_create_order_unknown_sku(self, client):
        """Test that an unknown SKU is rejected."""
        response = client.post("/api/restocking/orders", json={
            "warehouse": "Tokyo",
            "items": [{"sku": "NOPE-999", "quantity": 1}]
        })
        assert response.status_code == 400
        assert "NOPE-999" in response.json()["detail"]
        assert client.get("/api/restocking/orders").json() == []

    def test_create_order_unknown_warehouse(self, client):
        """Test that an unknown warehouse is rejected."""
        response = client.post("/api/restocking/orders", json={
            "warehouse": "Paris",
            "items": [{"sku": "WDG-001", "quantity": 1}]
        })
        assert response.status_code == 400

    def test_create_order_empty_items(self, client):
        """Test that an order with no items fails validation."""
        response = client.post("/api/restocking/orders", json={"warehouse": "Tokyo", "items": []})
        assert response.status_code == 422

    def test_create_order_non_positive_quantity(self, client):
        """Test that a zero quantity fails validation."""
        response = client.post("/api/restocking/orders", json={
            "warehouse": "Tokyo",
            "items": [{"sku": "WDG-001", "quantity": 0}]
        })
        assert response.status_code == 422
