"""Minimal chat clients. Default: a local model served by Ollama (no API key, no cost).

Environment:
    BWA_LLM_PROVIDER  ollama (default) | openai   (openai = any OpenAI-compatible endpoint)
    BWA_LLM_MODEL     default qwen2.5-coder:7b
    BWA_LLM_BASE_URL  default http://localhost:11434 (ollama) / https://api.openai.com/v1
    BWA_LLM_API_KEY   only for openai-compatible providers
    BWA_LLM_NUM_CTX   Ollama context window, default 16384 (its own default truncates
                      the schema prompt silently)
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

import requests

Message = dict[str, str]


class ChatClient(Protocol):
    name: str

    def complete(self, messages: Sequence[Message]) -> str: ...


class ModelUnavailable(RuntimeError):
    """The model endpoint cannot serve requests; the message says how to fix it."""


@dataclass
class OllamaClient:
    model: str = "qwen2.5-coder:7b"
    base_url: str = "http://localhost:11434"
    num_ctx: int = 16384
    timeout_s: float = 300.0

    @property
    def name(self) -> str:
        return f"ollama/{self.model}"

    def check(self) -> None:
        """Fail early, with the fix, if Ollama is down or the model is not pulled."""
        try:
            resp = requests.get(f"{self.base_url.rstrip('/')}/api/tags", timeout=10)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise ModelUnavailable(
                f"Ollama is not reachable at {self.base_url} ({exc}). "
                "Start it with `brew services start ollama` or the Ollama app."
            ) from exc
        names = {m.get("name") for m in resp.json().get("models", [])}
        wanted = self.model if ":" in self.model else f"{self.model}:latest"
        if wanted not in names:
            have = ", ".join(sorted(n for n in names if n)) or "none"
            raise ModelUnavailable(
                f"model {self.model} is not pulled (installed: {have}). "
                f"Run `ollama pull {self.model}`, or set BWA_LLM_MODEL to one you have."
            )

    def complete(self, messages: Sequence[Message]) -> str:
        resp = requests.post(
            f"{self.base_url.rstrip('/')}/api/chat",
            json={
                "model": self.model,
                "messages": list(messages),
                "stream": False,
                "options": {"temperature": 0, "num_ctx": self.num_ctx, "seed": 7},
            },
            timeout=self.timeout_s,
        )
        resp.raise_for_status()
        return resp.json()["message"]["content"]


@dataclass
class OpenAICompatibleClient:
    model: str
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    timeout_s: float = 120.0

    @property
    def name(self) -> str:
        return f"openai-compatible/{self.model}"

    def complete(self, messages: Sequence[Message]) -> str:
        resp = requests.post(
            f"{self.base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"} if self.api_key else {},
            json={"model": self.model, "messages": list(messages), "temperature": 0},
            timeout=self.timeout_s,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


@dataclass
class FakeClient:
    """Deterministic stand-in for tests: replies from a list or a function of the messages."""

    replies: list[str] | None = None
    fn: Callable[[Sequence[Message]], str] | None = None
    name: str = "fake"
    calls: list[list[Message]] = field(default_factory=list)

    def complete(self, messages: Sequence[Message]) -> str:
        self.calls.append(list(messages))
        if self.fn is not None:
            return self.fn(messages)
        assert self.replies, "FakeClient ran out of replies"
        return self.replies.pop(0)


def client_from_env() -> ChatClient:
    provider = os.getenv("BWA_LLM_PROVIDER", "ollama").lower()
    if provider == "ollama":
        return OllamaClient(
            model=os.getenv("BWA_LLM_MODEL", "qwen2.5-coder:7b"),
            base_url=os.getenv("BWA_LLM_BASE_URL", "http://localhost:11434"),
            num_ctx=int(os.getenv("BWA_LLM_NUM_CTX", "16384")),
        )
    if provider == "openai":
        model = os.getenv("BWA_LLM_MODEL")
        if not model:
            raise ValueError("set BWA_LLM_MODEL for an openai-compatible provider")
        return OpenAICompatibleClient(
            model=model,
            base_url=os.getenv("BWA_LLM_BASE_URL", "https://api.openai.com/v1"),
            api_key=os.getenv("BWA_LLM_API_KEY", ""),
        )
    raise ValueError(f"unknown BWA_LLM_PROVIDER: {provider}")
