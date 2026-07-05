"""LLM client protocol and shared data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, runtime_checkable


# ---------------------------------------------------------------------------
# Shared data structures
# ---------------------------------------------------------------------------

@dataclass
class Message:
    role: str        # "user" | "assistant" | "system"
    content: str


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: Dict[str, Any]


@dataclass
class LLMResponse:
    content: Optional[str]
    tool_calls: List[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"
    input_tokens: int = 0
    output_tokens: int = 0


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------

@runtime_checkable
class LLMClient(Protocol):
    """Minimal interface every LLM adapter must implement."""

    def chat(
        self,
        messages: List[Message],
        tools: Optional[List[Dict[str, Any]]] = None,
        system: Optional[str] = None,
    ) -> LLMResponse:
        """Send a chat request; returns text and/or tool calls."""
        ...

    def structured(
        self,
        messages: List[Message],
        schema: Any,                      # Pydantic model class
        system: Optional[str] = None,
    ) -> Any:
        """Return a parsed Pydantic model via structured/JSON output."""
        ...


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_client(
    provider: str,
    model: str,
    temperature: float = 0.0,
    **kwargs: Any,
) -> LLMClient:
    """Instantiate the correct provider client."""
    provider = provider.lower()
    if provider == "gemini":
        from .gemini import GeminiClient
        return GeminiClient(model=model, temperature=temperature, **kwargs)
    elif provider == "anthropic":
        from .anthropic import AnthropicClient
        return AnthropicClient(model=model, temperature=temperature, **kwargs)
    elif provider in ("openai", "local"):
        from .openai import OpenAIClient
        return OpenAIClient(model=model, temperature=temperature, **kwargs)
    else:
        raise ValueError(f"Unknown LLM provider: {provider!r}")
