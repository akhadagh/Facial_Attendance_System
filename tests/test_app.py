def test_home_page_sends_visitors_to_login(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    page = client.get("/login")
    assert page.status_code == 200
    assert b"KTU Attend" in page.data


def test_health_reports_database_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"app": "ok", "database": "ok", "schema": "current"}


def test_health_reports_a_database_behind_the_code(app, client, monkeypatch):
    from app import schema

    monkeypatch.setattr(schema, "is_current", lambda: False)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.get_json()["schema"] == "behind"


def test_health_reports_unreachable_database(app, monkeypatch):
    from app.extensions import db

    def broken(*args, **kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(db.session, "execute", broken)
    response = app.test_client().get("/health")
    assert response.status_code == 503
    assert response.get_json()["database"] == "unreachable"


def test_security_headers_present(client):
    headers = client.get("/login").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    csp = headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp and "base-uri 'self'" in csp
    assert "form-action 'self'" in csp and "object-src 'none'" in csp


def test_private_instance_folders_created(app):
    from pathlib import Path

    for sub in ("face_data", "models", "logs", "backups"):
        assert (Path(app.instance_path) / sub).is_dir()


def test_tests_never_use_the_real_instance_folder(app):
    from pathlib import Path

    from app import PROJECT_ROOT

    assert Path(app.instance_path) != PROJECT_ROOT / "instance"
    assert "ktu-test-instance-" in app.instance_path


def test_authenticated_html_pages_are_not_cached(client):
    from tests.test_auth import login, make_user

    make_user("cache-admin@ktu.edu.gh", name="Ama Admin")
    login(client, "cache-admin@ktu.edu.gh")
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert response.headers["Cache-Control"] == "no-store"


def test_oversized_upload_is_refused_before_the_view(client):
    response = client.post("/login", data=b"x" * (2 * 1024 * 1024 + 1),
                           content_type="application/octet-stream")
    assert response.status_code == 413


def test_waitress_uses_more_threads_and_caps_request_body():
    import ast
    from pathlib import Path

    run_py = Path(__file__).resolve().parents[1] / "run.py"
    tree = ast.parse(run_py.read_text())
    serve_calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "serve"
    ]
    assert len(serve_calls) == 1
    settings = {keyword.arg: ast.unparse(keyword.value) for keyword in serve_calls[0].keywords}
    assert settings["threads"] == "16"
    assert settings["max_request_body_size"].replace(" ", "") == "2*1024*1024"
