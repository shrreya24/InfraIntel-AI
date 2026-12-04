"""Access and rate limits for the hosted, single-operator demo."""

import hashlib
import secrets
import time
from collections import OrderedDict
from threading import Lock
from urllib.parse import urlsplit

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .db import get_engine
from .models import RateCounter
from .settings import setting


SESSION_TTL = 8 * 60 * 60
MAX_SESSIONS = 64
sessions = OrderedDict()
sessions_lock = Lock()


class LimitExceeded(Exception):
    def __init__(self, retry_after):
        super().__init__("Request limit reached.")
        self.retry_after = retry_after


def allowed_origins():
    return tuple(origin.strip().rstrip("/") for origin in setting("APP_ALLOWED_ORIGINS").split(",") if origin.strip())


def allowed_hosts():
    hosts = ["127.0.0.1", "localhost"]
    hosts.extend(host.strip() for host in setting("APP_ALLOWED_HOSTS").split(",") if host.strip())
    render_host = setting("RENDER_EXTERNAL_HOSTNAME")
    if render_host:
        hosts.append(render_host)
    return hosts


def model_limits():
    limits = (
        (60, int(setting("GEMINI_REQUESTS_PER_MINUTE", "5"))),
        (86400, int(setting("GEMINI_REQUESTS_PER_DAY", "30"))),
    )
    if any(limit < 1 for _, limit in limits):
        raise ValueError("Gemini request limits must be positive integers.")
    return limits


def validate_hosted_config():
    if not 32 <= len(setting("APP_ACCESS_KEY")) <= 256:
        raise ValueError("APP_ACCESS_KEY must be a random secret with 32 to 256 characters.")
    if not setting("DATABASE_URL") or not setting("GEMINI_API_KEY"):
        raise ValueError("DATABASE_URL and GEMINI_API_KEY are required for hosted startup.")
    origins = allowed_origins()
    if not origins:
        raise ValueError("Set APP_ALLOWED_ORIGINS to the exact HTTPS frontend origin.")
    for origin in origins:
        url = urlsplit(origin)
        if (url.scheme != "https" or not url.hostname or "*" in url.netloc or url.path
                or url.query or url.fragment or url.username or url.password or url.geturl() != origin):
            raise ValueError("APP_ALLOWED_ORIGINS accepts HTTPS origins only, without paths or wildcards.")
    for host in allowed_hosts():
        if "*" in host or "://" in host or "/" in host:
            raise ValueError("APP_ALLOWED_HOSTS accepts bare hostnames only.")
    model_limits()


def valid_access_key(candidate):
    expected = setting("APP_ACCESS_KEY")
    return bool(expected) and secrets.compare_digest(candidate.encode(), expected.encode())


def token_digest(token):
    return hashlib.sha256(token.encode()).digest()


def new_session():
    token = secrets.token_urlsafe(32)
    now = time.monotonic()
    with sessions_lock:
        for key, expires in list(sessions.items()):
            if expires <= now:
                del sessions[key]
        sessions[token_digest(token)] = now + SESSION_TTL
        if len(sessions) > MAX_SESSIONS:
            sessions.popitem(last=False)
    return token


def valid_session(auth_header):
    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 100:
        return False
    key = token_digest(token)
    with sessions_lock:
        return sessions.get(key, 0) > time.monotonic()


def revoke_session(auth_header):
    _, _, token = auth_header.partition(" ")
    if token:
        with sessions_lock:
            sessions.pop(token_digest(token), None)


def consume_limits(name, limits):
    """Reserve all windows atomically, with counters surviving process restarts."""
    now = int(time.time())
    with Session(get_engine()) as session, session.begin():
        for seconds, ceiling in limits:
            starts_at = now - now % seconds
            key = f"{name}:{seconds}"
            statement = insert(RateCounter).values(bucket=key, starts_at=starts_at, count=1)
            statement = statement.on_conflict_do_update(
                index_elements=[RateCounter.bucket, RateCounter.starts_at],
                set_={"count": RateCounter.count + 1},
                where=RateCounter.count < ceiling,
            ).returning(RateCounter.count)
            if session.scalar(statement) is None:
                raise LimitExceeded(starts_at + seconds - now)


if __name__ == "__main__":
    try:
        validate_hosted_config()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
