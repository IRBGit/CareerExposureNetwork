from datetime import datetime
 
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
 
from Python.db_manager import init_extensions
from Python.extensions import db, login_manager
from Python.models import (
    AuditLog,
    OrganizationProfile,
    ProfessionalProfile,
    ServiceOffering,
    SessionRequest,
    User,
    VerificationRecord,
)
 
password_hasher = PasswordHasher()
 
VALID_ROLES = {"professional", "organization", "parent"}

DEMO_SERVICE_SLUG_TO_TITLE = {
    "career_qa": "Virtual Career Q&A",
    "mock_interview": "Mock Interview",
}
 
 
def create_app():
    app = Flask(__name__)
    init_extensions(app)
    login_manager.init_app(app)
 
    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))
 
    register_routes(app)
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
 
            if not name or not email or not password or role not in VALID_ROLES:
                flash("Please fill out all required fields.", "error")
                return render_template("register.html"), 400
 
            if User.query.filter_by(email=email).first():
                flash("An account with that email already exists.", "error")
                return render_template("register.html"), 400
 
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
            else:  # "organization" or "parent"
                db.session.add(
                    OrganizationProfile(
                        user_id=user.id,
                        organization_name=name,
                        account_type=role,
                    )
                )
 
            # Placeholder verification flow: per the brief, we never store the
            # ID document itself -- only a reference token and status. A real
            # provider (e.g. ID.me) would be swapped in behind this same call.
            reference_token = f"mock-{user.id}-{int(datetime.utcnow().timestamp())}"
            db.session.add(
                VerificationRecord(
                    user_id=user.id,
                    provider_name="mock-provider",
                    reference_token=reference_token,
                    status="pending",
                    notes=(
                        "Document submitted at registration; awaiting mock review."
                        if id_document and id_document.filename
                        else "No document submitted."
                    ),
                )
            )
 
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
        # NOTE: profile.html currently renders static/hardcoded content
        # ("Jane Smith", etc.) instead of Jinja template variables. Wiring
        # real user/profile data in requires template edits, which belong
        # to the frontend side of this project.
        return render_template("profile.html")
 
    @app.route("/search")
    def search():
        # NOTE: search.html renders one static demo listing. Wiring this to
        # real ServiceOffering / ProfessionalProfile query results requires
        # the template to loop over real data -- a frontend-side change.
        return render_template("search.html")
 
    @app.route("/request-session", methods=["GET", "POST"])
    @login_required
    def request_session():
        if request.method == "POST":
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
 
            proposed_date = request.form.get("proposed_date", "")
            proposed_time = request.form.get("proposed_time", "")
            audience_description = request.form.get("audience_description", "")
            student_count = request.form.get("student_count", type=int)
            message = request.form.get("message", "")
 
            combined_description = audience_description
            if message:
                combined_description = f"{audience_description}\n\nMessage: {message}"
 
            session_request = SessionRequest(
                requester_id=current_user.id,
                service_id=service.id,
                proposed_times=f"{proposed_date} {proposed_time}".strip(),
                audience_description=combined_description,
                student_count=student_count,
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
 
            return render_template("request_confirmation.html")
 
        return render_template("request_session.html")
 
 
def register_cli_commands(app):
    @app.cli.command("init-db")
    def init_db_command():
        """Create tables directly from models -- temporary until Alembic migrations exist."""
        db.create_all()
        print("Database tables created.")
 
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
    app.run(debug=True)
