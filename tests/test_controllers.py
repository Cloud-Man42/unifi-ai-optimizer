"""Tests for multi-controller registry and controller-scoped endpoints."""

from app.config import Settings
from app.controllers import ControllerStore
from app.models import ControllerCreateRequest, ControllerUpdateRequest


def controller_payload(name: str = "Branch WLC") -> dict:
    return {
        "name": name,
        "base_url": "https://branch-controller:8443",
        "username": "admin",
        "password": "secret",
        "site": "default",
        "verify_ssl": False,
        "mock_mode": True,
        "enabled": True,
    }


def test_controller_store_lists_default_controller(tmp_path):
    settings = Settings(CONTROLLER_STORE_PATH=tmp_path / "controllers.json")
    store = ControllerStore(settings)

    controllers = store.list_controllers()

    assert len(controllers) == 1
    assert controllers[0].id == "default"
    assert controllers[0].base_url == settings.unifi_base_url


def test_controller_store_adds_controller_without_exposing_password(tmp_path):
    settings = Settings(CONTROLLER_STORE_PATH=tmp_path / "controllers.json")
    store = ControllerStore(settings)

    created = store.add_controller(ControllerCreateRequest(**controller_payload()))

    assert created.name == "Branch WLC"
    assert not hasattr(created, "password")
    stored_settings = store.settings_for(created.id)
    assert stored_settings.unifi_password == "secret"


def test_list_controllers_includes_default_and_stored_controller(client):
    created = client.post("/controllers", json=controller_payload()).json()

    response = client.get("/controllers")

    assert response.status_code == 200
    data = response.json()
    assert [controller["id"] for controller in data] == ["default", created["id"]]
    assert "password" not in data[1]


def test_add_controller_rejects_duplicate_name(client):
    payload = controller_payload()
    assert client.post("/controllers", json=payload).status_code == 201

    response = client.post("/controllers", json=payload)

    assert response.status_code == 409


def test_add_controller_requires_credentials(client):
    payload = controller_payload()
    payload["password"] = ""

    response = client.post("/controllers", json=payload)

    assert response.status_code == 422


def test_update_controller_changes_public_fields_without_exposing_password(client):
    controller = client.post("/controllers", json=controller_payload()).json()

    response = client.put(
        f"/controllers/{controller['id']}",
        json={
            **controller_payload("Updated WLC"),
            "base_url": "https://updated-controller:8443",
            "username": "new-admin",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Updated WLC"
    assert data["base_url"] == "https://updated-controller:8443"
    assert "password" not in data


def test_update_controller_keeps_existing_password_when_omitted(tmp_path):
    settings = Settings(CONTROLLER_STORE_PATH=tmp_path / "controllers.json")
    store = ControllerStore(settings)
    created = store.add_controller(ControllerCreateRequest(**controller_payload()))

    updated = store.update_controller(
        created.id,
        ControllerUpdateRequest(
            **{
                key: value
                for key, value in controller_payload("Updated WLC").items()
                if key != "password"
            }
        ),
    )

    assert updated.name == "Updated WLC"
    assert store.settings_for(created.id).unifi_password == "secret"


def test_update_controller_rejects_duplicate_name(client):
    first = client.post("/controllers", json=controller_payload("First WLC")).json()
    client.post("/controllers", json=controller_payload("Second WLC"))

    response = client.put(
        f"/controllers/{first['id']}",
        json=controller_payload("Second WLC"),
    )

    assert response.status_code == 409


def test_update_default_controller_is_rejected(client):
    response = client.put("/controllers/default", json=controller_payload("Default Updated"))

    assert response.status_code == 400


def test_delete_controller_removes_it_from_registry(client):
    controller = client.post("/controllers", json=controller_payload()).json()

    response = client.delete(f"/controllers/{controller['id']}")

    assert response.status_code == 204
    controllers = client.get("/controllers").json()
    assert [item["id"] for item in controllers] == ["default"]


def test_delete_default_controller_is_rejected(client):
    response = client.delete("/controllers/default")

    assert response.status_code == 400


def test_delete_unknown_controller_returns_404(client):
    response = client.delete("/controllers/missing")

    assert response.status_code == 404


def test_controller_scoped_mock_inventory_and_health(client):
    controller = client.post("/controllers", json=controller_payload()).json()

    health = client.get(f"/controllers/{controller['id']}/health")
    aps = client.get(f"/controllers/{controller['id']}/inventory/aps")
    clients = client.get(f"/controllers/{controller['id']}/inventory/clients")

    assert health.status_code == 200
    assert health.json()["health"]["mock_mode"] is True
    assert aps.status_code == 200
    assert aps.json()["source"] == "mock"
    assert aps.json()["count"] >= 1
    assert clients.status_code == 200
    assert clients.json()["count"] >= 1


def test_controller_scoped_analyze(client):
    controller = client.post("/controllers", json=controller_payload()).json()

    response = client.get(f"/controllers/{controller['id']}/optimizer/analyze")

    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "mock"
    assert len(data["recommendations"]) >= 1


def test_controller_scoped_unknown_controller_returns_404(client):
    response = client.get("/controllers/missing/inventory/aps")

    assert response.status_code == 404


def test_analyze_all_includes_all_enabled_controllers(client):
    created = client.post("/controllers", json=controller_payload()).json()

    response = client.get("/optimizer/analyze-all")

    assert response.status_code == 200
    data = response.json()
    assert "default" in data["controllers"]
    assert created["id"] in data["controllers"]
    assert data["errors"] == {}
