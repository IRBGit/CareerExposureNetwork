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