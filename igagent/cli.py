from __future__ import annotations

import argparse
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import Config
from .store import Store


def _voice(cfg: Config) -> str:
    if cfg.voice_path.exists():
        return cfg.voice_path.read_text(encoding="utf-8")
    print(f"aviso: {cfg.voice_path} não existe; copia config/voice.example.md e preenche.")
    return ""


def _poll(cfg: Config, store: Store) -> None:
    from .graph import GraphClient
    from .llm import ClaudeLLM
    from .pipeline import ingest, process

    added = ingest(GraphClient(cfg), store, cfg)
    now = datetime.now(ZoneInfo(cfg.timezone))
    result = process(store, ClaudeLLM(cfg.model), cfg, _voice(cfg), now)
    print(f"novos: {added} | processados: {dict(result)}")


def _send(cfg: Config, store: Store) -> None:
    from .graph import GraphClient
    from .pipeline import send_ready

    mode = "DRY-RUN" if cfg.dry_run else "REAL"
    print(f"envio [{mode}]: {dict(send_ready(GraphClient(cfg), store, cfg))}")


def _review(store: Store) -> None:
    rows = store.by_status("queued")
    if not rows:
        print("Fila vazia.")
        return
    for r in rows:
        print(f"\n[{r['category']}] @{r['username']} ({r['note']})\n  comentário: {r['text']}\n  rascunho:   {r['draft']}")
        choice = input("[a]provar  [e]ditar  [i]gnorar  [s]altar  [q]sair > ").strip().lower()
        if choice == "a":
            store.update(r["id"], status="approved")
        elif choice == "e":
            new = input("nova resposta > ").strip()
            if new:
                store.update(r["id"], draft=new, status="approved")
        elif choice == "i":
            store.update(r["id"], status="skipped", note="ignorado por ti")
        elif choice == "q":
            break


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["publicar"]:
        from .publicar import main as publicar
        return publicar(argv[1:])
    if argv[:1] == ["buffer-canais"]:
        from .publicar import configure_channels
        return configure_channels()

    parser = argparse.ArgumentParser(
        prog="igagent", description="Agente de comentários do Instagram",
        epilog="Publicar posts via Buffer: `igagent buffer-canais` e `igagent publicar --help`.",
    )
    parser.add_argument("cmd", choices=["poll", "review", "send", "run", "status"])
    args = parser.parse_args(argv)

    cfg = Config.from_env()
    store = Store(cfg.db_path)
    if args.cmd == "status":
        print(store.counts() or "vazio")
    elif args.cmd == "poll":
        _poll(cfg, store)
    elif args.cmd == "review":
        _review(store)
    elif args.cmd == "send":
        _send(cfg, store)
    elif args.cmd == "run":  # para o cron: ingere, classifica e envia o que já está aprovado
        _poll(cfg, store)
        _send(cfg, store)
    return 0
