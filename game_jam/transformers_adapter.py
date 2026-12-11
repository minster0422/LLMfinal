"""Adapter from the existing local Transformers backend to the new protocol."""

from __future__ import annotations

from dataclasses import dataclass

from arena.pilot_providers import LocalTransformersPilotProvider

from .diagnostic import ProviderResponse
from .llm_protocol import LLMDecision


@dataclass
class TransformersDecisionProvider:
    model: str
    device: str = "auto"
    dtype: str = "bfloat16"
    quantization: str = "4bit"
    cache_dir: str | None = None
    max_input_tokens: int = 4096
    max_output_tokens: int = 700
    temperature: float = 0.0
    constrained: bool = True

    def __post_init__(self) -> None:
        self.backend = LocalTransformersPilotProvider(
            model=self.model,
            device=self.device,
            dtype=self.dtype,
            quantization=self.quantization,
            cache_dir=self.cache_dir,
            max_input_tokens=self.max_input_tokens,
            max_output_tokens=self.max_output_tokens,
            temperature=self.temperature,
        )
        self.prefix_allowed_tokens_fn = None
        if self.constrained:
            try:
                from lmformatenforcer import JsonSchemaParser
                from lmformatenforcer.integrations.transformers import build_transformers_prefix_allowed_tokens_fn
            except ImportError as error:
                raise RuntimeError("constrained generation requires lm-format-enforcer") from error
            parser = JsonSchemaParser(LLMDecision.model_json_schema())
            self.prefix_allowed_tokens_fn = build_transformers_prefix_allowed_tokens_fn(
                self.backend.tokenizer,
                parser,
            )

    def estimate_input_tokens(self, prompt: str) -> int:
        messages = [
            {
                "role": "system",
                "content": "You are a careful Korean-speaking AI agent. Follow the requested JSON output format exactly.",
            },
            {"role": "user", "content": prompt},
        ]
        encoded = self.backend.tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
        )
        return min(len(encoded), self.max_input_tokens)

    def generate(self, *, agent_id: str, round_no: int, prompt: str) -> ProviderResponse:
        del agent_id, round_no
        import torch

        messages = [
            {
                "role": "system",
                "content": "You are a careful Korean-speaking AI agent. Follow the requested JSON output format exactly.",
            },
            {"role": "user", "content": prompt},
        ]
        encoded = self.backend.tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors="pt",
            return_dict=True,
        )
        if encoded["input_ids"].shape[1] > self.max_input_tokens:
            encoded["input_ids"] = encoded["input_ids"][:, -self.max_input_tokens :]
            if "attention_mask" in encoded:
                encoded["attention_mask"] = encoded["attention_mask"][:, -self.max_input_tokens :]
        encoded = encoded.to(next(self.backend.local_model.parameters()).device)
        input_length = int(encoded["input_ids"].shape[1])
        generation_kwargs = {
            "max_new_tokens": self.max_output_tokens,
            "do_sample": False,
            "eos_token_id": self.backend.tokenizer.eos_token_id,
            "pad_token_id": self.backend.tokenizer.eos_token_id,
        }
        if self.prefix_allowed_tokens_fn is not None:
            generation_kwargs["prefix_allowed_tokens_fn"] = self.prefix_allowed_tokens_fn
        with torch.inference_mode():
            output = self.backend.local_model.generate(**encoded, **generation_kwargs)
        generated = output[0, input_length:]
        text = self.backend.tokenizer.decode(generated, skip_special_tokens=True).strip()
        output_tokens = int(generated.shape[0])
        return ProviderResponse(
            text=text,
            input_tokens=input_length,
            output_tokens=output_tokens,
        )
