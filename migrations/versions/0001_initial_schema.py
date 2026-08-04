"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-08-03 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=50), nullable=False),
        sa.Column("location", sa.String(length=120), nullable=False, server_default=sa.text("''")),
        sa.Column("organization_affiliation", sa.String(length=255), nullable=False, server_default=sa.text("''")),
        sa.Column("active_state", sa.String(length=30), nullable=False, server_default=sa.text("'active'")),
        sa.Column("verification_status", sa.String(length=30), nullable=False, server_default=sa.text("'unverified'")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=False)

    op.create_table(
        "professional_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("career_field", sa.String(length=120), nullable=False),
        sa.Column("employer_or_affiliation", sa.String(length=255), nullable=False, server_default=sa.text("''")),
        sa.Column("alma_mater", sa.String(length=255), nullable=False, server_default=sa.text("''")),
        sa.Column("preferred_audience", sa.String(length=255), nullable=False, server_default=sa.text("''")),
        sa.Column("service_conditions", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("bio", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("location", sa.String(length=120), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint("user_id", name="uq_professional_profiles_user_id"),
    )

    op.create_table(
        "organization_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("organization_name", sa.String(length=255), nullable=False),
        sa.Column("account_type", sa.String(length=80), nullable=False),
        sa.Column("location", sa.String(length=120), nullable=False, server_default=sa.text("''")),
        sa.Column("student_age_range", sa.String(length=80), nullable=False, server_default=sa.text("''")),
        sa.Column("contact_person", sa.String(length=120), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint("user_id", name="uq_organization_profiles_user_id"),
    )

    op.create_table(
        "verification_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("provider_name", sa.String(length=80), nullable=False),
        sa.Column("reference_token", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
    )
    op.create_index(op.f("ix_verification_records_user_id"), "verification_records", ["user_id"], unique=False)

    op.create_table(
        "service_offerings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("professional_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("availability_notes", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("category", sa.String(length=120), nullable=False),
        sa.Column("mode", sa.String(length=50), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("price_type", sa.String(length=30), nullable=False, server_default=sa.text("'free'")),
        sa.Column("price_amount", sa.Numeric(10, 2), nullable=True),
        sa.Column("prerequisites", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["professional_id"], ["professional_profiles.id"]),
    )
    op.create_index(op.f("ix_service_offerings_professional_id"), "service_offerings", ["professional_id"], unique=False)

    op.create_table(
        "session_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("requester_id", sa.Integer(), nullable=False),
        sa.Column("service_id", sa.Integer(), nullable=False),
        sa.Column("proposed_times", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("audience_description", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("student_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("meeting_link", sa.String(length=500), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["requester_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["service_id"], ["service_offerings.id"]),
    )
    op.create_index(op.f("ix_session_requests_requester_id"), "session_requests", ["requester_id"], unique=False)
    op.create_index(op.f("ix_session_requests_service_id"), "session_requests", ["service_id"], unique=False)

    op.create_table(
        "reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reporter_id", sa.Integer(), nullable=False),
        sa.Column("reported_user_id", sa.Integer(), nullable=False),
        sa.Column("session_request_id", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default=sa.text("'open'")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["reported_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["reporter_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["session_request_id"], ["session_requests.id"]),
    )
    op.create_index(op.f("ix_reports_reported_user_id"), "reports", ["reported_user_id"], unique=False)
    op.create_index(op.f("ix_reports_reporter_id"), "reports", ["reporter_id"], unique=False)
    op.create_index(op.f("ix_reports_session_request_id"), "reports", ["session_request_id"], unique=False)

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=120), nullable=False),
        sa.Column("target_type", sa.String(length=80), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=True),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"]),
    )
    op.create_index(op.f("ix_audit_logs_actor_id"), "audit_logs", ["actor_id"], unique=False)


def downgrade():
    op.drop_index(op.f("ix_audit_logs_actor_id"), table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index(op.f("ix_reports_session_request_id"), table_name="reports")
    op.drop_index(op.f("ix_reports_reporter_id"), table_name="reports")
    op.drop_index(op.f("ix_reports_reported_user_id"), table_name="reports")
    op.drop_table("reports")
    op.drop_index(op.f("ix_session_requests_service_id"), table_name="session_requests")
    op.drop_index(op.f("ix_session_requests_requester_id"), table_name="session_requests")
    op.drop_table("session_requests")
    op.drop_index(op.f("ix_service_offerings_professional_id"), table_name="service_offerings")
    op.drop_table("service_offerings")
    op.drop_index(op.f("ix_verification_records_user_id"), table_name="verification_records")
    op.drop_table("verification_records")
    op.drop_table("organization_profiles")
    op.drop_table("professional_profiles")
    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")