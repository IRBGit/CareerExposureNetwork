from Python.extensions import db
from Python.models import ProfessionalProfile, ServiceOffering, User

from conftest import register


def make_service(email, verified=True, active_state="active"):
    user = User(
        name=email.split("@")[0],
        email=email,
        password_hash="x",
        role="professional",
        verification_status="verified" if verified else "pending",
        active_state=active_state,
    )
    db.session.add(user)
    db.session.flush()
    profile = ProfessionalProfile(user_id=user.id, career_field="Software", location="Chicago")
    db.session.add(profile)
    db.session.flush()
    db.session.add(
        ServiceOffering(
            professional_id=profile.id,
            title=f"Mock Interview with {user.name}",
            category="technology",
            mode="virtual",
            duration_minutes=30,
        )
    )
    db.session.commit()


def test_without_an_id_document_the_account_stays_pending(client, app):
    register(client)
    assert User.query.filter_by(email="pat@example.com").one().verification_status == "pending"


def test_with_an_id_document_the_mock_provider_verifies(client, app):
    register(client, with_id=True)
    assert User.query.filter_by(email="pat@example.com").one().verification_status == "verified"


def test_search_only_shows_verified_active_professionals(client, app):
    make_service("verified@example.com")
    make_service("pending@example.com", verified=False)
    make_service("suspended@example.com", active_state="suspended")

    response = client.get("/api/search")
    assert response.status_code == 200
    names = [r["professional_name"] for r in response.get_json()["results"]]
    assert names == ["verified"]


def test_search_filters_by_service_type(client, app):
    make_service("verified@example.com")
    response = client.get("/api/search?service_type=guest_lecture")
    assert response.get_json()["results"] == []


def test_admin_dashboard_is_blocked_for_regular_users(client):
    register(client)
    response = client.get("/admin")
    assert response.status_code == 403


def test_admin_dashboard_needs_a_login(client):
    response = client.get("/admin")
    assert response.status_code in (302, 401)
