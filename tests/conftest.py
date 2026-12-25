import os
import sys
import tempfile
from pathlib import Path

import pytest

# Point the app at a throwaway SQLite file before it is imported.
_db_dir = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_db_dir) / 'test.db'}"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["SMTP_HOST"] = "localhost"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from Python.app import app as flask_app  # noqa: E402
from Python.extensions import db  # noqa: E402


@pytest.fixture()
def app():
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with flask_app.app_context():
        db.drop_all()
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def register(client, email="pat@example.com", password="CorrectHorse1!", role="parent", name="Pat Doe", with_id=False):
    data = {"name": name, "email": email, "password": password, "role": role}
    if with_id:
        import io

        data["id_document"] = (io.BytesIO(b"fake id"), "id.png")
    return client.post("/register", data=data, content_type="multipart/form-data")


def login(client, email="pat@example.com", password="CorrectHorse1!"):
    return client.post("/login", data={"email": email, "password": password})
