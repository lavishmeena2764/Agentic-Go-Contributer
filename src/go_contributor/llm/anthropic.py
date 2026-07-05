"""Anthropic Claude adapter."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from loguru import logger

from .base import LLMResponse, Message, ToolCall


class AnthropicClient:
    def __init__(
        self,
        model: str = "claude-sonnet-4-6",
        temperature: float = 0.0,
        api_key: Optional[str] = None,
    ) -> None:
        try:
            import anthropic
        except ImportError:
            raise ImportError("anthropic not installed. Run: pip install anthropic")
        self.model = model
        self.temperature = temperature
        self._client = anthropic.Anthropic(api_key=api_key or os.environ["ANTHROPIC_API_KEY"])

    def chat(
        self,
        messages: List[Message],
        tools: Optional[List[Dict[str, Any]]] = None,
        system: Optional[str] = None,
    ) -> LLMResponse:
        import anthropic
        msgs = [{"role": m.role, "content": m.content} for m in messages]
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "max_tokens": 4096,
            "temperature": self.temperature,
            "messages": msgs,
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = [
                {
                    "name": t.get("function", t)["name"],
                    "description": t.get("function", t).get("description", ""),
                    "input_schema": t.get("function", t).get("parameters", {}),
                }
                for t in tools
            ]

        response = self._client.messages.create(**kwargs)

        text_parts = []
        tool_calls = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(ToolCall(id=block.id, name=block.name, arguments=block.input))

        return LLMResponse(
            content="\n".join(text_parts) if text_parts else None,
            tool_calls=tool_calls,
            finish_reason=response.stop_reason or "stop",
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )

    def structured(self, messages: List[Message], schema: Any, system: Optional[str] = None) -> Any:
        # Use a JSON-extraction approach for Anthropic
        schema_json = schema.model_json_schema()
        sys_msg = (system or "") + f"\n\nRespond ONLY with a JSON object matching this schema:\n{json.dumps(schema_json, indent=2)}"
        resp = self.chat(messages, system=sys_msg)
        text = resp.content or ""
        # Extract JSON block if wrapped in markdown
        if "```" in text:
            import re
            m = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text)
            if m:
                text = m.group(1)
        return schema.model_validate_json(text)

    def tool_loop(self, system, initial_user_msg, tools, tool_executor, max_rounds=20):
        import anthropic
        msgs = [{"role": "user", "content": initial_user_msg}]
        final_text = ""
        ant_tools = [
            {
                "name": t.get("function", t)["name"],
                "description": t.get("function", t).get("description", ""),
                "input_schema": t.get("function", t).get("parameters", {}),
            }
            for t in tools
        ]
        for _ in range(max_rounds):
            response = self._client.messages.create(
                model=self.model,
                max_tokens=4096,
                temperature=self.temperature,
                system=system,
                messages=msgs,
                tools=ant_tools,
            )
            msgs.append({"role": "assistant", "content": response.content})
            tool_uses = [b for b in response.content if b.type == "tool_use"]
            texts = [b.text for b in response.content if b.type == "text"]
            if texts:
                final_text = "\n".join(texts)
            if not tool_uses:
                break
            tool_results = []
            for tu in tool_uses:
                try:
                    result = tool_executor(tu.name, tu.input)
                except Exception as e:
                    result = f"ERROR: {e}"
                tool_results.append({"type": "tool_result", "tool_use_id": tu.id, "content": str(result)})
            msgs.append({"role": "user", "content": tool_results})
        return final_text
