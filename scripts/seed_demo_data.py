"""Fill the database with demo accounts and service listings.

Run from the project root, after the migrations:

    python -m scripts.seed_demo_data
    python -m scripts.seed_demo_data --reset

Accounts that already exist are left alone, so it is safe to run twice.
--reset first deletes every row in every table, including real accounts, but
keeps the tables. It only works on SQLite.
"""

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

# Python.config reads environment variables when it is imported.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from sqlalchemy import inspect  # noqa: E402

from Python.app import app, password_hasher  # noqa: E402
from Python.extensions import db  # noqa: E402
from Python.models import (  # noqa: E402
    OrganizationProfile,
    ProfessionalProfile,
    ServiceOffering,
    User,
    VerificationRecord,
)
from Python.verification import get_verification_provider  # noqa: E402

DEMO_PASSWORD = "DemoPass123!"

PROFESSIONALS = [
    {
        "name": "Maya Chen",
        "email": "maya.chen@example.com",
        "location": "Chicago, IL",
        "profile": {
            "career_field": "Software Engineering",
            "employer_or_affiliation": "Lakeshore Software",
            "alma_mater": "Illinois State University",
            "preferred_audience": "Middle school, High school",
            "service_conditions": "A teacher or parent must be present for the whole session.",
            "bio": "I build mobile apps and love showing students how an idea becomes something on their phone.",
        },
        "services": [
            {
                "title": "Guest Lecture: How Apps Get Built",
                "description": "A walk through designing, coding and testing an app, with a short live demo.",
                "availability_notes": "Weekday mornings",
                "category": "technology",
                "mode": "virtual",
                "duration_minutes": 45,
                "prerequisites": "At least 15 students.",
            },
            {
                "title": "Mock Interview for Tech Internships",
                "description": "A practice interview followed by specific, friendly feedback.",
                "availability_notes": "Tuesday and Thursday evenings",
                "category": "technology",
                "mode": "virtual",
                "duration_minutes": 30,
                "price_type": "paid",
                "price_amount": 25,
                "prerequisites": "Send a resume two days ahead.",
            },
        ],
    },
    {
        "name": "Andre Williams",
        "email": "andre.williams@example.com",
        "location": "Bloomington, IL",
        "profile": {
            "career_field": "Nursing",
            "employer_or_affiliation": "Prairie Community Hospital",
            "alma_mater": "University of Illinois Chicago",
            "preferred_audience": "Elementary school, Middle school, High school",
            "service_conditions": "No recording, please.",
            "bio": "I am a pediatric nurse with ten years in the emergency department.",
        },
        "services": [
            {
                "title": "Day in the Life of a Pediatric Nurse",
                "description": "What a real shift looks like, from morning handoff to the last patient.",
                "availability_notes": "Fridays",
                "category": "healthcare",
                "mode": "in_person",
                "duration_minutes": 60,
                "prerequisites": "A classroom with a projector.",
            },
            {
                "title": "Career Q&A: Working in Healthcare",
                "description": "Students ask anything about healthcare jobs, training and school.",
                "availability_notes": "Weekday afternoons",
                "category": "healthcare",
                "mode": "virtual",
                "duration_minutes": 30,
            },
        ],
    },
    {
        "name": "Sofia Ramirez",
        "email": "sofia.ramirez@example.com",
        "location": "Houston, TX",
        "profile": {
            "career_field": "Aerospace Engineering",
            "employer_or_affiliation": "Gulf Coast Aerospace",
            "alma_mater": "Texas A&M University",
            "preferred_audience": "High school, College",
            "service_conditions": "Please send student questions a week ahead.",
            "bio": "I design parts for small satellites and mentor first-generation engineering students.",
        },
        "services": [
            {
                "title": "Guest Lecture: Designing Satellites",
                "description": "How engineers design hardware that has to survive launch and space.",
                "availability_notes": "Mondays and Wednesdays",
                "category": "engineering",
                "mode": "hybrid",
                "duration_minutes": 50,
                "prerequisites": "Best for students who have taken algebra.",
            },
        ],
    },
]

REQUESTERS = [
    {
        "name": "Jordan Parker",
        "email": "parent.demo@example.com",
        "role": "parent",
        "location": "Normal, IL",
        "profile": {
            "organization_name": "Jordan Parker",
            "student_age_range": "Middle School",
            "contact_person": "Jordan Parker",
        },
    },
    {
        "name": "Lincoln Middle School",
        "email": "school.demo@example.com",
        "role": "organization",
        "location": "Peoria, IL",
        "profile": {
            "organization_name": "Lincoln Middle School",
            "student_age_range": "Middle School",
            "contact_person": "Taylor Brooks",
        },
    },
]


def delete_all_rows():
    """Empty every app table, children before parents. Caller commits."""
    for table in reversed(db.metadata.sorted_tables):
        db.session.execute(table.delete())
    db.session.expunge_all()


def create_user(account, role, affiliation):
    """Add a verified user, or return None if the email is already taken."""
    if User.query.filter_by(email=account["email"]).first():
        return None

    user = User(
        name=account["name"],
        email=account["email"],
        password_hash=password_hasher.hash(DEMO_PASSWORD),
        role=role,
        location=account["location"],
        organization_affiliation=affiliation,
    )
    db.session.add(user)
    db.session.flush()

    # Verify through the provider, the same way registration does.
    provider = get_verification_provider()
    result = provider.submit(user_id=user.id, document_uploaded=True)
    user.verification_status = result.status
    db.session.add(
        VerificationRecord(
            user_id=user.id,
            provider_name=provider.__class__.__name__,
            reference_token=result.reference_token,
            status=result.status,
            notes=result.notes,
        )
    )
    return user


def seed(reset=False):
    """Create the missing demo accounts and return their emails.

    Needs an app context. Everything happens in one transaction, so a failure
    leaves the database as it was.
    """
    if reset and db.engine.dialect.name != "sqlite":
        raise RuntimeError("--reset only works on SQLite. Check DATABASE_URL in .env.")

    created = []
    try:
        if reset:
            delete_all_rows()

        for account in PROFESSIONALS:
            user = create_user(account, "professional", account["profile"]["employer_or_affiliation"])
            if user is None:
                continue
            profile = ProfessionalProfile(user_id=user.id, location=account["location"], **account["profile"])
            db.session.add(profile)
            db.session.flush()
            for service in account["services"]:
                db.session.add(ServiceOffering(professional_id=profile.id, **service))
            created.append(user.email)

        for account in REQUESTERS:
            role = account["role"]
            affiliation = account["name"] if role == "organization" else ""
            user = create_user(account, role, affiliation)
            if user is None:
                continue
            db.session.add(
                OrganizationProfile(
                    user_id=user.id,
                    account_type=role,
                    location=account["location"],
                    **account["profile"],
                )
            )
            created.append(user.email)

        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return created


def main(argv=None):
    parser = argparse.ArgumentParser(description="Add demo accounts and service listings.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="delete ALL rows in every table first (tables are kept)",
    )
    args = parser.parse_args(argv)

    with app.app_context():
        print(f"Database: {db.engine.url.database} ({db.engine.dialect.name})")
        if not inspect(db.engine).has_table("users"):
            sys.exit("No tables found. Run this first: flask --app Python.app db upgrade")
        try:
            created = seed(reset=args.reset)
        except RuntimeError as error:
            sys.exit(str(error))

    if args.reset:
        print("Deleted all existing rows.")
    if created:
        print(f"Created {len(created)} demo accounts (password: {DEMO_PASSWORD}):")
        for email in created:
            print(f"  {email}")
    else:
        print("All demo accounts already exist. Nothing to do.")


if __name__ == "__main__":
    main()
