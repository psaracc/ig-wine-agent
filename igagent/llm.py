from __future__ import annotations

from typing import Protocol


class LLM(Protocol):
    def complete(self, system: str, user: str, max_tokens: int = 400) -> str: ...


class ClaudeLLM:
    """Usa a API da Anthropic. Precisa de ANTHROPIC_API_KEY no ambiente."""

    def __init__(self, model: str):
        import anthropic  # import tardio: os testes não precisam do SDK

        self.client = anthropic.Anthropic()
        self.model = model

    def complete(self, system: str, user: str, max_tokens: int = 400) -> str:
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
