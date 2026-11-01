# ig-wine-agent

Agente que trata dos comentários da minha conta de Instagram de vinhos, construído
por cima das skills de [nategoldai/instagram-agent](https://github.com/nategoldai/instagram-agent)
(MIT). O README original está em `docs/UPSTREAM_README.md`.

## Como funciona

```
poll:   Graph API -> comentários novos dos teus posts
        -> classifica (KEYWORD, LEAD, SUBSTANCE, QUESTION, SUPPORT, NOISE)
        -> escreve rascunho na tua voz (config/voice.md)
        -> política: ignorar | fila | enviar | adiar
review: tu aprovas, editas ou ignoras o que ficou na fila
send:   envia o aprovado (e o automático, se ligaste)
```

## Regras de segurança (por desenho)

- **Dry-run por defeito.** Nada é enviado até pores `DRY_RUN=false`.
- **Só `KEYWORD` e `SUPPORT` podem ser automáticos.** `LEAD`, `QUESTION` e `SUBSTANCE` passam sempre por ti. O código recusa outra configuração.
- **Guardrails de vinho:** menções a menores, alegações de saúde e incentivo a excesso vão sempre para a fila (`igagent/guardrails.json`).
- Respostas com links ou com mais de 220 caracteres vão para a fila.
- Limite por hora e horas de silêncio.
- Só mexe nos comentários **dos teus posts**. Não faz likes, follows nem comentários em contas de outras pessoas, e não faz scraping. Isso fica fora de âmbito de propósito: a API oficial não permite e a automação por browser arrisca a conta.

## Arranque

Pré-requisitos: conta Instagram **Business ou Creator**, ligada a uma Página de Facebook, e uma app Meta com permissão para gerir comentários (confirma os nomes das permissões e o processo de revisão na documentação da Meta).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env            # preenche (e faz `set -a; source .env; set +a`)
cp config/voice.example.md config/voice.md   # preenche a tua voz
pytest                          # 19 testes, sem rede
python -m igagent poll          # classifica e escreve rascunhos
python -m igagent review        # aprovas a fila
python -m igagent send          # com DRY_RUN=true só simula
```

Em produção, num cron de 10 em 10 minutos: `python -m igagent run`.

## Estrutura

| pasta | o quê |
| --- | --- |
| `igagent/` | o agente (config, graph, classify, draft, policy, store, pipeline, cli) |
| `tests/` | testes com Graph API e LLM simulados |
| `skills/`, `templates/` | skills originais do upstream, intactas |
| `docs/ROADMAP.md` | próximas fases |

Para atualizar as skills: `git fetch upstream && git merge upstream/main`.
