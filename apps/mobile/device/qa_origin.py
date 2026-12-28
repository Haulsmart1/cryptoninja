"""Validate a single paper-only HTTPS QA origin for connected device builds."""

from __future__ import annotations

from ipaddress import ip_address
from urllib.parse import urlsplit

AUTH_RETURN_PATHS = (
    "/auth/confirm",
    "/auth/callback",
    "/login",
    "/register",
    "/forgot-password",
    "/reset-password",
    "/dashboard",
)

PRODUCTION_HOSTS = frozenset(
    {
        "crypto-ninja.app",
        "www.crypto-ninja.app",
        "cryptoninja-navy.vercel.app",
        "cryptoninja-o0cg.onrender.com",
        "ksfwqanjkxuxfuusodko.supabase.co",
    }
)

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})


def approved_qa_origin(value: str | None) -> str:
    if value is None or not str(value).strip():
        raise ValueError(
            "PAPER_QA_ORIGIN is required for connected paper-only device builds."
        )

    origin = str(value).strip()
    if origin.endswith("/"):
        origin = origin[:-1]

    parsed = urlsplit(origin)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Expected a single paper-only HTTPS origin without a path, port, or credentials."
        )

    host = parsed.hostname.lower().rstrip(".")
    if host in PRODUCTION_HOSTS or host.endswith(".crypto-ninja.app"):
        raise ValueError(
            "Connected paper-only device builds refuse the production origin."
        )
    if (
        host in LOOPBACK_HOSTS
        or host.endswith(".local")
        or host.endswith(".localhost")
        or host.endswith(".internal")
    ):
        raise ValueError(
            "Connected paper-only device builds refuse loopback and local-network origins."
        )

    try:
        address = ip_address(host)
    except ValueError:
        address = None
    if address is not None and (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    ):
        raise ValueError(
            "Connected paper-only device builds refuse loopback and local-network origins."
        )

    return f"https://{host}"
