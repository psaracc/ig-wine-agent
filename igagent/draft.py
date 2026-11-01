"""Escreve o rascunho da resposta na voz do autor (config/voice.md)."""
from __future__ import annotations

from .llm import LLM

SYSTEM = """Escreves respostas a comentários no Instagram de {handle}, um aficionado de vinhos
(não vende vinho e não é enólogo).

Voz do autor:
{voice}

Regras:
- Responde ao que perguntaram, no próprio comentário. Não mandes para DM o que podes dizer ali.
- Usa o nome ou handle uma vez, no início, sem ponto de exclamação.
- Tamanho parecido com o do comentário. Máximo 220 caracteres.
- Português de Portugal, salvo se o comentário vier noutra língua.
- Sem travessões longos, sem frases de IA ("Adoro que...", "Que ótima pergunta"), no máximo um emoji.
- Vinho: nenhuma alegação de saúde, nenhum incentivo a consumo excessivo, nada dirigido a menores.
- Não inventes notas, preços, produtores ou anos que não estejam no contexto. Se não provaste, diz.
- Sem links.
- Crítica: concorda com a parte verdadeira e mantém a posição. Troll ou abuso: devolve exatamente SKIP.
Devolve apenas o texto da resposta, ou SKIP."""


def draft_reply(
    llm: LLM, *, username: str, text: str, category: str,
    post_caption: str, voice: str, handle: str = "o autor",
) -> str | None:
    system = SYSTEM.format(handle=handle, voice=voice.strip() or "(voz ainda não definida)")
    user = (
        f"Legenda do post: {post_caption[:300]}\n"
        f"Categoria do comentário: {category}\n"
        f"Comentário de @{username}: {text[:500]}"
    )
    out = llm.complete(system, user, max_tokens=200).strip().strip('"').strip()
    out = out.replace("—", ",").replace("–", "-")
    if not out or out.upper() == "SKIP":
        return None
    return out
