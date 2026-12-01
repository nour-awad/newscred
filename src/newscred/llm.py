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


@dataclass
class LLMConfig:
    provider: str
    model: str
    base_url: str
    api_key: str
    temperature: float
    timeout: float = 120.0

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
        headers = {"Authorization": f"Bearer {self.cfg.api_key}"} if self.cfg.api_key else {}
        for attempt in range(3):  # hosted free tiers return 503/429 briefly under load: retry with a short pause
            response = httpx.post(
                f"{self.cfg.base_url}/chat/completions",
                headers=headers,
                json={
                    "model": self.cfg.model,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "temperature": self.cfg.temperature,
                    "max_tokens": max_tokens,
                },
                timeout=self.cfg.timeout,
            )
            if response.status_code not in {429, 500, 502, 503} or attempt == 2:
                break
            time.sleep(2 * (attempt + 1))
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
