"""Tool registry and base types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


@dataclass
class ToolSpec:
    """Metadata for one agent tool (matches OpenAI function-calling schema)."""
    name: str
    description: str
    parameters: Dict[str, Any]        # JSON Schema object
    fn: Callable[..., str]            # implementation; always returns str
    # convenience flag: mark tools that modify files
    mutates: bool = False


class ToolRegistry:
    """Central registry of all tools the agent can call."""

    def __init__(self) -> None:
        self._tools: Dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def schemas(self) -> List[Dict[str, Any]]:
        """Return list of OpenAI-style tool dicts for passing to the LLM."""
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                },
            }
            for spec in self._tools.values()
        ]

    def execute(self, name: str, arguments: Dict[str, Any]) -> str:
        """Execute a tool by name; return string result."""
        if name not in self._tools:
            return f"ERROR: Unknown tool '{name}'. Available: {list(self._tools.keys())}"
        try:
            return str(self._tools[name].fn(**arguments))
        except TypeError as exc:
            return f"ERROR calling {name}: {exc}"
        except Exception as exc:
            return f"ERROR: {exc}"

    def __contains__(self, name: str) -> bool:
        return name in self._tools
