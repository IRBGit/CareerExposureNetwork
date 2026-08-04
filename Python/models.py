from datetime import datetime

from flask_login import UserMixin

from Python.extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(50), nullable=False)
    location = db.Column(db.String(120), default="", nullable=False)
    organization_affiliation = db.Column(db.String(255), default="", nullable=False)
    active_state = db.Column(db.String(30), default="active", nullable=False)
    verification_status = db.Column(db.String(30), default="unverified", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class VerificationRecord(db.Model):
    __tablename__ = "verification_records"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    provider_name = db.Column(db.String(80), nullable=False)
    reference_token = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="pending")
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    notes = db.Column(db.Text, default="", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class OrganizationProfile(db.Model):
    __tablename__ = "organization_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    organization_name = db.Column(db.String(255), nullable=False)
    account_type = db.Column(db.String(80), nullable=False)
    location = db.Column(db.String(120), default="", nullable=False)
    student_age_range = db.Column(db.String(80), default="", nullable=False)
    contact_person = db.Column(db.String(120), default="", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class ProfessionalProfile(db.Model):
    __tablename__ = "professional_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    career_field = db.Column(db.String(120), nullable=False)
    employer_or_affiliation = db.Column(db.String(255), default="", nullable=False)
    alma_mater = db.Column(db.String(255), default="", nullable=False)
    preferred_audience = db.Column(db.String(255), default="", nullable=False)
    service_conditions = db.Column(db.Text, default="", nullable=False)
    bio = db.Column(db.Text, default="", nullable=False)
    location = db.Column(db.String(120), default="", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class ServiceOffering(db.Model):
    __tablename__ = "service_offerings"

    id = db.Column(db.Integer, primary_key=True)
    professional_id = db.Column(db.Integer, db.ForeignKey("professional_profiles.id"), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default="", nullable=False)
    availability_notes = db.Column(db.Text, default="", nullable=False)
    category = db.Column(db.String(120), nullable=False)
    mode = db.Column(db.String(50), nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False)
    price_type = db.Column(db.String(30), nullable=False, default="free")
    price_amount = db.Column(db.Numeric(10, 2), nullable=True)
    prerequisites = db.Column(db.Text, default="", nullable=False)
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class SessionRequest(db.Model):
    __tablename__ = "session_requests"

    id = db.Column(db.Integer, primary_key=True)
    requester_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    service_id = db.Column(db.Integer, db.ForeignKey("service_offerings.id"), nullable=False, index=True)
    proposed_times = db.Column(db.Text, default="", nullable=False)
    audience_description = db.Column(db.Text, default="", nullable=False)
    student_count = db.Column(db.Integer, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="pending")
    meeting_link = db.Column(db.String(500), default="", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class Report(db.Model):
    __tablename__ = "reports"

    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    reported_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    session_request_id = db.Column(db.Integer, db.ForeignKey("session_requests.id"), nullable=True, index=True)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="open")
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    action = db.Column(db.String(120), nullable=False)
    target_type = db.Column(db.String(80), nullable=False)
    target_id = db.Column(db.Integer, nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
