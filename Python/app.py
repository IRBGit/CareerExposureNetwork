import os
from datetime import datetime
from functools import wraps

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import or_

from Python.db_manager import init_extensions
from Python.extensions import db, login_manager
from Python.models import (
    AuditLog,
    OrganizationProfile,
    ProfessionalProfile,
    Report,
    ServiceOffering,
    SessionRequest,
    User,
    VerificationRecord,
)
from Python.notifications import send_notification
from Python.verification import get_verification_provider

password_hasher = PasswordHasher()

VALID_ROLES = {"professional", "organization", "parent", "admin"}

DEMO_SERVICE_SLUG_TO_TITLE = {
    "career_qa": "Virtual Career Q&A",
    "mock_interview": "Mock Interview",
}

SERVICE_TYPE_SEARCH_TERMS = {
    "guest_lecture": ["guest lecture", "lecture"],
    "career_qa": ["career q&a", "career qa", "q&a"],
    "mock_interview": ["mock interview", "interview"],
    "day_in_life": ["day in the life", "day-in-the-life", "day in life"],
}

AUDIENCE_SEARCH_TERMS = {
    "elementary": ["elementary"],
    "middle": ["middle"],
    "high": ["high school", "high"],
    "college": ["college", "university"],
}


def create_app():
    app = Flask(__name__)
    init_extensions(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    register_routes(app)
    register_service_and_session_routes(app)
    register_search_routes(app)
    register_report_routes(app)
    register_admin_routes(app)
    register_cli_commands(app)
    return app


def log_audit_event(actor_id, action, target_type, target_id=None):
    """Record a safety-relevant event. Caller is responsible for db.session.commit()."""
    db.session.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            timestamp=datetime.utcnow(),
        )
    )


def is_user_verified(user):
    """Per the brief: users cannot request or offer student-facing services until verified."""
    return user.verification_status == "verified"


def get_int(data, key):
    """Safely pull an int out of either a JSON dict or a form MultiDict."""
    try:
        return int(data.get(key))
    except (TypeError, ValueError):
        return None


def build_service_search_query(filters):
    query = (
        db.session.query(ServiceOffering, ProfessionalProfile, User)
        .join(ProfessionalProfile, ServiceOffering.professional_id == ProfessionalProfile.id)
        .join(User, ProfessionalProfile.user_id == User.id)
        .filter(ServiceOffering.active.is_(True))
        .filter(User.verification_status == "verified")
        .filter(User.active_state == "active")
    )

    category = filters.get("category", "").strip()
    location = filters.get("location", "").strip()
    mode = (filters.get("mode") or filters.get("delivery_mode") or "").strip()
    price_type = filters.get("price_type", "").strip()
    alma_mater = filters.get("alma_mater", "").strip()
    service_type = filters.get("service_type", "").strip()
    audience = (filters.get("audience") or filters.get("audience_age") or "").strip()

    if category:
        query = query.filter(ServiceOffering.category.ilike(f"%{category}%"))
    if location:
        query = query.filter(ProfessionalProfile.location.ilike(f"%{location}%"))
    if mode:
        query = query.filter(ServiceOffering.mode.ilike(f"%{mode}%"))
    if price_type:
        query = query.filter(ServiceOffering.price_type.ilike(f"%{price_type}%"))
    if alma_mater:
        query = query.filter(ProfessionalProfile.alma_mater.ilike(f"%{alma_mater}%"))
    if service_type:
        terms = SERVICE_TYPE_SEARCH_TERMS.get(service_type, [service_type.replace("_", " ")])
        query = query.filter(or_(*[ServiceOffering.title.ilike(f"%{term}%") for term in terms]))
    if audience:
        terms = AUDIENCE_SEARCH_TERMS.get(audience, [audience])
        query = query.filter(or_(*[ProfessionalProfile.preferred_audience.ilike(f"%{term}%") for term in terms]))

    return query


def service_result_payload(service, professional, user):
    return {
        "service_id": service.id,
        "title": service.title,
        "description": service.description,
        "availability_notes": service.availability_notes,
        "category": service.category,
        "mode": service.mode,
        "duration_minutes": service.duration_minutes,
        "price_type": service.price_type,
        "professional_name": user.name,
        "professional_location": professional.location,
        "alma_mater": professional.alma_mater,
        "employer_or_affiliation": professional.employer_or_affiliation,
        "preferred_audience": professional.preferred_audience,
    }


def service_options_for_request_form():
    return (
        db.session.query(ServiceOffering, ProfessionalProfile, User)
        .join(ProfessionalProfile, ServiceOffering.professional_id == ProfessionalProfile.id)
        .join(User, ProfessionalProfile.user_id == User.id)
        .filter(ServiceOffering.active.is_(True))
        .filter(User.verification_status == "verified")
        .filter(User.active_state == "active")
        .order_by(ServiceOffering.title.asc())
        .all()
    )


def create_service_listing(professional_profile, data):
    title = (data.get("title") or "").strip()
    category = (data.get("category") or "").strip()
    mode = (data.get("mode") or "").strip()
    try:
        duration_minutes = int(data.get("duration_minutes"))
    except (TypeError, ValueError):
        duration_minutes = None

    if not title or not category or not mode or not duration_minutes:
        return None, "title, category, mode, and duration_minutes are required."

    service = ServiceOffering(
        professional_id=professional_profile.id,
        title=title,
        description=(data.get("description") or "").strip(),
        availability_notes=(data.get("availability_notes") or "").strip(),
        category=category,
        mode=mode,
        duration_minutes=duration_minutes,
        price_type=(data.get("price_type") or "free").strip(),
        price_amount=data.get("price_amount") or None,
        prerequisites=(data.get("prerequisites") or "").strip(),
    )
    db.session.add(service)
    db.session.flush()
    return service, None


def admin_required(view):
    """Restrict a route to logged-in users with the 'admin' role.

    Note: there is no public way to become an admin -- register.html's role
    dropdown only offers professional/organization/parent, and the backend
    rejects any other value at registration. Admin accounts must be created
    with the `flask create-admin` CLI command (see register_cli_commands).
    """

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != "admin":
            return jsonify({"error": "Admin access required."}), 403
        return view(*args, **kwargs)

    return wrapped


def register_routes(app):

    @app.route("/")
    def home():
        return render_template("home.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            role = request.form.get("role", "")
            id_document = request.files.get("id_document")
            admin_code = request.form.get("admin_code", "").strip()

            if not name or not email or not password or role not in VALID_ROLES:
                flash("Please fill out all required fields.", "error")
                return render_template("register.html"), 400

            if User.query.filter_by(email=email).first():
                flash("An account with that email already exists.", "error")
                return render_template("register.html"), 400

            if role == "admin":
                expected_admin_code = os.environ.get("ADMIN_REGISTRATION_CODE", "").strip()
                if not expected_admin_code or admin_code != expected_admin_code:
                    flash("Admin registration code is invalid.", "error")
                    return render_template("register.html"), 403

            user = User(
                name=name,
                email=email,
                password_hash=password_hasher.hash(password),
                role=role,
            )
            db.session.add(user)
            db.session.flush()  # assigns user.id so we can reference it below

            if role == "professional":
                db.session.add(ProfessionalProfile(user_id=user.id, career_field=""))
            elif role in ("organization", "parent"):
                db.session.add(
                    OrganizationProfile(
                        user_id=user.id,
                        organization_name=name,
                        account_type=role,
                    )
                )

            if role != "admin":
                provider = get_verification_provider()
                result = provider.submit(
                    user_id=user.id,
                    document_uploaded=bool(id_document and id_document.filename),
                )
                db.session.add(
                    VerificationRecord(
                        user_id=user.id,
                        provider_name=provider.__class__.__name__,
                        reference_token=result.reference_token,
                        status=result.status,
                        notes=result.notes,
                    )
                )
            else:
                user.verification_status = "verified"

            log_audit_event(user.id, "user_registered", "user", user.id)
            db.session.commit()

            flash("Account created. You can now log in.", "success")
            return redirect(url_for("login"))

        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")

            user = User.query.filter_by(email=email).first()

            if user is None:
                flash("Invalid email or password.", "error")
                return render_template("login.html"), 401

            if user.active_state == "suspended":
                flash("This account has been suspended. Contact an administrator.", "error")
                return render_template("login.html"), 403

            try:
                password_hasher.verify(user.password_hash, password)
            except VerifyMismatchError:
                flash("Invalid email or password.", "error")
                return render_template("login.html"), 401

            login_user(user)
            log_audit_event(user.id, "user_logged_in", "user", user.id)
            db.session.commit()

            return redirect(url_for("profile"))

        return render_template("login.html")

    @app.route("/logout")
    @login_required
    def logout():
        log_audit_event(current_user.id, "user_logged_out", "user", current_user.id)
        db.session.commit()
        logout_user()
        return redirect(url_for("home"))

    @app.route("/profile")
    @login_required
    def profile():
        if current_user.role == "admin":
            return redirect(url_for("admin_dashboard"))

        professional_profile = None
        organization_profile = None
        services = []
        incoming_requests = []
        submitted_requests = []

        if current_user.role == "professional":
            professional_profile = ProfessionalProfile.query.filter_by(user_id=current_user.id).first()
            if professional_profile is not None:
                services = (
                    ServiceOffering.query.filter_by(professional_id=professional_profile.id)
                    .order_by(ServiceOffering.created_at.desc())
                    .all()
                )
                incoming_requests = (
                    SessionRequest.query.join(ServiceOffering)
                    .filter(ServiceOffering.professional_id == professional_profile.id)
                    .order_by(SessionRequest.created_at.desc())
                    .all()
                )
        else:
            organization_profile = OrganizationProfile.query.filter_by(user_id=current_user.id).first()
            submitted_requests = (
                SessionRequest.query.filter_by(requester_id=current_user.id)
                .order_by(SessionRequest.created_at.desc())
                .all()
            )

        return render_template(
            "profile.html",
            professional_profile=professional_profile,
            organization_profile=organization_profile,
            services=services,
            incoming_requests=incoming_requests,
            submitted_requests=submitted_requests,
        )

    @app.route("/profile/update", methods=["POST"])
    @login_required
    def update_profile():
        current_user.location = request.form.get("location", "").strip()
        current_user.organization_affiliation = request.form.get("organization_affiliation", "").strip()

        if current_user.role == "professional":
            professional_profile = ProfessionalProfile.query.filter_by(user_id=current_user.id).first()
            if professional_profile is None:
                flash("Professional profile not found.", "error")
                return redirect(url_for("profile"))

            professional_profile.career_field = request.form.get("career_field", "").strip()
            professional_profile.employer_or_affiliation = request.form.get("employer_or_affiliation", "").strip()
            professional_profile.alma_mater = request.form.get("alma_mater", "").strip()
            professional_profile.preferred_audience = request.form.get("preferred_audience", "").strip()
            professional_profile.service_conditions = request.form.get("service_conditions", "").strip()
            professional_profile.bio = request.form.get("bio", "").strip()
        elif current_user.role in ("organization", "parent"):
            organization_profile = OrganizationProfile.query.filter_by(user_id=current_user.id).first()
            if organization_profile is None:
                flash("Organization profile not found.", "error")
                return redirect(url_for("profile"))

            organization_profile.organization_name = request.form.get("organization_name", "").strip() or organization_profile.organization_name
            organization_profile.account_type = current_user.role
            organization_profile.location = request.form.get("organization_location", "").strip()
            organization_profile.student_age_range = request.form.get("student_age_range", "").strip()
            organization_profile.contact_person = request.form.get("contact_person", "").strip()

        db.session.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("profile"))

    @app.route("/search")
    def search():
        filters = {
            "category": request.args.get("category", ""),
            "location": request.args.get("location", ""),
            "mode": request.args.get("mode", request.args.get("delivery_mode", "")),
            "price_type": request.args.get("price_type", ""),
            "alma_mater": request.args.get("alma_mater", ""),
            "service_type": request.args.get("service_type", ""),
            "audience": request.args.get("audience", request.args.get("audience_age", "")),
        }

        results = [
            service_result_payload(service, professional, user)
            for service, professional, user in build_service_search_query(filters).all()
        ]

        return render_template("search.html", filters=filters, results=results)

    @app.route("/request-session", methods=["GET", "POST"])
    @login_required
    def request_session():
        if request.method == "POST":
            if current_user.role not in ("organization", "parent"):
                flash("Only school, parent, or organization accounts can request sessions.", "error")
                return render_template("request_session.html"), 403

            # "Users cannot request or offer student-facing services until marked verified."
            if not is_user_verified(current_user):
                flash("Your account must be verified before requesting a session.", "error")
                return render_template("request_session.html"), 403

            service_id = get_int(request.form, "service_id")
            service = db.session.get(ServiceOffering, service_id) if service_id else None

            if service is None:
                service_slug = request.form.get("service", "")
                service_title = DEMO_SERVICE_SLUG_TO_TITLE.get(service_slug)
                service = (
                    ServiceOffering.query.filter_by(title=service_title).first()
                    if service_title
                    else None
                )

            if service is None:
                flash("Selected service is not available right now.", "error")
                return render_template("request_session.html"), 400

            owner = (
                User.query.join(ProfessionalProfile, ProfessionalProfile.user_id == User.id)
                .filter(ProfessionalProfile.id == service.professional_id)
                .first()
            )

            proposed_date = request.form.get("proposed_date", "").strip()
            proposed_time = request.form.get("proposed_time", "").strip()
            audience_description = request.form.get("audience_description", "").strip()
            student_count = get_int(request.form, "student_count")
            meeting_link = request.form.get("meeting_link", "").strip()
            message = request.form.get("message", "").strip()
            combined_description = audience_description
            if message:
                combined_description = (
                    f"{audience_description}\n\n{message}" if audience_description else message
                )

            session_request = SessionRequest(
                requester_id=current_user.id,
                service_id=service.id,
                proposed_times=f"{proposed_date} {proposed_time}".strip(),
                audience_description=combined_description,
                student_count=student_count,
                meeting_link=meeting_link,
                status="pending",
            )
            db.session.add(session_request)
            db.session.flush()

            log_audit_event(
                current_user.id,
                "session_request_created",
                "session_request",
                session_request.id,
            )
            if owner is not None:
                send_notification(owner.email, "new_request", name=owner.name, service_title=service.title)
            db.session.commit()

            return render_template("request_confirmation.html")

        return render_template(
            "request_session.html",
            available_services=service_options_for_request_form(),
            selected_service_id=get_int(request.args, "service_id"),
        )


def register_service_and_session_routes(app):
    """
    JSON API endpoints for service listings and session-request state
    transitions. There's no dedicated page in templates/ for these yet --
    that's frontend work for later. These routes work today via curl/Postman
    (or a fetch() call once a page exists) without needing any HTML.
    """

    @app.route("/api/services", methods=["GET", "POST"])
    @login_required
    def api_services():
        if request.method == "POST":
            if current_user.role != "professional":
                return jsonify({"error": "Only professional accounts can create service listings."}), 403

            if not is_user_verified(current_user):
                return jsonify({"error": "Your account must be verified before offering services."}), 403

            professional_profile = ProfessionalProfile.query.filter_by(user_id=current_user.id).first()
            if professional_profile is None:
                return jsonify({"error": "No professional profile found for this account."}), 400

            data = request.get_json(silent=True) or request.form
            service, error_message = create_service_listing(professional_profile, data)
            if service is None:
                return jsonify({"error": error_message}), 400

            log_audit_event(current_user.id, "service_created", "service_offering", service.id)
            db.session.commit()

            return jsonify({"id": service.id, "title": service.title, "active": service.active}), 201

        # GET -- list the current professional's own service listings.
        professional_profile = ProfessionalProfile.query.filter_by(user_id=current_user.id).first()
        if professional_profile is None:
            return jsonify({"services": []})

        services = ServiceOffering.query.filter_by(professional_id=professional_profile.id).all()
        return jsonify(
            {
                "services": [
                    {
                        "id": s.id,
                        "title": s.title,
                        "category": s.category,
                        "mode": s.mode,
                        "duration_minutes": s.duration_minutes,
                        "price_type": s.price_type,
                        "availability_notes": s.availability_notes,
                        "active": s.active,
                    }
                    for s in services
                ]
            }
        )

    @app.route("/services/new", methods=["POST"])
    @login_required
    def create_service_listing_route():
        if current_user.role != "professional":
            flash("Only professional accounts can create service listings.", "error")
            return redirect(url_for("profile"))

        if not is_user_verified(current_user):
            flash("Your account must be verified before offering services.", "error")
            return redirect(url_for("profile"))

        professional_profile = ProfessionalProfile.query.filter_by(user_id=current_user.id).first()
        if professional_profile is None:
            flash("No professional profile found for this account.", "error")
            return redirect(url_for("profile"))

        service, error_message = create_service_listing(professional_profile, request.form)
        if service is None:
            flash(error_message, "error")
            return redirect(url_for("profile"))

        log_audit_event(current_user.id, "service_created", "service_offering", service.id)
        db.session.commit()
        flash("Service listing created.", "success")
        return redirect(url_for("profile"))

    @app.route("/api/services/<int:service_id>/deactivate", methods=["POST"])
    @login_required
    def api_deactivate_service(service_id):
        service = db.session.get(ServiceOffering, service_id)
        if service is None:
            return jsonify({"error": "Service not found."}), 404

        professional_profile = ProfessionalProfile.query.filter_by(user_id=current_user.id).first()
        if professional_profile is None or service.professional_id != professional_profile.id:
            return jsonify({"error": "You do not own this service listing."}), 403

        service.active = False
        log_audit_event(current_user.id, "service_deactivated", "service_offering", service.id)
        db.session.commit()

        return jsonify({"id": service.id, "active": service.active})

    @app.route("/api/session-requests", methods=["GET"])
    @login_required
    def api_incoming_session_requests():
        """Incoming requests for the current professional's services."""
        professional_profile = ProfessionalProfile.query.filter_by(user_id=current_user.id).first()
        if professional_profile is None:
            return jsonify({"session_requests": []})

        requests_for_me = (
            SessionRequest.query.join(ServiceOffering)
            .filter(ServiceOffering.professional_id == professional_profile.id)
            .all()
        )
        return jsonify(
            {
                "session_requests": [
                    {
                        "id": r.id,
                        "service_id": r.service_id,
                        "requester_id": r.requester_id,
                        "status": r.status,
                        "proposed_times": r.proposed_times,
                        "student_count": r.student_count,
                    }
                    for r in requests_for_me
                ]
            }
        )

    def _transition_session_request(session_request_id, new_status, action_name):
        session_request = db.session.get(SessionRequest, session_request_id)
        if session_request is None:
            return jsonify({"error": "Session request not found."}), 404

        service = db.session.get(ServiceOffering, session_request.service_id)
        professional_profile = ProfessionalProfile.query.filter_by(user_id=current_user.id).first()
        if (
            service is None
            or professional_profile is None
            or service.professional_id != professional_profile.id
        ):
            return jsonify({"error": "You do not have permission to update this request."}), 403

        data = request.get_json(silent=True) or request.form
        meeting_link = (data.get("meeting_link") or "").strip()
        if meeting_link:
            session_request.meeting_link = meeting_link

        session_request.status = new_status
        log_audit_event(current_user.id, action_name, "session_request", session_request.id)
        db.session.commit()

        requester = db.session.get(User, session_request.requester_id)
        if requester is not None:
            template_name = {
                "accepted": "request_accepted",
                "declined": "request_declined",
                "changes_requested": "schedule_updated",
            }.get(new_status)
            if template_name:
                send_notification(requester.email, template_name, name=requester.name, service_title=service.title)

        return jsonify({"id": session_request.id, "status": session_request.status})

    @app.route("/api/session-requests/<int:session_request_id>/accept", methods=["POST"])
    @login_required
    def api_accept_session_request(session_request_id):
        return _transition_session_request(session_request_id, "accepted", "session_request_accepted")

    @app.route("/api/session-requests/<int:session_request_id>/decline", methods=["POST"])
    @login_required
    def api_decline_session_request(session_request_id):
        return _transition_session_request(session_request_id, "declined", "session_request_declined")

    @app.route("/api/session-requests/<int:session_request_id>/request-changes", methods=["POST"])
    @login_required
    def api_request_changes_session_request(session_request_id):
        return _transition_session_request(session_request_id, "changes_requested", "session_request_changes_requested")


def register_search_routes(app):

    @app.route("/api/search", methods=["GET"])
    def api_search():
        results = build_service_search_query(request.args).all()

        return jsonify(
            {
                "results": [
                    service_result_payload(service, professional, user)
                    for service, professional, user in results
                ]
            }
        )


def register_report_routes(app):

    @app.route("/api/reports", methods=["GET", "POST"])
    @login_required
    def api_reports():
        if request.method == "POST":
            data = request.get_json(silent=True) or request.form
            reported_user_id = get_int(data, "reported_user_id")
            session_request_id = get_int(data, "session_request_id")  
            reason = (data.get("reason") or "").strip()

            if not reported_user_id or not reason:
                return jsonify({"error": "reported_user_id and reason are required."}), 400

            reported_user = db.session.get(User, reported_user_id)
            if reported_user is None:
                return jsonify({"error": "Reported user not found."}), 404

            report = Report(
                reporter_id=current_user.id,
                reported_user_id=reported_user_id,
                session_request_id=session_request_id,
                reason=reason,
                status="open",
            )
            db.session.add(report)
            db.session.flush()

            log_audit_event(current_user.id, "report_filed", "report", report.id)
            db.session.commit()

            return jsonify({"id": report.id, "status": report.status}), 201

        # GET -- admins see every report; everyone else sees only reports they filed.
        if current_user.role == "admin":
            reports = Report.query.all()
        else:
            reports = Report.query.filter_by(reporter_id=current_user.id).all()

        return jsonify(
            {
                "reports": [
                    {
                        "id": r.id,
                        "reporter_id": r.reporter_id,
                        "reported_user_id": r.reported_user_id,
                        "session_request_id": r.session_request_id,
                        "reason": r.reason,
                        "status": r.status,
                    }
                    for r in reports
                ]
            }
        )


def register_admin_routes(app):
    """Admin dashboard functions: view users/verifications/reports/services,
    suspend users, review verification, hide listings. All JSON endpoints --
    there's no admin dashboard page in templates/ yet, same situation as
    the service/session-request routes."""

    @app.route("/api/admin/users", methods=["GET"])
    @login_required
    @admin_required
    def api_admin_list_users():
        users = User.query.all()
        return jsonify(
            {
                "users": [
                    {
                        "id": u.id,
                        "name": u.name,
                        "email": u.email,
                        "role": u.role,
                        "verification_status": u.verification_status,
                        "active_state": u.active_state,
                    }
                    for u in users
                ]
            }
        )

    @app.route("/api/admin/users/<int:user_id>/suspend", methods=["POST"])
    @login_required
    @admin_required
    def api_admin_suspend_user(user_id):
        user = db.session.get(User, user_id)
        if user is None:
            return jsonify({"error": "User not found."}), 404

        user.active_state = "suspended"
        log_audit_event(current_user.id, "user_suspended", "user", user.id)
        db.session.commit()

        return jsonify({"id": user.id, "active_state": user.active_state})

    @app.route("/api/admin/users/<int:user_id>/reinstate", methods=["POST"])
    @login_required
    @admin_required
    def api_admin_reinstate_user(user_id):
        user = db.session.get(User, user_id)
        if user is None:
            return jsonify({"error": "User not found."}), 404

        user.active_state = "active"
        log_audit_event(current_user.id, "user_reinstated", "user", user.id)
        db.session.commit()

        return jsonify({"id": user.id, "active_state": user.active_state})

    @app.route("/api/admin/verifications", methods=["GET"])
    @login_required
    @admin_required
    def api_admin_list_verifications():
        status_filter = request.args.get("status")
        query = VerificationRecord.query
        if status_filter:
            query = query.filter_by(status=status_filter)

        return jsonify(
            {
                "verifications": [
                    {
                        "id": r.id,
                        "user_id": r.user_id,
                        "status": r.status,
                        "provider_name": r.provider_name,
                        "created_at": r.created_at.isoformat(),
                    }
                    for r in query.all()
                ]
            }
        )

    def _review_verification(record_id, new_status, action_name):
        record = db.session.get(VerificationRecord, record_id)
        if record is None:
            return jsonify({"error": "Verification record not found."}), 404

        record.status = new_status
        record.reviewed_by = current_user.id
        record.reviewed_at = datetime.utcnow()

        user = db.session.get(User, record.user_id)
        if user is not None:
            user.verification_status = new_status
            send_notification(user.email, "verification_status_changed", name=user.name, status=new_status)

        log_audit_event(current_user.id, action_name, "verification_record", record.id)
        db.session.commit()

        return jsonify({"id": record.id, "status": record.status})

    @app.route("/api/admin/verifications/<int:record_id>/approve", methods=["POST"])
    @login_required
    @admin_required
    def api_admin_approve_verification(record_id):
        return _review_verification(record_id, "verified", "verification_approved")

    @app.route("/api/admin/verifications/<int:record_id>/reject", methods=["POST"])
    @login_required
    @admin_required
    def api_admin_reject_verification(record_id):
        return _review_verification(record_id, "rejected", "verification_rejected")

    @app.route("/api/admin/services/<int:service_id>/hide", methods=["POST"])
    @login_required
    @admin_required
    def api_admin_hide_service(service_id):
        service = db.session.get(ServiceOffering, service_id)
        if service is None:
            return jsonify({"error": "Service not found."}), 404

        service.active = False
        log_audit_event(current_user.id, "service_hidden_by_admin", "service_offering", service.id)
        db.session.commit()

        return jsonify({"id": service.id, "active": service.active})

    @app.route("/api/admin/reports/<int:report_id>/resolve", methods=["POST"])
    @login_required
    @admin_required
    def api_admin_resolve_report(report_id):
        report = db.session.get(Report, report_id)
        if report is None:
            return jsonify({"error": "Report not found."}), 404

        data = request.get_json(silent=True) or request.form
        new_status = (data.get("status") or "resolved").strip()

        report.status = new_status
        log_audit_event(current_user.id, "report_resolved", "report", report.id)
        db.session.commit()

        return jsonify({"id": report.id, "status": report.status})

    @app.route("/admin", methods=["GET"])
    @login_required
    @admin_required
    def admin_dashboard():
        users = User.query.order_by(User.created_at.desc()).all()
        verifications = VerificationRecord.query.order_by(VerificationRecord.created_at.desc()).all()
        reports = Report.query.order_by(Report.created_at.desc()).all()
        services = ServiceOffering.query.order_by(ServiceOffering.created_at.desc()).all()
        audit_logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(50).all()
        return jsonify(
            {
                "users": len(users),
                "verifications": len(verifications),
                "reports": len(reports),
                "services": len(services),
                "audit_logs": [
                    {
                        "action": entry.action,
                        "target_type": entry.target_type,
                        "target_id": entry.target_id,
                        "timestamp": entry.timestamp.isoformat() if entry.timestamp else None,
                    }
                    for entry in audit_logs
                ],
            }
        )


def register_cli_commands(app):
    @app.cli.command("init-db")
    def init_db_command():
        """Create tables directly from models -- temporary until Alembic migrations exist."""
        db.create_all()
        print("Database tables created.")

    @app.cli.command("create-admin")
    def create_admin_command():
        """Create an admin account. Admins can't self-register through /register on purpose."""
        import getpass

        name = input("Admin name: ").strip()
        email = input("Admin email: ").strip().lower()
        password = getpass.getpass("Admin password: ")

        if User.query.filter_by(email=email).first():
            print("A user with that email already exists.")
            return

        admin = User(
            name=name,
            email=email,
            password_hash=password_hasher.hash(password),
            role="admin",
            verification_status="verified",
        )
        db.session.add(admin)
        db.session.commit()
        print(f"Admin account created for {email}.")

    @app.cli.command("seed-demo")
    def seed_demo_command():
        """Seed the two demo ServiceOfferings used by the request-session shim above."""
        professional = ProfessionalProfile.query.first()
        if professional is None:
            print("No ProfessionalProfile found yet -- register a professional account first.")
            return

        for title in DEMO_SERVICE_SLUG_TO_TITLE.values():
            if ServiceOffering.query.filter_by(title=title).first():
                continue
            db.session.add(
                ServiceOffering(
                    professional_id=professional.id,
                    title=title,
                    category="technology",
                    mode="virtual",
                    duration_minutes=30,
                    price_type="free",
                )
            )
        db.session.commit()
        print("Demo service offerings seeded.")


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=os.environ.get("FLASK_DEBUG", "0") == "1")
    
