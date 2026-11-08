"""Compatibility entrypoint: every deployment serves the authenticated engine."""
from main import app

__all__ = ["app"]
