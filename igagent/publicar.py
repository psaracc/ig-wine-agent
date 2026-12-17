"""Publica o mesmo post (imagem + frase + menções + vinho) no Instagram e na Página do Facebook via Buffer.

A frase e o detalhe do vinho são usados tal e qual: aqui não há IA nem reescrita.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .buffer import BufferClient, BufferError, read_key

IG_MAX_CHARS = 2200
IG_MAX_MENTIONS = 20
IG_MAX_IMAGES = 10  # carrossel
RATIO_MIN, RATIO_MAX = 4 / 5, 1.91  # proporções aceites pelo Instagram no feed
MAX_BYTES = 10 * 1024 * 1024  # limite de imagem do Buffer
SERVICES = ("instagram", "facebook")
CONFIG_PATH = Path("config/buffer.json")
LOG_PATH = Path("data/publicacoes.jsonl")
CROP_DIR = Path("data/imagens")
_HANDLE = re.compile(r"[A-Za-z0-9._]{1,30}")


class Invalid(ValueError):
    pass


# ---------- validação dos 4 campos ----------

def propose_crop(w: int, h: int) -> tuple[int, int, int, int] | None:
    """Crop central para a proporção aceite mais próxima, sem distorcer. None se já é aceite."""
    if w / h < RATIO_MIN:
        nh = int(w / RATIO_MIN)
        top = (h - nh) // 2
        return (0, top, w, top + nh)
    if w / h > RATIO_MAX:
        nw = int(h * RATIO_MAX)
        left = (w - nw) // 2
        return (left, 0, left + nw, h)
    return None


def check_image(raw: str) -> tuple[Path, tuple | None, tuple[int, int]]:
    from PIL import Image

    p = Path(raw.strip()).expanduser()
    if not raw.strip():
        raise Invalid("a imagem é obrigatória")
    if not p.is_file():
        raise Invalid(f"o ficheiro {p} não existe")
    if p.stat().st_size > MAX_BYTES:
        raise Invalid("a imagem passa de 10 MB, o limite do Buffer")
    try:
        with Image.open(p) as im:
            fmt, (w, h) = im.format, im.size
            if im.getexif().get(0x0112) in (5, 6, 7, 8):  # foto rodada pela orientação EXIF
                w, h = h, w
    except OSError:
        raise Invalid(f"não consegui abrir {p} como imagem")
    if fmt not in ("JPEG", "PNG"):
        raise Invalid(f"a imagem tem de ser JPEG ou PNG (esta é {fmt})")
    return p, propose_crop(w, h), (w, h)


def apply_crop(p: Path, box: tuple) -> Path:
    from PIL import Image, ImageOps

    CROP_DIR.mkdir(parents=True, exist_ok=True)
    out = CROP_DIR / f"{p.stem}_crop.jpg"
    with Image.open(p) as im:
        ImageOps.exif_transpose(im).crop(box).convert("RGB").save(out, "JPEG", quality=95)
    return out


def required(name: str):
    def check(raw: str) -> str:
        if not raw.strip():
            raise Invalid(f"{name} não pode estar vazio")
        return raw.strip()
    return check


def parse_mentions(raw: str) -> list[str]:
    out: list[str] = []
    for tok in re.split(r"[\s,;]+", raw.strip()):
        if not tok:
            continue
        handle = tok[1:] if tok.startswith("@") else tok
        if not _HANDLE.fullmatch(handle):
            raise Invalid(f"'{tok}' não é um @username válido (só letras, números, . e _, até 30 caracteres)")
        if handle.lower() not in {m[1:].lower() for m in out}:
            out.append("@" + handle)
    if not out:
        raise Invalid("é preciso pelo menos uma menção")
    return out


_CITATION_LINE = re.compile(r"^[\w.-]+\.[a-z]{2,}(\s*\+\d+)?$", re.I)  # "chabiant.az +1"
_JUNK = dict.fromkeys(map(ord, "⁠​‌‍﻿�"))
_CULTX_EMPTY = re.compile(r"\s*cultx\s*:.*(sem resultados|não confirmad|sem dados)", re.I)


def parse_ficha(raw: str) -> tuple[str, list[str]]:
    """Ficha de pesquisa do vinho -> (detalhe do vinho, menções).

    Só limpa resíduos de citações (caracteres invisíveis, linhas que são só um domínio) e tira a
    linha 'Instagram: @...' (vai para as menções) e a linha CultX quando não tem dados. Não reescreve nada do resto.
    """
    text = raw.translate(_JUNK)
    mentions = [m.rstrip(".") for m in re.findall(r"@([A-Za-z0-9._]+)", text)]
    keep = [
        line.strip() for line in text.splitlines()
        if line.strip() and not _CITATION_LINE.match(line.strip())
        and not re.match(r"\s*instagram\s*:", line, re.I) and not _CULTX_EMPTY.match(line)
    ]
    return "\n".join(keep), mentions


# ---------- textos ----------

def build_texts(frase: str, vinho: str, mentions: list[str], facebook_mentions: str = "text") -> dict:
    tags = " ".join(mentions)
    body = f"{frase}\n\n🍷 {vinho}"
    return {
        "instagram": f"{body}\n\n{tags}",
        "facebook": f"{body}\n\n{tags}" if facebook_mentions == "text" else body,
    }


def check_limits(ig_text: str) -> None:
    if len(ig_text) > IG_MAX_CHARS:
        raise Invalid(f"o texto do Instagram tem {len(ig_text)} caracteres (máximo {IG_MAX_CHARS})")
    n = len(re.findall(r"@[A-Za-z0-9._]+", ig_text))
    if n > IG_MAX_MENTIONS:
        raise Invalid(f"o texto do Instagram tem {n} menções (máximo {IG_MAX_MENTIONS})")


def parse_when(raw: str) -> tuple[str, str | None]:
    """'já' -> publicar já; '2026-12-17 09:00' (hora de Lisboa, salvo fuso explícito) -> ISO UTC para o Buffer.

    Devolve (texto para a pré-visualização, dueAt ou None).
    """
    raw = raw.strip()
    if not raw:
        raise Invalid("o quando é obrigatório: 'já' ou data e hora (ex.: 2026-12-17 09:00)")
    if raw.lower() in ("já", "ja", "agora"):
        return "publicar já", None
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        raise Invalid(f"'{raw}' não é 'já' nem uma data e hora válida (ex.: 2026-12-17 09:00)")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(os.getenv("TZ_NAME", "Europe/Lisbon")))
    if dt <= datetime.now(timezone.utc):
        raise Invalid("a data e hora tem de ser no futuro")
    return f"agendado para {raw}", dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


# ---------- config, log e publicação ----------

def load_config() -> dict | None:
    if not CONFIG_PATH.exists():
        return None
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if cfg.get("facebook_mentions", "text") not in ("text", "omit"):
        raise Invalid("facebook_mentions em config/buffer.json tem de ser 'text' ou 'omit'")
    return cfg


def signature(images: list[Path], texts: dict) -> str:
    h = hashlib.sha256()
    for image in images:
        h.update(image.read_bytes())
    h.update(json.dumps(texts, sort_keys=True).encode())
    return h.hexdigest()


def already_published(sig: str) -> set[str]:
    if not LOG_PATH.exists():
        return set()
    done = set()
    for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        if entry.get("assinatura") == sig:
            done |= {s for s, r in entry["canais"].items() if r["estado"] == "ok"}
    return done


def publish(client, cfg: dict, images: list[Path], texts: dict, due_at: str | None, sig: str,
            kind: str = "post") -> dict:
    """Um post por canal. Não repete canais que já publicaram este mesmo post. Devolve o resultado por canal."""
    done = already_published(sig)
    todo = [s for s in SERVICES if s not in done]
    results = {s: {"estado": "ok", "nota": "já publicado antes; não repetido"} for s in done}
    if not todo:
        return results
    live = {c["id"]: c for c in client.channels()}
    ready = []
    for s in todo:
        c = live.get(cfg["canais"][s]["id"])
        problem = (
            "canal não encontrado no Buffer" if c is None
            else "canal desligado do Buffer; volta a ligá-lo em publish.buffer.com" if c["isDisconnected"]
            else "canal bloqueado no Buffer (plano?)" if c["isLocked"]
            else "fila do canal está em pausa no Buffer" if c["isQueuePaused"]
            else None
        )
        if problem:
            results[s] = {"estado": "erro", "erro": problem}
        else:
            ready.append(s)
    if ready:
        try:
            asset_ids = [client.upload_image(image, cfg["organization_id"]) for image in images]
        except BufferError as exc:
            return {**results, **{s: {"estado": "erro", "erro": str(exc)} for s in ready}}
        for s in ready:
            try:
                post = client.create_post(cfg["canais"][s]["id"], s, texts[s], asset_ids, due_at, kind)
                results[s] = {"estado": "ok", "post_id": post["id"], "buffer_status": post.get("status")}
            except BufferError as exc:
                results[s] = {"estado": "erro", "erro": str(exc)}
    return results


def write_log(entry: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ---------- interação ----------

def ask(label: str, flag: str, parse, given: str | None, interactive: bool):
    """Valida o valor dado; em modo interativo volta a pedir só este campo até ser válido."""
    if given is not None:
        try:
            return parse(given)
        except Invalid as exc:
            if not interactive:
                raise Invalid(f"{flag}: {exc}")
            print(f"  {exc}.")
    elif not interactive:
        raise Invalid(f"falta {flag}")
    while True:
        try:
            return parse(input(f"{label}: "))
        except Invalid as exc:
            print(f"  {exc}. Tenta outra vez.")


def confirm(question: str) -> bool:
    return input(f"{question} [s/N] ").strip().lower() in ("s", "sim", "y", "yes")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="igagent publicar", description="Publica no Instagram e no Facebook via Buffer.")
    ap.add_argument("--imagem", action="append", help="repete para um carrossel (até 10 imagens, pela ordem dada)")
    ap.add_argument("--frase")
    ap.add_argument("--mencoes", help="ex.: '@produtor @enologo' (separadas por espaço ou vírgula)")
    ap.add_argument("--vinho")
    ap.add_argument("--ficha", help="ficheiro com a ficha de pesquisa do vinho ('-' = stdin): dá o --vinho e as @menções")
    ap.add_argument("--quando", help="obrigatório: 'já' ou data e hora de Lisboa, ex.: '2026-12-17 09:00'")
    ap.add_argument("--yes", action="store_true", help="não pede confirmação (aceita também o crop)")
    ap.add_argument("--dry-run", action="store_true", help="faz tudo menos publicar")
    ap.add_argument("--story", action="store_true",
                    help="publica cada imagem como história (Instagram e Facebook); sem legenda, sem crop")
    args = ap.parse_args(argv)
    interactive = sys.stdin.isatty()
    try:
        return _run(args, interactive)
    except (Invalid, BufferError) as exc:
        print(f"erro: {exc}. Nada foi publicado.", file=sys.stderr)
        return 2


def _one_image(given, args, interactive: bool) -> tuple[Path, Path]:
    """Valida uma imagem e, se a proporção não servir, propõe o crop. Devolve (original, final)."""
    while True:
        original, box, (w, h) = ask("Imagem (caminho do ficheiro)", "--imagem", check_image, given, interactive)
        if not box or args.story:  # histórias aceitam fotos verticais; não cortar
            return original, original
        image = apply_crop(original, box)
        print(f"{original.name}: a proporção {w}x{h} não é aceite pelo Instagram (4:5 a 1.91:1).\n"
              f"  Crop central proposto, sem distorcer: {box[2] - box[0]}x{box[3] - box[1]} → {image}")
        if args.yes or args.dry_run:
            return original, image
        if not interactive:
            raise Invalid("a imagem precisa de crop; revê-o com --dry-run e confirma com --yes")
        if confirm("Aceitas o crop?"):
            return original, image
        given = None


def _run(args, interactive: bool) -> int:
    if args.ficha:
        raw = sys.stdin.read() if args.ficha == "-" else Path(args.ficha).expanduser().read_text(encoding="utf-8")
        vinho, found = parse_ficha(raw)
        args.vinho = args.vinho if args.vinho is not None else vinho
        args.mencoes = " ".join(filter(None, [args.mencoes, *found])) or args.mencoes
    cfg = load_config()
    if cfg is None and not args.dry_run:
        raise Invalid("falta config/buffer.json; corre primeiro `python -m igagent buffer-canais`")

    given_list = args.imagem or [None]
    if len(given_list) > IG_MAX_IMAGES:
        raise Invalid(f"no máximo {IG_MAX_IMAGES} imagens por post")
    originals, images = zip(*(_one_image(g, args, interactive) for g in given_list))

    if args.story:
        return _run_stories(args, cfg, originals, interactive)

    frase = ask("Frase do post (usada tal e qual)", "--frase", required("a frase"), args.frase, interactive)
    mentions = ask("Menções do Instagram (@username, separadas por espaço)", "--mencoes", parse_mentions, args.mencoes, interactive)
    vinho = ask("Detalhe do vinho (produtor, nome, região, casta, ano)", "--vinho", required("o detalhe do vinho"), args.vinho, interactive)
    when, due_at = ask("Quando ('já' ou AAAA-MM-DD HH:MM)", "--quando", parse_when, args.quando, interactive)

    fb_mode = (cfg or {}).get("facebook_mentions", "text")
    texts = build_texts(frase, vinho, mentions, fb_mode)
    check_limits(texts["instagram"])

    names = {s: (cfg or {}).get("canais", {}).get(s, {}).get("name", "(canal por configurar)") for s in SERVICES}
    print("\n=== Pré-visualização ===")
    for original, image in zip(originals, images):
        print(f"Imagem: {image}" + (f"  (crop de {original.name})" if image != original else ""))
    for s in SERVICES:
        print(f"\n--- {s.capitalize()} · {names[s]} · {len(texts[s])} caracteres ---\n{texts[s]}")
    print(f"\nQuando: {when}")
    if fb_mode == "omit":
        print("(menções omitidas no Facebook: facebook_mentions = omit)")

    if args.dry_run:
        print("\n[dry-run] Nada foi enviado ao Buffer.")
        return 0
    if not args.yes:
        if not interactive:
            raise Invalid("falta confirmação: revê com --dry-run e repete com --yes")
        if not confirm("\nPublicar estes dois posts?"):
            print("Cancelado. Nada foi publicado.")
            return 1

    sig = signature(list(images), texts)
    results = publish(BufferClient(read_key()), cfg, list(images), texts, due_at, sig)
    write_log({
        "data": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "assinatura": sig, "imagens": [str(o) for o in originals], "imagens_finais": [str(i) for i in images],
        "textos": texts, "mencoes": mentions, "vinho": vinho, "agendado_para": due_at, "canais": results,
    })
    print()
    for s in SERVICES:
        r = results[s]
        detail = r.get("nota") or (f"post {r['post_id']} ({r['buffer_status']})" if r["estado"] == "ok" else r["erro"])
        print(f"{s:9} {'OK  ' if r['estado'] == 'ok' else 'ERRO'} {detail}")
    return 0 if all(r["estado"] == "ok" for r in results.values()) else 1


def _run_stories(args, cfg, images, interactive: bool) -> int:
    """Uma história por imagem e por canal. Cada imagem tem a sua assinatura, por isso não se repete."""
    when, due_at = ask("Quando ('já' ou AAAA-MM-DD HH:MM)", "--quando", parse_when, args.quando, interactive)
    print("\n=== Pré-visualização (histórias, sem legenda) ===")
    for image in images:
        print(f"História: {image}")
    print(f"\n{len(images)} história(s) em cada canal: Instagram e Facebook. Quando: {when}")
    if args.dry_run:
        print("\n[dry-run] Nada foi enviado ao Buffer.")
        return 0
    if not args.yes:
        if not interactive:
            raise Invalid("falta confirmação: revê com --dry-run e repete com --yes")
        if not confirm("\nPublicar estas histórias?"):
            print("Cancelado. Nada foi publicado.")
            return 1
    client, texts, ok = BufferClient(read_key()), {s: "" for s in SERVICES}, True
    for image in images:
        sig = signature([image], {"tipo": "story"})
        results = publish(client, cfg, [image], texts, due_at, sig, kind="story")
        write_log({"data": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tipo": "story",
                   "assinatura": sig, "imagens": [str(image)], "agendado_para": due_at, "canais": results})
        for s in SERVICES:
            r = results[s]
            detail = r.get("nota") or (f"história {r['post_id']} ({r['buffer_status']})" if r["estado"] == "ok" else r["erro"])
            print(f"{image.name:40} {s:9} {'OK  ' if r['estado'] == 'ok' else 'ERRO'} {detail}")
            ok &= r["estado"] == "ok"
    return 0 if ok else 1


def configure_channels() -> int:
    """Só leitura: lista os canais do Buffer e guarda os IDs do Instagram e do Facebook em config/buffer.json."""
    try:
        chans = BufferClient(read_key()).channels()
    except BufferError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    for c in chans:
        flags = [f for f in ("isDisconnected", "isLocked", "isQueuePaused") if c.get(f)]
        print(f"{c['service']:10} {c['type'] or '':10} {c['displayName'] or c['name']:30} {c['id']} {' '.join(flags)}")
    picked = {}
    for s in SERVICES:
        found = [c for c in chans if c["service"] == s]
        if len(found) != 1:
            print(f"erro: esperava 1 canal {s}, encontrei {len(found)}. Edita config/buffer.json à mão.", file=sys.stderr)
            return 2
        picked[s] = found[0]
    old = load_config() or {}
    cfg = {
        "organization_id": picked["instagram"]["organizationId"],
        "canais": {s: {"id": c["id"], "name": c["displayName"] or c["name"]} for s, c in picked.items()},
        "facebook_mentions": old.get("facebook_mentions", "text"),
    }
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nGuardado em {CONFIG_PATH}.")
    return 0
