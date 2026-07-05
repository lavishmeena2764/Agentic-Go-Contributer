"""OpenAI / local OpenAI-compatible adapter."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from loguru import logger

from .base import LLMResponse, Message, ToolCall


class OpenAIClient:
    def __init__(
        self,
        model: str = "gpt-4o",
        temperature: float = 0.0,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> None:
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("openai not installed. Run: pip install openai")
        from openai import OpenAI
        self.model = model
        self.temperature = temperature
        self._client = OpenAI(
            api_key=api_key or os.getenv("OPENAI_API_KEY", "sk-fake"),
            base_url=base_url or os.getenv("LOCAL_LLM_BASE_URL"),
        )

    def chat(
        self,
        messages: List[Message],
        tools: Optional[List[Dict[str, Any]]] = None,
        system: Optional[str] = None,
    ) -> LLMResponse:
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs += [{"role": m.role, "content": m.content} for m in messages]
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "temperature": self.temperature,
            "messages": msgs,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        response = self._client.chat.completions.create(**kwargs)
        choice = response.choices[0]
        msg = choice.message

        tool_calls = []
        if msg.tool_calls:
            for tc in msg.tool_calls:
                tool_calls.append(ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    arguments=json.loads(tc.function.arguments or "{}"),
                ))

        usage = response.usage
        return LLMResponse(
            content=msg.content,
            tool_calls=tool_calls,
            finish_reason=choice.finish_reason or "stop",
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )

    def structured(self, messages: List[Message], schema: Any, system: Optional[str] = None) -> Any:
        schema_json = schema.model_json_schema()
        sys_msg = (system or "") + f"\n\nRespond ONLY with a valid JSON object matching this schema:\n{json.dumps(schema_json, indent=2)}"
        resp = self.chat(messages, system=sys_msg)
        text = resp.content or ""
        if "```" in text:
            import re
            m = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text)
            if m:
                text = m.group(1)
        return schema.model_validate_json(text)

    def tool_loop(self, system, initial_user_msg, tools, tool_executor, max_rounds=20):
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": initial_user_msg})
        final_text = ""
        for _ in range(max_rounds):
            response = self._client.chat.completions.create(
                model=self.model,
                temperature=self.temperature,
                messages=msgs,
                tools=tools,
                tool_choice="auto",
            )
            choice = response.choices[0]
            msgs.append(choice.message.model_dump())
            if not choice.message.tool_calls:
                final_text = choice.message.content or ""
                break
            for tc in choice.message.tool_calls:
                try:
                    result = tool_executor(tc.function.name, json.loads(tc.function.arguments or "{}"))
                except Exception as e:
                    result = f"ERROR: {e}"
                msgs.append({"role": "tool", "tool_call_id": tc.id, "content": str(result)})
        return final_text
