"""Production WSGI entry point. Exposes the Flask app as `application`."""

from pathlib import Path

from dotenv import load_dotenv

# Python.config reads environment variables when it is imported, so .env has
# to be loaded first.
load_dotenv(Path(__file__).resolve().parent / ".env")

from Python.app import app as application  # noqa: E402, F401
