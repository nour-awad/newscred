"""Minimal LLM client with interchangeable providers (no vendor SDK required).

Configure with environment variables:
  LLM_PROVIDER   ollama | groq | gemini | openai | anthropic | mock   (default: ollama)
  LLM_MODEL      model name, e.g. llama3.1:8b for Ollama    (required for openai / anthropic; groq and gemini have defaults)
  LLM_BASE_URL   override the endpoint (OpenAI-compatible servers such as LM Studio, Groq, vLLM, Azure gateways)
  LLM_API_KEY    API key for hosted providers (or GROQ_API_KEY / GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY)

'groq' and 'gemini' are presets for those services' OpenAI-compatible endpoints (both have free tiers). They are
meant for the public deployment; keep the key in the host's environment variables, never in the repository.
  LLM_TEMPERATURE sampling temperature (default 0.7, so repeated runs can reveal inconsistency)

The 'mock' provider is deterministic and offline. It only exists to test the pipeline; its output must never be
reported as an evaluation result.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass

import httpx


RETRYABLE = {429, 500, 502, 503, 504}

# Web-app defaults for hosted providers: a fast primary, then other models of the same family when one is overloaded.
WEB_DEFAULTS = {
    "gemini": ("gemini-flash-lite-latest", ("gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-3.1-flash-lite")),
}


@dataclass
class LLMConfig:
    provider: str
    model: str
    base_url: str
    api_key: str
    temperature: float
    timeout: float = 120.0
    # Models tried in order when the main one is overloaded (429/5xx/timeout). Empty by default so evaluation runs
    # never mix models silently; the web app turns it on for hosted providers (see app.py).
    fallback_models: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "LLMConfig":
        provider = os.environ.get("LLM_PROVIDER", "ollama").strip().lower()
        defaults = {
            "ollama": ("llama3.1:8b", "http://localhost:11434"),
            "groq": ("llama-3.3-70b-versatile", "https://api.groq.com/openai/v1"),
            "gemini": ("gemini-flash-latest", "https://generativelanguage.googleapis.com/v1beta/openai"),
            "openai": ("", "https://api.openai.com/v1"),
            "anthropic": ("", "https://api.anthropic.com"),
            "mock": ("mock", ""),
        }
        if provider not in defaults:
            raise ValueError(f"Unknown LLM_PROVIDER '{provider}'. Use ollama, groq, gemini, openai, anthropic or mock.")
        model, base_url = defaults[provider]
        api_key = os.environ.get("LLM_API_KEY") or os.environ.get(
            {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY",
             "anthropic": "ANTHROPIC_API_KEY"}.get(provider, ""), "")
        cfg = cls(
            provider=provider,
            model=os.environ.get("LLM_MODEL", model).strip(),
            base_url=os.environ.get("LLM_BASE_URL", base_url).rstrip("/"),
            api_key=api_key,
            temperature=float(os.environ.get("LLM_TEMPERATURE", "0.7")),
            timeout=float(os.environ.get("LLM_TIMEOUT", "120")),
            fallback_models=tuple(m.strip() for m in os.environ.get("LLM_FALLBACK_MODELS", "").split(",") if m.strip()),
        )
        if provider in {"openai", "anthropic"} and not cfg.model:
            raise ValueError(f"Set LLM_MODEL for provider '{provider}'.")
        if provider in {"groq", "gemini"} and not cfg.api_key:
            raise ValueError(f"Set LLM_API_KEY for provider '{provider}'.")
        if provider in {"openai", "anthropic"} and not cfg.api_key and "api." in cfg.base_url:
            raise ValueError(f"Set LLM_API_KEY for provider '{provider}'.")
        return cfg

    def label(self) -> str:
        return f"{self.provider}:{self.model}"


class LLMClient:
    def __init__(self, cfg: LLMConfig | None = None) -> None:
        self.cfg = cfg or LLMConfig.from_env()
        self.models_used: list[str] = []   # which model actually answered each call (fallbacks included)

    def label(self) -> str:
        used = list(dict.fromkeys(self.models_used))
        return f"{self.cfg.provider}:{', '.join(used)}" if used else self.cfg.label()

    def chat(self, system: str, user: str, max_tokens: int = 700) -> str:
        provider = self.cfg.provider
        if provider == "mock":
            return mock_answer(system, user)
        if provider == "ollama":
            return self._ollama(system, user, max_tokens)
        if provider in {"openai", "groq", "gemini"}:
            return self._openai(system, user, max_tokens)
        return self._anthropic(system, user, max_tokens)

    def _ollama(self, system: str, user: str, max_tokens: int) -> str:
        response = httpx.post(
            f"{self.cfg.base_url}/api/chat",
            json={
                "model": self.cfg.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "stream": False,
                "options": {"temperature": self.cfg.temperature, "num_predict": max_tokens, "num_ctx": 8192},
            },
            timeout=self.cfg.timeout,
        )
        response.raise_for_status()
        return response.json()["message"]["content"].strip()

    def _openai(self, system: str, user: str, max_tokens: int) -> str:
        models = [self.cfg.model, *(m for m in self.cfg.fallback_models if m != self.cfg.model)]
        for i, model in enumerate(models):
            try:
                answer = self._openai_model(model, system, user, max_tokens, last=i == len(models) - 1)
            except (httpx.TimeoutException, httpx.HTTPStatusError) as exc:
                busy = isinstance(exc, httpx.TimeoutException) or exc.response.status_code in RETRYABLE
                if busy and i < len(models) - 1:
                    continue   # overloaded: move straight on to the next model
                raise
            self.models_used.append(model)
            return answer
        raise RuntimeError("no model configured")

    def _openai_model(self, model: str, system: str, user: str, max_tokens: int, last: bool) -> str:
        headers = {"Authorization": f"Bearer {self.cfg.api_key}"} if self.cfg.api_key else {}
        # Hosted free tiers return 429/5xx (or stall) briefly under load: retry with a growing pause. Batch
        # evaluations can raise the number of attempts with LLM_RETRIES. With fallback models, each model gets one
        # attempt and the next model is tried instead (the last one keeps the retries).
        attempts = max(1, int(os.environ.get("LLM_RETRIES", "3"))) if last else 1
        for attempt in range(attempts):
            try:
                response = httpx.post(
                    f"{self.cfg.base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": model,
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                        "temperature": self.cfg.temperature,
                        "max_tokens": max_tokens,
                    },
                    timeout=self.cfg.timeout,
                )
            except httpx.TransportError:  # timeouts, resets and dropped connections
                if attempt == attempts - 1:
                    raise
                time.sleep(min(60, 2 * (attempt + 1) ** 2))
                continue
            if response.status_code not in RETRYABLE or attempt == attempts - 1:
                break
            time.sleep(min(60, 2 * (attempt + 1) ** 2))
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip()

    def _anthropic(self, system: str, user: str, max_tokens: int) -> str:
        response = httpx.post(
            f"{self.cfg.base_url}/v1/messages",
            headers={"x-api-key": self.cfg.api_key, "anthropic-version": "2023-06-01"},
            json={
                "model": self.cfg.model,
                "system": system,
                "messages": [{"role": "user", "content": user}],
                "temperature": self.cfg.temperature,
                "max_tokens": max_tokens,
            },
            timeout=self.cfg.timeout,
        )
        response.raise_for_status()
        return "".join(block.get("text", "") for block in response.json()["content"]).strip()


def mock_answer(system: str, user: str) -> str:
    """Offline stand-in: restates up to three evidence lines with their IDs, or abstains."""
    evidence = re.findall(r"^\[(E\d+)\] (.+)$", user, flags=re.MULTILINE)
    if not evidence:
        return "I could not find this in the knowledge graph."
    return " ".join(f"{text.replace(' | ', ' ')} [{eid}]." for eid, text in evidence[:3])
