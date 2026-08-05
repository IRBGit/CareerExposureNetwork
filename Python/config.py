import os


def env_flag(name, default="0"):
    return os.environ.get(name, default).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///career_exposure_network.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": int(os.environ.get("SQLALCHEMY_POOL_RECYCLE", "280")),
    }
    TEMPLATES_AUTO_RELOAD = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = env_flag("SESSION_COOKIE_SECURE")
    REMEMBER_COOKIE_SECURE = env_flag("REMEMBER_COOKIE_SECURE")
    PREFERRED_URL_SCHEME = os.environ.get("PREFERRED_URL_SCHEME", "https")

    @staticmethod
    def init_app(app):
        database_uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
        if database_uri.startswith("postgres://"):
            app.config["SQLALCHEMY_DATABASE_URI"] = database_uri.replace(
                "postgres://",
                "postgresql+psycopg://",
                1,
            )
        elif database_uri.startswith("postgresql://"):
            app.config["SQLALCHEMY_DATABASE_URI"] = database_uri.replace(
                "postgresql://",
                "postgresql+psycopg://",
                1,
            )