from types import SimpleNamespace

import pytest
from sqlalchemy import inspect

from Python.extensions import db
from Python.models import (
    AuditLog,
    OrganizationProfile,
    ProfessionalProfile,
    ServiceOffering,
    User,
    VerificationRecord,
)
from scripts import seed_demo_data
from scripts.seed_demo_data import DEMO_PASSWORD, PROFESSIONALS, REQUESTERS, seed

from conftest import login, register

DEMO_EMAILS = [account["email"] for account in PROFESSIONALS + REQUESTERS]


def row_counts():
    models = (User, VerificationRecord, ProfessionalProfile, OrganizationProfile, ServiceOffering)
    return [model.query.count() for model in models]


def test_seed_creates_the_demo_data(app):
    assert seed() == DEMO_EMAILS
    assert row_counts() == [5, 5, 3, 2, 5]
    assert {user.verification_status for user in User.query} == {"verified"}
    assert sorted(user.role for user in User.query) == [
        "organization",
        "parent",
        "professional",
        "professional",
        "professional",
    ]


def test_seeding_twice_changes_nothing(app):
    seed()
    before = row_counts()
    assert seed() == []
    assert row_counts() == before


def test_seed_without_reset_keeps_other_accounts(client, app):
    register(client)
    seed()
    assert User.query.filter_by(email="pat@example.com").count() == 1


@pytest.mark.parametrize("email", DEMO_EMAILS)
def test_demo_accounts_log_in_with_a_complete_profile(client, app, email):
    seed()
    response = login(client, email=email, password=DEMO_PASSWORD)
    assert response.status_code == 302
    # Incomplete accounts are sent to a setup page instead.
    assert response.location in ("/profile", "/search")


def test_all_demo_services_show_up_in_search(client, app):
    seed()
    results = client.get("/api/search").get_json()["results"]
    assert len(results) == 5


def test_reset_replaces_all_rows_and_keeps_the_tables(client, app):
    register(client)
    seed()
    tables = set(inspect(db.engine).get_table_names())

    assert seed(reset=True) == DEMO_EMAILS

    assert set(inspect(db.engine).get_table_names()) == tables
    assert User.query.filter_by(email="pat@example.com").count() == 0
    assert AuditLog.query.count() == 0
    assert row_counts() == [5, 5, 3, 2, 5]


def test_reset_refuses_a_database_that_is_not_sqlite(app, monkeypatch):
    seed()
    fake_db = SimpleNamespace(engine=SimpleNamespace(dialect=SimpleNamespace(name="postgresql")))
    monkeypatch.setattr(seed_demo_data, "db", fake_db)
    with pytest.raises(RuntimeError):
        seed(reset=True)
    assert User.query.count() == 5
