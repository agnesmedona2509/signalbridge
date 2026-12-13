"""Talks to the Gemini API using only Python's built-in tools (no installs).

The key is read from the GEMINI_API_KEY environment variable and the model name
from GEMINI_MODEL. The key is sent in a request header. It is never printed,
never put in the web address, and never written to a file.
"""
import json
import os
import time
import urllib.error
import urllib.request

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

# Temporary problems on the AI service's side (500, 502, 503, 504) are retried.
# Other errors (for example 429 = quota used up, 400 = bad request) are not.
RETRY_STATUS = (500, 502, 503, 504)
MAX_TRIES = 3
RETRY_WAIT = 5      # seconds; 5 before the second try, 10 before the third
_sleep = time.sleep  # a separate name so the tests can skip the waiting

# Token counts from the last call (used later to work out cost per task).
last_usage = {}


class AIError(Exception):
    """Raised when the AI service cannot be used. The message is safe to show."""


def call_model(system, user, timeout=30):
    """Send one request and return the model's text answer."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_MODEL", "").strip()
    if not key or not model:
        raise AIError("GEMINI_API_KEY and GEMINI_MODEL are not set")
    base = os.environ.get("GEMINI_BASE_URL", BASE_URL).rstrip("/")
    url = "%s/models/%s:generateContent" % (base, model)
    body = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    data = None
    for attempt in range(1, MAX_TRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            if e.code in RETRY_STATUS and attempt < MAX_TRIES:
                _sleep(RETRY_WAIT * attempt)
                continue
            tried = " (tried %d times)" % attempt if attempt > 1 else ""
            raise AIError("the AI service answered with error %s%s" % (e.code, tried))
        except (urllib.error.URLError, TimeoutError, OSError):
            raise AIError("could not reach the AI service (network or timeout)")
        except ValueError:
            raise AIError("the AI service sent an answer that is not valid JSON")

    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
    except (KeyError, IndexError, TypeError):
        raise AIError("the AI answer had no text (it may have been blocked)")
    if not text:
        raise AIError("the AI answer was empty")

    usage = data.get("usageMetadata", {})
    last_usage.clear()
    last_usage.update({
        "input_tokens": usage.get("promptTokenCount", 0),
        "output_tokens": usage.get("candidatesTokenCount", 0),
    })
    return text