# Roadmap

## Fase 1 (feita neste esqueleto): comentários dos teus posts
Ingestão, classificação, rascunho, política, fila, envio com dry-run. Falta correr contra a
conta real em dry-run durante alguns dias e ajustar guardrails e voz.

Pequenos passos seguintes:
- Passar os rascunhos por `skills/ig-human/humanize.py` antes de entrarem na fila.
- Webhooks de comentários da Meta em vez de polling.
- Marcar `QUESTION` com muitos likes como ideia de Reel (fórmula #16 da skill `ig-reply`).

## Fase 2: gerar conteúdo
Usar as skills `ig-plan`, `ig-reel`, `ig-caption` e `ig-carousel` (via Claude Agent SDK) para
produzir um plano semanal e rascunhos de posts numa fila de aprovação, tal como nos comentários.
Os rascunhos nunca saem sem aprovação nesta fase.

## Fase 3: publicar
Publicação agendada: Graph API (content publishing) ou Metricool (agendamento e analytics).
Começar com aprovação obrigatória por post; só depois considerar automático para formatos fixos.

## Fora de âmbito
Likes, follows e comentários em contas de terceiros; DMs a quem não escreveu primeiro;
scraping; qualquer coisa que peça a password do Instagram.
