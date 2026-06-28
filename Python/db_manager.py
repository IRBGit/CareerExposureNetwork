from Python.config import Config
from Python.extensions import db, migrate


def init_extensions(app):
    """Bind shared database extensions to a Flask app."""
    app.config.from_object(Config)
    Config.init_app(app)
    db.init_app(app)
    migrate.init_app(app, db)


def test_connection(app):
    """Return True when the configured database can be reached."""
    from sqlalchemy import text

    with app.app_context():
        with db.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    return True


def create_tables(app):
    """Create database tables from the SQLAlchemy metadata."""
    with app.app_context():
        db.create_all()


def drop_tables(app):
    """Drop database tables from the SQLAlchemy metadata."""
    with app.app_context():
        db.drop_all()