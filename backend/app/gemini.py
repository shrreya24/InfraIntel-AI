import logging
import re
import time

from google import genai
from google.genai import errors, types
from httpx2 import ConnectError, ReadError, RemoteProtocolError, TimeoutException, TransportError

from .hosting import LimitExceeded, consume_limits, model_limits
from .settings import hosted


FREE_FLASH_MODELS = ("gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.1-flash-lite")
TRANSIENT_HTTP = {500, 502, 503, 504}
LOG = logging.getLogger(__name__)


class GeminiError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


class GeminiUnavailable(GeminiError):
    """Provider outage, transport failure, or quota limit."""


def gemini_failure(exc):
    payload = exc.details or {}
    details = (payload.get("error", payload).get("details") or []) if isinstance(payload, dict) else payload
    details = [item for item in details if isinstance(item, dict)]

    if exc.code == 429:
        violations = [
            violation for item in details if item.get("@type", "").endswith("QuotaFailure")
            for violation in item.get("violations", [])
        ]
        zero_quota = any(str(v.get("quotaValue")) == "0" for v in violations)
        zero_quota = zero_quota or bool(re.search(r"\blimit:\s*0\b", exc.message or "", re.I))
        daily_quota = any(
            "perday" in str(v.get(key, "")).casefold().replace("_", "")
            for v in violations for key in ("quotaId", "quotaMetric")
        )
        if zero_quota or daily_quota:
            reason = "No free-tier quota is allocated for this model." if zero_quota else "Daily quota exhausted."
            return f"HTTP 429. {reason} Check the active limits in Google AI Studio.", None

        retry = next(
            (item.get("retryDelay", "") for item in details if item.get("@type", "").endswith("RetryInfo")),
            "",
        )
        if not retry and getattr(exc.response, "headers", None):
            retry = exc.response.headers.get("Retry-After", "")
        seconds = re.fullmatch(r"(\d+(?:\.\d+)?)s?", retry)
        if seconds:
            delay = float(seconds[1])
            return f"HTTP 429 rate limit. Google requested a {delay:g}s wait.", delay + 0.1
        return "HTTP 429. Rate limit or quota exhausted. Check active limits in Google AI Studio.", None

    if exc.code == 504:
        return "HTTP 504. Gemini's gateway timed out.", None
    if exc.code in TRANSIENT_HTTP:
        return f"HTTP {exc.code}. Gemini is temporarily unavailable.", 1
    if exc.code in (401, 403) or any(item.get("reason") == "API_KEY_INVALID" for item in details):
        return f"HTTP {exc.code}. Gemini rejected the API key or its project permissions.", None
    if exc.code == 404:
        return "HTTP 404. This model is unavailable through the Gemini Developer API.", None
    return f"HTTP {exc.code}. The Gemini API rejected the request.", None



def generate(api_key, model, contents, config):
    if not api_key or model not in FREE_FLASH_MODELS:
        raise GeminiError("Configure GEMINI_API_KEY and a supported free-tier GEMINI_MODEL.", 503)
    options = types.HttpOptions(
        base_url="https://generativelanguage.googleapis.com", api_version="v1beta",
        timeout=25_000, retry_options=types.HttpRetryOptions(attempts=1),
    )
    with genai.Client(enterprise=False, api_key=api_key, http_options=options) as client:
        for attempt in range(2):
            try:
                if hosted():
                    consume_limits("gemini", model_limits())
                return client.models.generate_content(model=model, contents=contents, config=config)
            except LimitExceeded:
                raise GeminiUnavailable("The workspace Gemini quota is temporarily exhausted.", 429) from None
            except errors.APIError as exc:
                message, delay = gemini_failure(exc)
                if attempt == 0 and delay is not None and delay <= 10:
                    time.sleep(delay)
                    continue
                if exc.code == 429:
                    raise GeminiUnavailable(message, 429) from None
                if exc.code in TRANSIENT_HTTP:
                    raise GeminiUnavailable(message, 503) from None
                raise GeminiError(message) from None
            except TransportError as exc:
                LOG.warning("Gemini transport failure (%s) on attempt %d.", type(exc).__name__, attempt + 1)
                if attempt == 0 and isinstance(exc, (ConnectError, ReadError, RemoteProtocolError)):
                    time.sleep(1)
                    continue
                if isinstance(exc, TimeoutException):
                    raise GeminiUnavailable("Gemini took too long to respond.", 503) from None
                raise GeminiUnavailable("Could not reach Gemini.", 503) from None

