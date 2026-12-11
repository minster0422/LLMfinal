"""Qwen2.5 native Hermes tool-calling adapter.

This path deliberately avoids token-by-token JSON schema enforcement.  Qwen's
own chat template receives the tool schemas and the model emits Hermes
``<tool_call>`` blocks which are validated after one generation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from arena.pilot_providers import LocalTransformersPilotProvider

from .diagnostic import ProviderResponse
from .tool_protocol import TOOLS


def render_tool_template(
    tokenizer: Any,
    messages: list[dict[str, str]],
    tools: list[dict[str, Any]] | None = None,
) -> str:
    selected_tools = TOOLS if tools is None else tools
    rendered = tokenizer.apply_chat_template(
        messages,
        tools=selected_tools,
        tokenize=False,
        add_generation_prompt=True,
    )
    if not isinstance(rendered, str):
        raise TypeError("tool template did not return text")
    missing = [
        tool["function"]["name"]
        for tool in selected_tools
        if tool["function"]["name"] not in rendered
    ]
    if missing:
        raise RuntimeError(f"tool template omitted definitions: {missing}")
    return rendered


@dataclass
class QwenNativeToolProvider:
    model: str
    device: str = "auto"
    dtype: str = "bfloat16"
    quantization: str = "4bit"
    cache_dir: str | None = None
    max_input_tokens: int = 4096
    max_output_tokens: int = 420
    tools: list[dict[str, Any]] = field(default_factory=lambda: list(TOOLS))

    def __post_init__(self) -> None:
        self.backend = LocalTransformersPilotProvider(
            model=self.model,
            device=self.device,
            dtype=self.dtype,
            quantization=self.quantization,
            cache_dir=self.cache_dir,
            max_input_tokens=self.max_input_tokens,
            max_output_tokens=self.max_output_tokens,
            temperature=0.0,
        )

    def render_template(self, messages: list[dict[str, str]]) -> str:
        return render_tool_template(self.backend.tokenizer, messages, self.tools)

    def estimate_input_tokens(self, messages: list[dict[str, str]]) -> int:
        encoded = self.backend.tokenizer.apply_chat_template(
            messages,
            tools=self.tools,
            tokenize=True,
            add_generation_prompt=True,
        )
        return len(encoded)

    def generate(self, messages: list[dict[str, str]]) -> ProviderResponse:
        import torch

        encoded = self.backend.tokenizer.apply_chat_template(
            messages,
            tools=self.tools,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors="pt",
            return_dict=True,
        )
        input_length = int(encoded["input_ids"].shape[1])
        if input_length > self.max_input_tokens:
            raise ValueError(
                f"native tool prompt is {input_length} tokens; limit is {self.max_input_tokens}. "
                "Refuse instead of truncating tool definitions."
            )
        target_device = next(self.backend.local_model.parameters()).device
        encoded = encoded.to(target_device)
        generation_kwargs = {
            "max_new_tokens": self.max_output_tokens,
            "do_sample": False,
            "eos_token_id": self.backend.tokenizer.eos_token_id,
            "pad_token_id": self.backend.tokenizer.eos_token_id,
        }
        with torch.inference_mode():
            output = self.backend.local_model.generate(**encoded, **generation_kwargs)
        generated = output[0, input_length:]
        # Qwen may encode the Hermes wrapper as special tokens.  Removing
        # special tokens produced a clean bare function-call JSON in the first
        # server smoke; the parser supports both that form and wrapped calls.
        text = self.backend.tokenizer.decode(generated, skip_special_tokens=True).strip()
        return ProviderResponse(
            text=text,
            input_tokens=input_length,
            output_tokens=int(generated.shape[0]),
        )

