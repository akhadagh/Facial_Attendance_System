def test_home_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"KTU Facial Recognition Attendance" in response.data


def test_health_reports_database_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"app": "ok", "database": "ok"}


def test_health_reports_unreachable_database(app, monkeypatch):
    from app.extensions import db

    def broken(*args, **kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(db.session, "execute", broken)
    response = app.test_client().get("/health")
    assert response.status_code == 503
    assert response.get_json()["database"] == "unreachable"


def test_security_headers_present(client):
    headers = client.get("/").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in headers["Content-Security-Policy"]


def test_private_instance_folders_created(app):
    from pathlib import Path

    for sub in ("face_data", "models", "logs", "backups"):
        assert (Path(app.instance_path) / sub).is_dir()
