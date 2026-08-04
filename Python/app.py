import os
from datetime import datetime
from functools import wraps

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import Flask, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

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
             
            provider = get_verification_provider()
            result = provider.submit(
                user_id=user.id,
                document_uploaded=bool(id_document and id_document.filename),
            )

            # Save the provider's result directly on the user account.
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

            log_audit_event(
                user.id,
                "user_registered",
                "user",
                user.id,
            )

            db.session.commit()

            # Sign the new user in immediately so they can
            # continue directly to the appropriate setup page.
            login_user(user)

            flash(
                "Account created successfully. Complete your profile below.",
                "success",
            )

            if role == "professional":
                return redirect(
                    url_for("professional_setup")
                )

            if role in ("parent", "organization"):
                return redirect(
                    url_for("requester_setup")
                )

            return redirect(url_for("profile"))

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
                flash(
                    "This account has been suspended. "
                    "Contact an administrator.",
                    "error",
                )
                return render_template("login.html"), 403

            try:
                password_hasher.verify(
                    user.password_hash,
                    password,
                )
            except VerifyMismatchError:
                flash("Invalid email or password.", "error")
                return render_template("login.html"), 401

            verification_record = (
                VerificationRecord.query
                .filter_by(user_id=user.id)
                .order_by(
                    VerificationRecord.created_at.desc()
                )
                .first()
            )

            if (
                verification_record
                and user.verification_status != "verified"
            ):
                provider = get_verification_provider()

                verification_result = provider.check_status(
                    verification_record.reference_token
                )

                verification_record.status = (
                    verification_result.status
                )
                verification_record.notes = (
                    verification_result.notes
                )
                user.verification_status = (
                    verification_result.status
                )

            login_user(user)

            log_audit_event(
                user.id,
                "user_logged_in",
                "user",
                user.id,
            )

            db.session.commit()

            # Incomplete professionals go to professional setup.
            if user.role == "professional":
                professional = ProfessionalProfile.query.filter_by(
                    user_id=user.id
                ).first()

                profile_complete = bool(
                    professional
                    and professional.career_field
                    and professional.location
                )

                has_service = bool(
                    professional
                    and ServiceOffering.query.filter_by(
                        professional_id=professional.id,
                        active=True,
                    ).first()
                )

                if not profile_complete or not has_service:
                    return redirect(
                        url_for("professional_setup")
                    )

                return redirect(url_for("profile"))

            # Incomplete parents and organizations go to requester setup.
            if user.role in ("parent", "organization"):
                requester_profile = OrganizationProfile.query.filter_by(
                    user_id=user.id
                ).first()

                requester_complete = bool(
                    requester_profile
                    and requester_profile.location
                    and requester_profile.student_age_range
                )

                if user.role == "organization":
                    requester_complete = bool(
                        requester_complete
                        and requester_profile.organization_name
                        and requester_profile.contact_person
                    )

                if not requester_complete:
                    return redirect(
                        url_for("requester_setup")
                    )

                return redirect(url_for("search"))

            # Admins and any other valid roles.
            return redirect(url_for("profile"))

        return render_template("login.html")

    def _reset_serializer():
        return URLSafeTimedSerializer(
            current_app.config["SECRET_KEY"],
            salt="password-reset",
        )

    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            user = User.query.filter_by(email=email).first()

            if user is not None:
                token = _reset_serializer().dumps(user.id)
                reset_url = url_for(
                    "reset_password",
                    token=token,
                    _external=True,
                )
                send_notification(
                    user.email,
                    "password_reset",
                    name=user.name,
                    reset_url=reset_url,
                )

            # Same message whether or not the account exists, so this
            # form can't be used to discover registered email addresses.
            flash(
                "If that email has an account, a reset link has been sent.",
                "success",
            )
            return redirect(url_for("login"))

        return render_template("forgot_password.html")

    @app.route("/reset-password/<token>", methods=["GET", "POST"])
    def reset_password(token):
        try:
            user_id = _reset_serializer().loads(token, max_age=3600)  # 1 hour
        except (BadSignature, SignatureExpired):
            flash("The reset link is invalid or has expired.", "error")
            return redirect(url_for("forgot_password"))

        user = db.session.get(User, user_id)
        if user is None:
            flash("The reset link is invalid.", "error")
            return redirect(url_for("forgot_password"))

        if request.method == "POST":
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")

            if not password or password != confirm:
                flash(
                    "Please enter matching passwords.",
                    "error",
                )
                return render_template(
                    "reset_password.html",
                    token=token,
                ), 400

            user.password_hash = password_hasher.hash(password)
            log_audit_event(user.id, "password_reset", "user", user.id)
            db.session.commit()

            flash("Your password has been reset. Please log in.", "success")
            return redirect(url_for("login"))

        return render_template("reset_password.html", token=token)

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
        professional = None
        services = []
        requester_profile = None

        if current_user.role == "professional":
            professional = ProfessionalProfile.query.filter_by(
                user_id=current_user.id
            ).first()

            if professional is not None:
                services = (
                    ServiceOffering.query
                    .filter_by(professional_id=professional.id)
                    .order_by(ServiceOffering.created_at.desc())
                    .all()
                )

        elif current_user.role in ("parent", "organization"):
            requester_profile = OrganizationProfile.query.filter_by(
                user_id=current_user.id
            ).first()

        return render_template(
            "profile.html",
            professional=professional,
            services=services,
            requester_profile=requester_profile,
        )


    @app.route("/professional/setup", methods=["GET", "POST"])
    @login_required
    def professional_setup():
        if current_user.role != "professional":
            flash(
                "Only professional accounts can access this page.",
                "error",
            )
            return redirect(url_for("profile"))

        professional = ProfessionalProfile.query.filter_by(
            user_id=current_user.id
        ).first()

        if professional is None:
            professional = ProfessionalProfile(
                user_id=current_user.id,
                career_field="",
            )
            db.session.add(professional)
            db.session.flush()

        service = (
            ServiceOffering.query
            .filter_by(professional_id=professional.id)
            .order_by(ServiceOffering.id.asc())
            .first()
        )

        if request.method == "POST":
            career_field = request.form.get(
                "career_field", ""
            ).strip()

            employer = request.form.get(
                "employer_or_affiliation", ""
            ).strip()

            alma_mater = request.form.get(
                "alma_mater", ""
            ).strip()

            preferred_audience = request.form.get(
                "preferred_audience", ""
            ).strip()

            location = request.form.get(
                "location", ""
            ).strip()

            bio = request.form.get(
                "bio", ""
            ).strip()

            service_conditions = request.form.get(
                "service_conditions", ""
            ).strip()

            title = request.form.get(
                "title", ""
            ).strip()

            description = request.form.get(
                "description", ""
            ).strip()

            category = request.form.get(
                "category", ""
            ).strip()

            mode = request.form.get(
                "mode", ""
            ).strip()

            duration_text = request.form.get(
                "duration_minutes", ""
            ).strip()

            price_type = request.form.get(
                "price_type", "free"
            ).strip()

            price_text = request.form.get(
                "price_amount", ""
            ).strip()

            prerequisites = request.form.get(
                "prerequisites", ""
            ).strip()

            if (
                not career_field
                or not location
                or not title
                or not category
                or not mode
                or not duration_text
            ):
                flash(
                    "Please complete all required fields.",
                    "error",
                )

                return render_template(
                    "professional_setup.html",
                    professional=professional,
                    service=service,
                ), 400

            try:
                duration_minutes = int(duration_text)

                if duration_minutes <= 0:
                    raise ValueError
            except ValueError:
                flash(
                    "Duration must be a positive whole number.",
                    "error",
                )

                return render_template(
                    "professional_setup.html",
                    professional=professional,
                    service=service,
                ), 400

            price_amount = None

            if price_type == "paid":
                try:
                    price_amount = float(price_text)

                    if price_amount < 0:
                        raise ValueError
                except ValueError:
                    flash(
                        "Enter a valid price for a paid service.",
                        "error",
                    )

                    return render_template(
                        "professional_setup.html",
                        professional=professional,
                        service=service,
                    ), 400

            professional.career_field = career_field
            professional.employer_or_affiliation = employer
            professional.alma_mater = alma_mater
            professional.preferred_audience = preferred_audience
            professional.location = location
            professional.bio = bio
            professional.service_conditions = service_conditions

            current_user.location = location
            current_user.organization_affiliation = employer

            if service is None:
                service = ServiceOffering(
                    professional_id=professional.id,
                    title=title,
                    description=description,
                    category=category,
                    mode=mode,
                    duration_minutes=duration_minutes,
                    price_type=price_type,
                    price_amount=price_amount,
                    prerequisites=prerequisites,
                    active=True,
                )

                db.session.add(service)
                db.session.flush()

                log_audit_event(
                    current_user.id,
                    "service_created",
                    "service_offering",
                    service.id,
                )
            else:
                service.title = title
                service.description = description
                service.category = category
                service.mode = mode
                service.duration_minutes = duration_minutes
                service.price_type = price_type
                service.price_amount = price_amount
                service.prerequisites = prerequisites
                service.active = True

            log_audit_event(
                current_user.id,
                "professional_profile_updated",
                "professional_profile",
                professional.id,
            )

            db.session.commit()

            flash(
                "Your professional profile and service were saved.",
                "success",
            )

            return redirect(url_for("search"))

        return render_template(
            "professional_setup.html",
            professional=professional,
            service=service,
        )


    @app.route("/professional/requests")
    @login_required
    def professional_requests():
        if current_user.role != "professional":
            flash(
                "Only professional accounts can view incoming requests.",
                "error",
            )
            return redirect(url_for("search"))

        professional = ProfessionalProfile.query.filter_by(
            user_id=current_user.id
        ).first()

        if professional is None:
            flash(
                "Complete your professional profile first.",
                "error",
            )
            return redirect(url_for("professional_setup"))

        incoming_requests = (
            db.session.query(
                SessionRequest,
                ServiceOffering,
                User,
                OrganizationProfile,
            )
            .join(
                ServiceOffering,
                SessionRequest.service_id == ServiceOffering.id,
            )
            .join(
                User,
                SessionRequest.requester_id == User.id,
            )
            .outerjoin(
                OrganizationProfile,
                OrganizationProfile.user_id == User.id,
            )
            .filter(
                ServiceOffering.professional_id == professional.id
            )
            .order_by(
                SessionRequest.created_at.desc()
            )
            .all()
        )

        return render_template(
            "professional_requests.html",
            incoming_requests=incoming_requests,
        )


    @app.route("/requester/setup", methods=["GET", "POST"])
    @login_required
    def requester_setup():
        if current_user.role not in ("parent", "organization"):
            flash(
                "Only parent and organization accounts can access this page.",
                "error",
            )
            return redirect(url_for("profile"))

        requester_profile = OrganizationProfile.query.filter_by(
            user_id=current_user.id
        ).first()

        if requester_profile is None:
            requester_profile = OrganizationProfile(
                user_id=current_user.id,
                organization_name=current_user.name,
                account_type=current_user.role,
                contact_person=current_user.name,
            )
            db.session.add(requester_profile)
            db.session.flush()

        if request.method == "POST":
            location = request.form.get(
                "location",
                "",
            ).strip()

            student_age_range = request.form.get(
                "student_age_range",
                "",
            ).strip()

            organization_name = request.form.get(
                "organization_name",
                "",
            ).strip()

            contact_person = request.form.get(
                "contact_person",
                "",
            ).strip()

            if current_user.role == "parent":
                organization_name = current_user.name
                contact_person = current_user.name

            if not location or not student_age_range:
                flash(
                    "Please complete all required fields.",
                    "error",
                )
                return render_template(
                    "requester_setup.html",
                    requester_profile=requester_profile,
                ), 400

            if current_user.role == "organization":
                if not organization_name or not contact_person:
                    flash(
                        "Organization name and contact person are required.",
                        "error",
                    )
                    return render_template(
                        "requester_setup.html",
                        requester_profile=requester_profile,
                    ), 400

            requester_profile.organization_name = organization_name
            requester_profile.account_type = current_user.role
            requester_profile.location = location
            requester_profile.student_age_range = student_age_range
            requester_profile.contact_person = contact_person

            current_user.location = location

            if current_user.role == "organization":
                current_user.organization_affiliation = organization_name
            else:
                current_user.organization_affiliation = ""

            log_audit_event(
                current_user.id,
                "requester_profile_updated",
                "organization_profile",
                requester_profile.id,
            )

            db.session.commit()

            flash(
                "Your account information was saved.",
                "success",
            )

            return redirect(url_for("search"))

        return render_template(
            "requester_setup.html",
            requester_profile=requester_profile,
        )

    @app.route("/my-requests")
    @login_required
    def my_requests():
        if current_user.role not in ("parent", "organization"):
            flash(
                "Only parent and organization accounts can view this page.",
                "error",
            )
            return redirect(url_for("profile"))

        submitted_requests = (
            db.session.query(
                SessionRequest,
                ServiceOffering,
                ProfessionalProfile,
                User,
            )
            .join(
                ServiceOffering,
                SessionRequest.service_id == ServiceOffering.id,
            )
            .join(
                ProfessionalProfile,
                ServiceOffering.professional_id == ProfessionalProfile.id,
            )
            .join(
                User,
                ProfessionalProfile.user_id == User.id,
            )
            .filter(
                SessionRequest.requester_id == current_user.id
            )
            .order_by(
                SessionRequest.created_at.desc()
            )
            .all()
        )

        return render_template(
            "my_requests.html",
            submitted_requests=submitted_requests,
        )

    @app.route("/search")
    def search():
        category = request.args.get("category", "").strip()
        location = request.args.get("location", "").strip()
        mode = request.args.get("delivery_mode", "").strip()
        service_type = request.args.get("service_type", "").strip()
        price_type = request.args.get("price_type", "").strip()
        audience_age = request.args.get("audience_age", "").strip()

        query = (
            db.session.query(
                ServiceOffering,
                ProfessionalProfile,
                User,
            )
            .join(
                ProfessionalProfile,
                ServiceOffering.professional_id == ProfessionalProfile.id,
            )
            .join(
                User,
                ProfessionalProfile.user_id == User.id,
            )
            .filter(ServiceOffering.active.is_(True))
            .filter(User.verification_status == "verified")
            .filter(User.active_state == "active")
        )

        if category:
            query = query.filter(
                ServiceOffering.category.ilike(f"%{category}%")
            )

        if location:
            query = query.filter(
                ProfessionalProfile.location.ilike(f"%{location}%")
            )

        if mode:
            query = query.filter(
                ServiceOffering.mode.ilike(f"%{mode}%")
            )

        if price_type:
            query = query.filter(
                ServiceOffering.price_type.ilike(f"%{price_type}%")
            )

        service_type_names = {
            "guest_lecture": "Guest Lecture",
            "career_qa": "Career Q&A",
            "mock_interview": "Mock Interview",
            "day_in_life": "Day-in-the-Life",
        }

        if service_type:
            service_name = service_type_names.get(
                service_type,
                service_type,
            )

            query = query.filter(
                ServiceOffering.title.ilike(f"%{service_name}%")
            )

        if audience_age:
            query = query.filter(
                ProfessionalProfile.preferred_audience.ilike(
                    f"%{audience_age}%"
                )
            )

        results = query.order_by(
            ServiceOffering.created_at.desc()
        ).all()

        print("SEARCH RESULTS FOUND:", len(results), request.args.to_dict())

        return render_template(
            "search.html",
            results=results,
        )

    @app.route("/request-session", methods=["GET", "POST"])
    @login_required
    def request_session():
        if current_user.role not in ("parent", "organization"):
            flash(
                "Only parent or organization accounts can request sessions.",
                "error",
            )
            return redirect(url_for("search"))

        if not is_user_verified(current_user):
            flash(
                "Your account must be verified before requesting a session.",
                "error",
            )
            return redirect(url_for("profile"))

        requester_profile = OrganizationProfile.query.filter_by(
            user_id=current_user.id
        ).first()

        requester_complete = bool(
            requester_profile
            and requester_profile.location
            and requester_profile.student_age_range
        )

        if not requester_complete:
            flash(
                "Complete your account information before requesting a session.",
                "error",
            )
            return redirect(url_for("requester_setup"))

        service_id = request.values.get(
            "service_id",
            type=int,
        )

        service = (
            db.session.get(ServiceOffering, service_id)
            if service_id
            else None
        )

        if service is None or not service.active:
            flash(
                "That service is not currently available.",
                "error",
            )
            return redirect(url_for("search"))

        professional_profile = db.session.get(
            ProfessionalProfile,
            service.professional_id,
        )

        professional_user = (
            db.session.get(
                User,
                professional_profile.user_id,
            )
            if professional_profile
            else None
        )

        if professional_profile is None or professional_user is None:
            flash(
                "The professional account for this service could not be found.",
                "error",
            )
            return redirect(url_for("search"))

        if request.method == "POST":
            proposed_date = request.form.get(
                "proposed_date",
                "",
            ).strip()

            proposed_time = request.form.get(
                "proposed_time",
                "",
            ).strip()

            alternative_date = request.form.get(
                "alternative_date",
                "",
            ).strip()

            alternative_time = request.form.get(
                "alternative_time",
                "",
            ).strip()

            audience_description = request.form.get(
                "audience_description",
                "",
            ).strip()

            student_count = request.form.get(
                "student_count",
                type=int,
            )

            message = request.form.get(
                "message",
                "",
            ).strip()

            if (
                not proposed_date
                or not proposed_time
                or not audience_description
                or student_count is None
                or student_count < 1
            ):
                flash(
                    "Please complete all required request fields.",
                    "error",
                )

                return render_template(
                    "request_session.html",
                    service=service,
                    professional=professional_profile,
                    professional_user=professional_user,
                ), 400

            proposed_times = (
                f"Primary: {proposed_date} at {proposed_time}"
            )

            if alternative_date and alternative_time:
                proposed_times += (
                    f"\nAlternative: "
                    f"{alternative_date} at {alternative_time}"
                )

            combined_description = audience_description

            if message:
                combined_description += (
                    f"\n\nMessage from requester: {message}"
                )

            session_request = SessionRequest(
                requester_id=current_user.id,
                service_id=service.id,
                proposed_times=proposed_times,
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

            db.session.commit()

            send_notification(
                professional_user.email,
                "new_request",
                name=professional_user.name,
                service_title=service.title,
            )

            flash(
                "Your session request was submitted successfully.",
                "success",
            )

            return redirect(url_for("my_requests"))

        return render_template(
            "request_session.html",
            service=service,
            professional=professional_profile,
            professional_user=professional_user,
        )


def register_service_and_session_routes(app):
    """
    JSON API endpoints for service listings and session-request state
    transitions. There's no dedicated page in templates/ for these yet --
    that's frontend work for later. These routes work today via curl/Postman
    (or a fetch() call once a page exists) without needing any HTML.
    """

    def _read_service_form():
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "").strip()
        mode = request.form.get("mode", "").strip()
        duration_text = request.form.get("duration_minutes", "").strip()
        price_type = request.form.get("price_type", "free").strip()
        price_text = request.form.get("price_amount", "").strip()
        prerequisites = request.form.get("prerequisites", "").strip()

        valid_categories = {
            "technology",
            "healthcare",
            "business",
            "engineering",
            "education",
            "other",
        }

        valid_modes = {
            "virtual",
            "in_person",
            "hybrid",
        }

        if (
            not title
            or not category
            or not mode
            or not duration_text
        ):
            return None, "Please complete all required service fields."

        if category not in valid_categories:
            return None, "Please select a valid career category."

        if mode not in valid_modes:
            return None, "Please select a valid delivery mode."

        if price_type not in {"free", "paid"}:
            return None, "Please select a valid price type."

        try:
            duration_minutes = int(duration_text)

            if duration_minutes <= 0:
                raise ValueError
        except ValueError:
            return None, "Duration must be a positive whole number."

        price_amount = None

        if price_type == "paid":
            try:
                price_amount = float(price_text)

                if price_amount < 0:
                    raise ValueError
            except ValueError:
                return None, "Enter a valid price for a paid service."

        return {
            "title": title,
            "description": description,
            "category": category,
            "mode": mode,
            "duration_minutes": duration_minutes,
            "price_type": price_type,
            "price_amount": price_amount,
            "prerequisites": prerequisites,
        }, None


    @app.route("/professional/services")
    @login_required
    def professional_services():
        if current_user.role != "professional":
            flash(
                "Only professional accounts can manage services.",
                "error",
            )
            return redirect(url_for("profile"))

        professional = ProfessionalProfile.query.filter_by(
            user_id=current_user.id
        ).first()

        if professional is None:
            flash(
                "Complete your professional profile first.",
                "error",
            )
            return redirect(url_for("professional_setup"))

        services = (
            ServiceOffering.query
            .filter_by(professional_id=professional.id)
            .order_by(ServiceOffering.created_at.desc())
            .all()
        )

        admin_hidden_service_ids = set()

        for service in services:
            latest_admin_action = (
                AuditLog.query
                .filter(
                    AuditLog.target_type == "service_offering",
                    AuditLog.target_id == service.id,
                    AuditLog.action.in_([
                        "service_hidden_by_admin",
                        "service_restored_by_admin",
                    ]),
                )
                .order_by(AuditLog.timestamp.desc())
                .first()
            )

            if (
                latest_admin_action is not None
                and latest_admin_action.action
                == "service_hidden_by_admin"
            ):
                admin_hidden_service_ids.add(service.id)

        return render_template(
            "professional_services.html",
            services=services,
            admin_hidden_service_ids=admin_hidden_service_ids,
        )


    @app.route(
        "/professional/services/new",
        methods=["GET", "POST"],
    )
    @login_required
    def create_professional_service():
        if current_user.role != "professional":
            flash(
                "Only professional accounts can create services.",
                "error",
            )
            return redirect(url_for("profile"))

        if not is_user_verified(current_user):
            flash(
                "Your account must be verified before creating services.",
                "error",
            )
            return redirect(url_for("profile"))

        professional = ProfessionalProfile.query.filter_by(
            user_id=current_user.id
        ).first()

        if professional is None:
            flash(
                "Complete your professional profile first.",
                "error",
            )
            return redirect(url_for("professional_setup"))

        if request.method == "POST":
            service_data, error = _read_service_form()

            if error:
                flash(error, "error")

                return render_template(
                    "service_form.html",
                    service=None,
                    page_title="Create Service",
                    submit_label="Create Service",
                ), 400

            service = ServiceOffering(
                professional_id=professional.id,
                active=True,
                **service_data,
            )

            db.session.add(service)
            db.session.flush()

            log_audit_event(
                current_user.id,
                "service_created",
                "service_offering",
                service.id,
            )

            db.session.commit()

            flash(
                "Your new service was created successfully.",
                "success",
            )

            return redirect(url_for("professional_services"))

        return render_template(
            "service_form.html",
            service=None,
            page_title="Create Service",
            submit_label="Create Service",
        )


    @app.route(
        "/professional/services/<int:service_id>/edit",
        methods=["GET", "POST"],
    )
    @login_required
    def edit_professional_service(service_id):
        if current_user.role != "professional":
            flash(
                "Only professional accounts can edit services.",
                "error",
            )
            return redirect(url_for("profile"))

        professional = ProfessionalProfile.query.filter_by(
            user_id=current_user.id
        ).first()

        service = db.session.get(ServiceOffering, service_id)

        if (
            professional is None
            or service is None
            or service.professional_id != professional.id
        ):
            flash(
                "That service was not found or does not belong to you.",
                "error",
            )
            return redirect(url_for("professional_services"))

        if request.method == "POST":
            service_data, error = _read_service_form()

            if error:
                flash(error, "error")

                return render_template(
                    "service_form.html",
                    service=service,
                    page_title="Edit Service",
                    submit_label="Save Changes",
                ), 400

            service.title = service_data["title"]
            service.description = service_data["description"]
            service.category = service_data["category"]
            service.mode = service_data["mode"]
            service.duration_minutes = service_data["duration_minutes"]
            service.price_type = service_data["price_type"]
            service.price_amount = service_data["price_amount"]
            service.prerequisites = service_data["prerequisites"]

            log_audit_event(
                current_user.id,
                "service_updated",
                "service_offering",
                service.id,
            )

            db.session.commit()

            flash(
                "Your service was updated successfully.",
                "success",
            )

            return redirect(url_for("professional_services"))

        return render_template(
            "service_form.html",
            service=service,
            page_title="Edit Service",
            submit_label="Save Changes",
        )


    @app.route(
        "/professional/services/<int:service_id>/toggle",
        methods=["POST"],
    )
    @login_required
    def toggle_professional_service(service_id):
        if current_user.role != "professional":
            flash(
                "Only professional accounts can manage services.",
                "error",
            )
            return redirect(url_for("profile"))

        professional = ProfessionalProfile.query.filter_by(
            user_id=current_user.id
        ).first()

        service = db.session.get(ServiceOffering, service_id)

        if (
            professional is None
            or service is None
            or service.professional_id != professional.id
        ):
            flash(
                "That service was not found or does not belong to you.",
                "error",
            )
            return redirect(url_for("professional_services"))

        if service.active:
            service.active = False
            action = "service_deactivated"

            flash(
                "The service has been deactivated.",
                "success",
            )

        else:
            latest_admin_action = (
                AuditLog.query
                .filter(
                    AuditLog.target_type == "service_offering",
                    AuditLog.target_id == service.id,
                    AuditLog.action.in_([
                        "service_hidden_by_admin",
                        "service_restored_by_admin",
                    ]),
                )
                .order_by(AuditLog.timestamp.desc())
                .first()
            )

            if (
                latest_admin_action is not None
                and latest_admin_action.action
                == "service_hidden_by_admin"
            ):
                flash(
                    "This service was hidden by an administrator "
                    "and cannot be reactivated from this page.",
                    "error",
                )
                return redirect(url_for("professional_services"))

            service.active = True
            action = "service_reactivated"

            flash(
                "The service has been reactivated.",
                "success",
            )

        log_audit_event(
            current_user.id,
            action,
            "service_offering",
            service.id,
        )

        db.session.commit()

        return redirect(url_for("professional_services"))

    def _read_service_form():
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "").strip()
        mode = request.form.get("mode", "").strip()
        duration_text = request.form.get("duration_minutes", "").strip()
        price_type = request.form.get("price_type", "free").strip()
        price_text = request.form.get("price_amount", "").strip()
        prerequisites = request.form.get("prerequisites", "").strip()

        valid_categories = {
            "technology",
            "healthcare",
            "business",
            "engineering",
            "education",
            "other",
        }

        valid_modes = {
            "virtual",
            "in_person",
            "hybrid",
        }

        if (
            not title
            or not category
            or not mode
            or not duration_text
        ):
            return None, "Please complete all required service fields."

        if category not in valid_categories:
            return None, "Please select a valid career category."

        if mode not in valid_modes:
            return None, "Please select a valid delivery mode."

        if price_type not in {"free", "paid"}:
            return None, "Please select a valid price type."

        try:
            duration_minutes = int(duration_text)

            if duration_minutes <= 0:
                raise ValueError
        except ValueError:
            return None, "Duration must be a positive whole number."

        price_amount = None

        if price_type == "paid":
            try:
                price_amount = float(price_text)

                if price_amount < 0:
                    raise ValueError
            except ValueError:
                return None, "Enter a valid price for a paid service."

        return {
            "title": title,
            "description": description,
            "category": category,
            "mode": mode,
            "duration_minutes": duration_minutes,
            "price_type": price_type,
            "price_amount": price_amount,
            "prerequisites": prerequisites,
        }, None

    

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
                "changes_requested": "request_changes_requested",
            }.get(new_status)
            if template_name:
                send_notification(requester.email, template_name, name=requester.name, service_title=service.title)

        return jsonify({"id": session_request.id, "status": session_request.status})

    @app.route(
        "/professional/requests/<int:session_request_id>/schedule",
        methods=["GET", "POST"],
    )
    @login_required
    def schedule_session_request(session_request_id):
        if current_user.role != "professional":
            flash(
                "Only professional accounts can schedule sessions.",
                "error",
            )
            return redirect(url_for("profile"))

        session_request = db.session.get(
            SessionRequest,
            session_request_id,
        )

        if session_request is None:
            flash("Session request not found.", "error")
            return redirect(url_for("professional_requests"))

        service = db.session.get(
            ServiceOffering,
            session_request.service_id,
        )

        professional_profile = ProfessionalProfile.query.filter_by(
            user_id=current_user.id
        ).first()

        if (
            service is None
            or professional_profile is None
            or service.professional_id != professional_profile.id
        ):
            flash(
                "You do not have permission to schedule this request.",
                "error",
            )
            return redirect(url_for("professional_requests"))

        requester = db.session.get(
            User,
            session_request.requester_id,
        )

        confirmation_marker = "\n\n--- Confirmed Session ---\n"

        original_proposed_times = (
            session_request.proposed_times
            .split(confirmation_marker, 1)[0]
            .strip()
        )

        if request.method == "POST":
            confirmed_date = request.form.get(
                "confirmed_date",
                "",
            ).strip()

            confirmed_time = request.form.get(
                "confirmed_time",
                "",
            ).strip()

            meeting_link = request.form.get(
                "meeting_link",
                "",
            ).strip()

            if not confirmed_date or not confirmed_time:
                flash(
                    "Please enter a confirmed date and time.",
                    "error",
                )

                return render_template(
                    "schedule_request.html",
                    session_request=session_request,
                    service=service,
                    requester=requester,
                    original_proposed_times=original_proposed_times,
                ), 400

            try:
                confirmed_datetime = datetime.strptime(
                    f"{confirmed_date} {confirmed_time}",
                    "%Y-%m-%d %H:%M",
                )

                if confirmed_datetime < datetime.now():
                    raise ValueError

            except ValueError:
                flash(
                    "Please select a valid future date and time.",
                    "error",
                )

                return render_template(
                    "schedule_request.html",
                    session_request=session_request,
                    service=service,
                    requester=requester,
                    original_proposed_times=original_proposed_times,
                ), 400

            if (
                meeting_link
                and not meeting_link.startswith(
                    ("https://", "http://")
                )
            ):
                flash(
                    "Meeting links must begin with http:// or https://.",
                    "error",
                )

                return render_template(
                    "schedule_request.html",
                    session_request=session_request,
                    service=service,
                    requester=requester,
                    original_proposed_times=original_proposed_times,
                ), 400

            previously_accepted = (
                session_request.status == "accepted"
            )

            confirmed_details = (
                f"{original_proposed_times}"
                f"{confirmation_marker}"
                f"Date: {confirmed_date}\n"
                f"Time: {confirmed_time}"
            )

            session_request.proposed_times = confirmed_details
            session_request.meeting_link = meeting_link
            session_request.status = "accepted"

            audit_action = (
                "session_schedule_updated"
                if previously_accepted
                else "session_request_accepted_and_scheduled"
            )

            log_audit_event(
                current_user.id,
                audit_action,
                "session_request",
                session_request.id,
            )

            db.session.commit()

            if requester is not None:
                notification_template = (
                    "schedule_updated"
                    if previously_accepted
                    else "request_accepted"
                )

                send_notification(
                    requester.email,
                    notification_template,
                    name=requester.name,
                    service_title=service.title,
                )

            flash(
                "The session request was accepted and scheduled.",
                "success",
            )

            return redirect(url_for("professional_requests"))

        return render_template(
            "schedule_request.html",
            session_request=session_request,
            service=service,
            requester=requester,
            original_proposed_times=original_proposed_times,
        )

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

    @app.route(
        "/report-user/<int:user_id>",
        methods=["GET", "POST"]
    )
    @login_required
    def report_user(user_id):
        reported_user = db.session.get(User, user_id)

        if reported_user is None:
            flash("The user you are trying to report was not found.", "error")
            return redirect(url_for("profile"))

        if reported_user.id == current_user.id:
            flash("You cannot report your own account.", "error")
            return redirect(url_for("profile"))

        session_request_id = request.args.get(
            "session_request_id",
            type=int
        )

        if request.method == "POST":
            session_request_id = request.form.get(
                "session_request_id",
                type=int
            )

        if session_request_id is None:
            flash(
                "A related session request is required.",
                "error"
            )
            return redirect(url_for("profile"))

        session_request = db.session.get(
            SessionRequest,
            session_request_id
        )

        if session_request is None:
            flash("The related session request was not found.", "error")
            return redirect(url_for("profile"))

        service = db.session.get(
            ServiceOffering,
            session_request.service_id
        )

        if service is None:
            flash("The related service was not found.", "error")
            return redirect(url_for("profile"))

        professional_profile = db.session.get(
            ProfessionalProfile,
            service.professional_id
        )

        if professional_profile is None:
            flash(
                "The professional profile was not found.",
                "error"
            )
            return redirect(url_for("profile"))

        professional_user = db.session.get(
            User,
            professional_profile.user_id
        )

        requester_user = db.session.get(
            User,
            session_request.requester_id
        )

        requester_reporting_professional = (
            requester_user is not None
            and professional_user is not None
            and current_user.id == requester_user.id
            and reported_user.id == professional_user.id
        )

        professional_reporting_requester = (
            requester_user is not None
            and professional_user is not None
            and current_user.id == professional_user.id
            and reported_user.id == requester_user.id
        )

        if not (
            requester_reporting_professional
            or professional_reporting_requester
        ):
            flash(
                "You do not have permission to file this report.",
                "error"
            )
            return redirect(url_for("profile"))

        return_endpoint = (
            "professional_requests"
            if current_user.role == "professional"
            else "my_requests"
        )

        if request.method == "POST":
            reason = request.form.get("reason", "").strip()

            if len(reason) < 10:
                flash(
                    "Please provide at least 10 characters explaining the report.",
                    "error"
                )

                return render_template(
                    "report_user.html",
                    reported_user=reported_user,
                    session_request=session_request,
                    service=service,
                    reason=reason,
                    return_endpoint=return_endpoint,
                )

            report = Report(
                reporter_id=current_user.id,
                reported_user_id=reported_user.id,
                session_request_id=session_request.id,
                reason=reason,
                status="open",
            )

            db.session.add(report)
            db.session.flush()

            log_audit_event(
                current_user.id,
                "report_filed",
                "report",
                report.id,
            )

            db.session.commit()

            flash(
                "Your report was submitted for administrator review.",
                "success"
            )

            return redirect(url_for(return_endpoint))

        return render_template(
            "report_user.html",
            reported_user=reported_user,
            session_request=session_request,
            service=service,
            reason="",
            return_endpoint=return_endpoint,
        )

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

    @app.route("/admin")
    @login_required
    @admin_required
    def admin_dashboard():
        users = User.query.order_by(User.created_at.desc()).all()

        verifications = (
            VerificationRecord.query
            .order_by(VerificationRecord.created_at.desc())
            .all()
        )

        services = (
            ServiceOffering.query
            .order_by(ServiceOffering.created_at.desc())
            .all()
        )

        session_requests = (
            SessionRequest.query
            .order_by(SessionRequest.created_at.desc())
            .all()
        )

        reports = (
            Report.query
            .order_by(Report.created_at.desc())
            .all()
        )

        audit_logs = (
            AuditLog.query
            .order_by(AuditLog.timestamp.desc())
            .limit(50)
            .all()
        )

        professional_profiles = ProfessionalProfile.query.all()

        user_by_id = {
            user.id: user
            for user in users
        }

        professional_by_id = {
            profile.id: profile
            for profile in professional_profiles
        }

        service_by_id = {
            service.id: service
            for service in services
        }

        return render_template(
            "admin_dashboard.html",
            users=users,
            verifications=verifications,
            services=services,
            session_requests=session_requests,
            reports=reports,
            audit_logs=audit_logs,
            user_by_id=user_by_id,
            professional_by_id=professional_by_id,
            service_by_id=service_by_id,
            total_users=len(users),
            total_services=len(services),
            total_requests=len(session_requests),
            total_reports=len(reports),
            pending_verifications=sum(
                1
                for record in verifications
                if record.status == "pending"
            ),
            open_reports=sum(
                1
                for report in reports
                if report.status == "open"
            ),
        )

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
        if user.id == current_user.id:
            return jsonify(
                {"error": "You cannot suspend your own admin account."}
            ), 400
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
    @app.route(
        "/api/admin/services/<int:service_id>/restore",
        methods=["POST"]
    )
    @login_required
    @admin_required
    def api_admin_restore_service(service_id):
        service = db.session.get(ServiceOffering, service_id)

        if service is None:
            return jsonify({"error": "Service not found."}), 404

        service.active = True

        log_audit_event(
            current_user.id,
            "service_restored_by_admin",
            "service_offering",
            service.id,
        )

        db.session.commit()

        return jsonify({
            "id": service.id,
            "active": service.active,
        })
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
    
