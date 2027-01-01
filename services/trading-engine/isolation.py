"""Fail-closed QA isolation for the paper-trading beta engine."""

from __future__ import annotations

import os
from urllib.parse import urlparse

PRODUCTION_SUPABASE_REF = "ksfwqanjkxuxfuusodko"
BETA_SUPABASE_REF = "runttiathywsxocuzwow"
PRODUCTION_ENGINE_HOST = "cryptoninja-o0cg.onrender.com"

BLOCKED_SECRET_NAMES = (
    "COINBASE_API_KEY",
    "COINBASE_API_SECRET",
    "COINBASE_API_PASSPHRASE",
    "COINBASE_API_KEY_NAME",
    "COINBASE_API_PRIVATE_KEY",
    "EXCHANGE_CREDENTIALS_KEY",
    "STRIPE_SECRET_KEY",
    "STRIPE_WEBHOOK_SECRET",
    "SQUARE_ACCESS_TOKEN",
)


class IsolationError(RuntimeError):
    """Raised when QA configuration is missing or points at production."""


def _hostname(url: str) -> str:
    parsed = urlparse(url.strip())
    return (parsed.hostname or "").lower()


def supabase_project_ref(url: str) -> str | None:
    host = _hostname(url)
    if host.endswith(".supabase.co"):
        return host.split(".", 1)[0]
    return None


def assert_no_exchange_or_billing_secrets(
    environ: dict[str, str] | None = None,
) -> None:
    env = environ if environ is not None else os.environ
    present = [
        name
        for name in BLOCKED_SECRET_NAMES
        if str(env.get(name, "")).strip()
    ]
    if present:
        raise IsolationError(
            "Paper-only beta refuses exchange or billing credentials."
        )


def assert_qa_supabase_url(url: str) -> None:
    value = (url or "").strip()
    if not value:
        raise IsolationError("QA Supabase URL is missing.")
    if PRODUCTION_SUPABASE_REF in value:
        raise IsolationError(
            "QA engine refuses the production Supabase project."
        )

    ref = supabase_project_ref(value)
    host = _hostname(value)
    if ref == BETA_SUPABASE_REF:
        return
    if host in {"localhost", "127.0.0.1"} or host.endswith(
        (".example.invalid", ".example")
    ):
        return
    raise IsolationError(
        "QA Supabase configuration is missing or not isolated."
    )


def assert_qa_engine_url(url: str) -> None:
    value = (url or "").strip()
    if not value:
        raise IsolationError("QA trading engine URL is missing.")
    if PRODUCTION_ENGINE_HOST in value.lower():
        raise IsolationError(
            "QA web app refuses the production trading engine."
        )


def assert_engine_qa_configuration(
    supabase_url: str,
    supabase_service_key: str,
    environ: dict[str, str] | None = None,
) -> None:
    assert_no_exchange_or_billing_secrets(environ)
    assert_qa_supabase_url(supabase_url)
    if not (supabase_service_key or "").strip():
        raise IsolationError("QA Supabase service key is missing.")
