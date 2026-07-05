"""Google Gemini adapter using the google-genai SDK."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Type

from loguru import logger

from .base import LLMResponse, Message, ToolCall


class GeminiClient:
    """Wraps google-genai for chat + structured output + function calling."""

    def __init__(
        self,
        model: str = "gemini-2.5-pro",
        temperature: float = 0.0,
        api_key: Optional[str] = None,
    ) -> None:
        try:
            from google import genai
            from google.genai import types as gtypes
        except ImportError:
            raise ImportError("google-genai not installed. Run: pip install google-genai")

        self._genai = genai
        self._types = gtypes
        self.model = model
        self.temperature = temperature
        self.client = genai.Client(api_key=api_key or os.environ["GEMINI_API_KEY"])

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _to_contents(self, messages: List[Message]) -> list:
        """Convert Message list to google-genai Content objects."""
        types = self._types
        contents = []
        for m in messages:
            role = "model" if m.role == "assistant" else "user"
            contents.append(
                types.Content(role=role, parts=[types.Part(text=m.content)])
            )
        return contents

    def _build_tools(self, tools: List[Dict[str, Any]]) -> list:
        """Convert OpenAI-style tool dicts to google-genai FunctionDeclaration."""
        types = self._types
        decls = []
        for t in tools:
            fn = t.get("function", t)   # accept both {function: ...} and flat
            params = fn.get("parameters", {})
            decls.append(
                types.FunctionDeclaration(
                    name=fn["name"],
                    description=fn.get("description", ""),
                    parameters=params,
                )
            )
        return [types.Tool(function_declarations=decls)]

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def chat(
        self,
        messages: List[Message],
        tools: Optional[List[Dict[str, Any]]] = None,
        system: Optional[str] = None,
    ) -> LLMResponse:
        """Single-turn chat (may include tool calls in response)."""
        types = self._types
        contents = self._to_contents(messages)

        cfg_kwargs: Dict[str, Any] = {"temperature": self.temperature}
        if system:
            cfg_kwargs["system_instruction"] = system
        if tools:
            cfg_kwargs["tools"] = self._build_tools(tools)

        config = types.GenerateContentConfig(**cfg_kwargs)
        logger.debug(f"Gemini chat | model={self.model} | messages={len(messages)}")

        response = self.client.models.generate_content(
            model=self.model,
            contents=contents,
            config=config,
        )

        text_parts: List[str] = []
        tool_calls: List[ToolCall] = []

        candidate = response.candidates[0]
        for part in candidate.content.parts:
            if hasattr(part, "function_call") and part.function_call:
                fc = part.function_call
                tool_calls.append(
                    ToolCall(
                        id=fc.name,
                        name=fc.name,
                        arguments=dict(fc.args) if fc.args else {},
                    )
                )
            elif hasattr(part, "text") and part.text:
                text_parts.append(part.text)

        usage = getattr(response, "usage_metadata", None)
        return LLMResponse(
            content="\n".join(text_parts) if text_parts else None,
            tool_calls=tool_calls,
            finish_reason=str(candidate.finish_reason) if candidate.finish_reason else "stop",
            input_tokens=getattr(usage, "prompt_token_count", 0) or 0,
            output_tokens=getattr(usage, "candidates_token_count", 0) or 0,
        )

    def structured(
        self,
        messages: List[Message],
        schema: Any,
        system: Optional[str] = None,
    ) -> Any:
        """Return a parsed Pydantic model via Gemini's JSON structured output."""
        types = self._types
        contents = self._to_contents(messages)

        cfg_kwargs: Dict[str, Any] = {
            "temperature": self.temperature,
            "response_mime_type": "application/json",
            "response_schema": schema,
        }
        if system:
            cfg_kwargs["system_instruction"] = system

        config = types.GenerateContentConfig(**cfg_kwargs)
        logger.debug(f"Gemini structured | model={self.model} | schema={schema.__name__}")

        response = self.client.models.generate_content(
            model=self.model,
            contents=contents,
            config=config,
        )

        raw = response.text
        return schema.model_validate_json(raw)

    def tool_loop(
        self,
        system: str,
        initial_user_msg: str,
        tools: List[Dict[str, Any]],
        tool_executor,          # callable(name, args) -> str
        max_rounds: int = 20,
    ) -> str:
        """Run the full agentic tool-use loop until the model stops calling tools."""
        types = self._types
        gt = self._build_tools(tools)

        config = types.GenerateContentConfig(
            tools=gt,
            temperature=self.temperature,
            system_instruction=system,
        )

        contents = [
            types.Content(role="user", parts=[types.Part(text=initial_user_msg)])
        ]

        final_text = ""
        for round_n in range(max_rounds):
            logger.debug(f"Tool loop round {round_n + 1}/{max_rounds}")
            response = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )

            candidate = response.candidates[0]
            contents.append(candidate.content)

            # Collect function calls from this round
            func_calls = [
                p for p in candidate.content.parts
                if hasattr(p, "function_call") and p.function_call
            ]
            text_parts = [
                p.text for p in candidate.content.parts
                if hasattr(p, "text") and p.text
            ]
            if text_parts:
                final_text = "\n".join(text_parts)

            if not func_calls:
                logger.debug("Tool loop finished — no more function calls")
                break

            # Execute each tool and collect responses
            tool_response_parts = []
            for part in func_calls:
                fc = part.function_call
                logger.debug(f"  Tool call: {fc.name}({dict(fc.args) if fc.args else {}})")
                try:
                    result = tool_executor(fc.name, dict(fc.args) if fc.args else {})
                except Exception as exc:
                    result = f"ERROR: {exc}"
                logger.debug(f"  Tool result snippet: {str(result)[:200]}")

                tool_response_parts.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            name=fc.name,
                            response={"result": result},
                        )
                    )
                )

            contents.append(
                types.Content(role="user", parts=tool_response_parts)
            )

        return final_text
