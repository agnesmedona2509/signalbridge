"""Talks to the Gemini API using only Python's built-in tools (no installs).

The key is read from the GEMINI_API_KEY environment variable and the model name
from GEMINI_MODEL. The key is sent in a request header. It is never printed,
never put in the web address, and never written to a file.
"""
import json
import os
import urllib.error
import urllib.request

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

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
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise AIError("the AI service answered with error %s" % e.code)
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