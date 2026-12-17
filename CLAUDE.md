# CLAUDE.md

Projeto: agente de comentários de Instagram (conta de vinhos de um aficionado) em `igagent/`,
sobre as skills do upstream `nategoldai/instagram-agent` (remote `upstream`).

## Regras que não se quebram

- `DRY_RUN` é `true` por defeito. Nunca o mudes nem ligues ao Instagram real sem o utilizador pedir.
- Só `KEYWORD` e `SUPPORT` podem ser automáticos (`config.AUTO_ALLOWED`). Não alargues.
- Não implementar likes, follows, comentários em contas de terceiros, DMs a quem não escreveu primeiro, nem scraping.
- Guardrails de vinho (menores, saúde, excesso) mandam sempre para a fila. Podes acrescentar termos, não remover.
- Nunca registar nem imprimir tokens. `.env` e `data/` não vão para o git.
- Publicação de posts só via Buffer (`igagent/publicar.py`), nunca pela Graph API da Meta. Chave só em `~/.buffer_key`.
  Frase e detalhe do vinho são do utilizador: nunca gerar nem alterar. Nada real sem confirmação explícita.
- Não editar `skills/` nem `templates/` (vêm do upstream); a lógica nova vai em `igagent/`.

## Trabalho

- `pytest` tem de passar antes de cada commit. Os testes não usam rede.
- Mudanças de política precisam de teste em `tests/test_policy.py`.
- Texto para o utilizador e respostas do agente em português de Portugal.
- Próximos passos em `docs/ROADMAP.md`.
