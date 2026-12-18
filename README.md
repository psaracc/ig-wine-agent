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

## Publicar posts (Instagram + Página do Facebook, via Buffer)

Não usa a Graph API da Meta: publica através da API do Buffer (plano grátis: 10 posts em fila por canal).

1. Cria a chave em publish.buffer.com → Settings → API e guarda-a em `~/.buffer_key`, numa linha só.
   A chave só é lida desse ficheiro; nunca vai para código, logs nem output.
2. `python -m igagent buffer-canais`: só leitura; lista os canais e guarda os IDs em `config/buffer.json`.
   Nesse ficheiro, `facebook_mentions` é `text` (as menções vão no fim, como texto) ou `omit`.
3. Publicar. Imagem, frase, menções, vinho e quando são obrigatórios; sem argumentos o agente pede-os um a um:

```bash
python -m igagent publicar --dry-run \
  --imagem ~/fotos/tinto.jpg \
  --frase "A frase, tal e qual." \
  --mencoes "@produtor @enologo" \
  --vinho "Quinta X, Reserva, Douro, Touriga Nacional, 2019" \
  --quando já
# revês a pré-visualização; depois repete sem --dry-run (e com --yes, se não for interativo)
# --quando é obrigatório: "já" ou "2026-12-17 09:00" (hora de Lisboa)
```

- `--ficha ficheiro.txt` substitui `--vinho`/`--mencoes`: aceita a ficha de pesquisa do vinho colada de outro
  assistente, tira só os resíduos de citações (`�`, linhas que são só um domínio) e a linha `Instagram: @…`
  (que passa a menção) e a linha `CultX:` quando não tem dados. O resto vai tal e qual; revê-o na pré-visualização.
- A frase e o vinho são usados tal e qual. A imagem tem de ser JPEG/PNG com proporção entre 4:5 e 1.91:1;
  se não for, o agente propõe um crop central sem distorcer (em `data/imagens/`) e pede confirmação.
- Cria um post por canal. Se um canal falhar, os outros não são afetados, e voltar a correr o mesmo
  post não repete os canais que já publicaram.
- Várias `--imagem` (até 10) fazem um carrossel. `--story` publica cada imagem como história (sem texto nem crop).
- O log fica em `data/publicacoes.jsonl`, com os textos, os IDs dos posts no Buffer e o estado por canal.
- No telemóvel: projeto na app Claude com o conector Buffer; as instruções estão em `mobile/claude-project.md`.

## Estrutura

| pasta | o quê |
| --- | --- |
| `igagent/` | o agente (config, graph, classify, draft, policy, store, pipeline, cli) |
| `tests/` | testes com Graph API e LLM simulados |
| `skills/`, `templates/` | skills originais do upstream, intactas |
| `docs/ROADMAP.md` | próximas fases |

Para atualizar as skills: `git fetch upstream && git merge upstream/main`.
