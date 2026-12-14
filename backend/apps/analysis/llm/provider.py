"""One interface over the models that can read page images: ``generate_json``.

Plain HTTP with the standard library, so no vendor SDK is needed. The API key
and endpoint come from the environment; the provider and model names are
school settings.
"""

import base64
import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from django.conf import settings

OLLAMA_URL = "http://127.0.0.1:11434/v1"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class ProviderError(Exception):
    """The provider could not be reached or refused. Not retried."""


class RateLimited(ProviderError):
    """Too many requests for now; ``wait`` is how many seconds to hold back."""

    def __init__(self, wait):
        super().__init__("The AI service's usage limit is reached. Try again later.")
        self.wait = wait


class BadJSON(Exception):
    """The provider answered, but not with a JSON object. Retried."""


class Provider:
    name = ""
    model = ""

    def generate_json(self, system, user, images, schema, timeout=60):
        """``images`` is a list of (mime, bytes). ``schema`` is a JSON schema dict."""
        raise NotImplementedError


def parse_object(text):
    """The JSON object in a reply, tolerating a Markdown code fence around it."""
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise BadJSON(f"Reply was not valid JSON: {exc.msg}") from None
    if not isinstance(value, dict):
        raise BadJSON("Reply was JSON but not an object.")
    return value


def _post(url, body, headers, timeout):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "agk-results", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            try:
                wait = float(exc.headers.get("Retry-After"))
            except (TypeError, ValueError):
                wait = 20.0
            raise RateLimited(max(1.0, wait)) from None
        # The body can echo request content, so only the status is kept.
        raise ProviderError(f"The AI service answered with HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ProviderError("The AI service could not be reached or timed out.") from None
    except json.JSONDecodeError:
        raise ProviderError("The AI service sent an unreadable response.") from None


def _with_schema(user, schema):
    return f"{user}\n\nReply with one JSON object matching this JSON schema:\n{json.dumps(schema)}"


class OpenAICompatibleProvider(Provider):
    """Chat completions as served by OpenAI, Groq and Ollama."""

    def __init__(self, name, base_url, api_key, model):
        self.name, self.base_url, self.api_key, self.model = name, base_url.rstrip("/"), api_key, model

    def generate_json(self, system, user, images, schema, timeout=60):
        content = [{"type": "text", "text": _with_schema(user, schema)}]
        for mime, data in images:
            url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
            content.append({"type": "image_url", "image_url": {"url": url}})
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        reply = _post(
            f"{self.base_url}/chat/completions",
            {
                "model": self.model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": content},
                ],
            },
            headers,
            timeout,
        )
        try:
            text = reply["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError("The AI service sent an unexpected response.") from None
        return parse_object(text)


class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self, base_url, api_key, model):
        self.base_url, self.api_key, self.model = (base_url or GEMINI_URL).rstrip("/"), api_key, model

    def generate_json(self, system, user, images, schema, timeout=60):
        parts = [{"text": _with_schema(user, schema)}]
        parts += [
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}}
            for mime, data in images
        ]
        reply = _post(
            f"{self.base_url}/models/{self.model}:generateContent",
            {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
            },
            {"x-goog-api-key": self.api_key},
            timeout,
        )
        try:
            text = "".join(p.get("text", "") for p in reply["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError, TypeError):
            raise ProviderError("The AI service sent an unexpected response.") from None
        return parse_object(text)


class FakeProvider(Provider):
    """No network. Answers from ``replies`` (by stage) or with a small fixed reading.

    ``replies`` maps a schema title to a dict, a list of dicts/exceptions used
    one per call, or a callable ``(user_prompt) -> dict``.
    """

    name = "fake"
    model = "fake-1"

    DEFAULTS = {
        "AssistantReply": {"reply": "Start with your weakest subject. This advice is AI-generated."},
        "QuestionsOut": {
            "questions": [
                {"no": "1", "text": "Define a stack.", "max_marks": 5, "topic": "Stacks"},
                {"no": "2", "text": "Insert into a BST.", "max_marks": 5, "topic": "Binary trees"},
            ]
        },
        "AnswersOut": {
            "answers": [
                {"no": "1", "answer_text": "A LIFO structure.", "answered": True},
                {"no": "2", "answer_text": "", "answered": False},
            ]
        },
        "EvaluationOut": {
            "questions": [
                {"no": "1", "verdict": "partial", "est_marks": 3.5, "issue": "No operations listed.",
                 "fix": "Mention push and pop."},
                {"no": "2", "verdict": "unanswered", "est_marks": 0, "issue": "Not attempted.",
                 "fix": "Practise BST insertion."},
            ]
        },
        "AggregateOut": {
            "summary": "Basics are fine; trees need work.",
            "went_well": [{"topic": "Stacks", "detail": "You knew the order a stack follows."}],
            "gaps": [{"topic": "Binary trees", "missing": "You did not show how to insert a node."}],
            "topics": [
                {"name": "Stacks", "strength": "ok", "evidence": ["1"]},
                {"name": "Binary trees", "strength": "weak", "evidence": ["2"]},
            ],
            "improvement_areas": [
                {"topic": "Binary trees", "why": "Question 2 was not attempted.",
                 "what_to_practice": "Insert and delete in a BST.", "priority": 1},
            ],
            "confidence": "medium",
            "limitations": [],
        },
    }

    def __init__(self, replies=None):
        self.replies = dict(replies or {})
        self.calls = []

    def generate_json(self, system, user, images, schema, timeout=60):
        title = schema["title"]
        self.calls.append({"stage": title, "system": system, "user": user, "images": len(images)})
        reply = self.replies.get(title, self.DEFAULTS[title])
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if callable(reply):
            reply = reply(user)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _is_loopback(url):
    return (urlsplit(url).hostname or "") in LOOPBACK


def unavailable_reason(config):
    """Why analyses cannot run with these settings, or None if they can."""
    provider = config["ai.provider"]
    if provider == "disabled":
        return "AI study analysis is switched off for this college."
    if not config["ai.model"]:
        return "No AI model is configured (setting ai.model)."
    local = provider == "ollama" and _is_loopback(settings.AI_BASE_URL or OLLAMA_URL)
    if not local and not config["ai.allow_external"]:
        return "Sending documents to an external AI service is not allowed (setting ai.allow_external)."
    if provider == "openai_compatible" and not settings.AI_BASE_URL:
        return "AI_BASE_URL is not set on the server."
    if provider == "gemini" and not settings.AI_API_KEY:
        return "AI_API_KEY is not set on the server."
    return None


def get_provider(config):
    reason = unavailable_reason(config)
    if reason:
        raise ProviderError(reason)
    name, model = config["ai.provider"], config["ai.model"]
    if name == "gemini":
        return GeminiProvider(settings.AI_BASE_URL, settings.AI_API_KEY, model)
    base = settings.AI_BASE_URL or OLLAMA_URL
    return OpenAICompatibleProvider(name, base, settings.AI_API_KEY, model)
