from Python.extensions import db
from Python.models import AuditLog, ProfessionalProfile, User

from conftest import login, register


def test_home_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200


def test_register_hashes_password_with_argon2(client, app):
    response = register(client)
    assert response.status_code == 302

    user = User.query.filter_by(email="pat@example.com").one()
    assert user.password_hash != "CorrectHorse1!"
    assert user.password_hash.startswith("$argon2")


def test_register_logs_an_audit_event(client, app):
    register(client)
    user = User.query.filter_by(email="pat@example.com").one()
    assert AuditLog.query.filter_by(actor_id=user.id, action="user_registered").count() == 1


def test_professional_gets_a_profile_and_goes_to_setup(client, app):
    response = register(client, email="pro@example.com", role="professional")
    assert response.status_code == 302
    assert "/professional/setup" in response.headers["Location"]

    user = User.query.filter_by(email="pro@example.com").one()
    assert ProfessionalProfile.query.filter_by(user_id=user.id).count() == 1


def test_duplicate_email_is_rejected(client):
    register(client)
    client.get("/logout")
    response = register(client)
    assert response.status_code == 400


def test_emails_are_case_insensitive(client):
    register(client, email="Pat@Example.com")
    client.get("/logout")
    response = register(client, email="pat@example.com")
    assert response.status_code == 400


def test_admin_signup_needs_the_registration_code(client, monkeypatch):
    monkeypatch.setenv("ADMIN_REGISTRATION_CODE", "letmein")
    response = register(client, email="admin@example.com", role="admin")
    assert response.status_code == 403
    assert User.query.filter_by(email="admin@example.com").first() is None


def test_unknown_role_is_rejected(client):
    response = register(client, role="superuser")
    assert response.status_code == 400


def test_login_with_correct_password(client):
    register(client)
    client.get("/logout")
    response = login(client)
    assert response.status_code == 302


def test_login_with_wrong_password(client):
    register(client)
    client.get("/logout")
    response = login(client, password="wrong-password")
    assert response.status_code == 401


def test_suspended_user_cannot_log_in(client, app):
    register(client)
    client.get("/logout")
    user = User.query.filter_by(email="pat@example.com").one()
    user.active_state = "suspended"
    db.session.commit()

    response = login(client)
    assert response.status_code == 403
