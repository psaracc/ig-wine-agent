"""Cliente mínimo da API do Buffer (GraphQL, https://developers.buffer.com).

A chave só vive no header deste cliente: nunca é escrita em logs, mensagens de erro nem output.
"""
from __future__ import annotations

import base64
import json
import time
from pathlib import Path

import requests

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com/uploads"
KEY_PATH = Path.home() / ".buffer_key"

_GQL_CODES = {
    "UNAUTHORIZED": "chave do Buffer inválida ou expirada",
    "FORBIDDEN": "a chave do Buffer não tem permissão para isto (confirma as permissões da chave)",
    "NOT_FOUND": "o Buffer não encontrou o recurso (canal ou organização mudou?)",
    "RATE_LIMIT_EXCEEDED": "limite de pedidos da API do Buffer atingido; tenta mais tarde",
}
_UPLOAD_CODES = {
    401: _GQL_CODES["UNAUTHORIZED"],
    403: "a chave do Buffer não tem a permissão assets:write",
    413: "imagem rejeitada pelo Buffer: demasiado grande",
    415: "imagem rejeitada pelo Buffer: formato não suportado",
    422: "imagem rejeitada pelo Buffer: ficheiro ilegível",
    429: _GQL_CODES["RATE_LIMIT_EXCEEDED"],
}


class BufferError(RuntimeError):
    pass


def read_key(path: Path = KEY_PATH) -> str:
    if not path.exists():
        raise BufferError(
            f"falta a chave do Buffer em {path}. Cria-a em publish.buffer.com → Settings → API "
            "(permissões: account:read, posts:read/write, assets:read/write, insights:read) "
            "e guarda-a nesse ficheiro, numa linha só."
        )
    key = path.read_text(encoding="utf-8").strip()
    if not key:
        raise BufferError(f"{path} está vazio")
    return key


class BufferClient:
    def __init__(self, key: str, session: requests.Session | None = None):
        self._auth = {"Authorization": f"Bearer {key}"}
        self.session = session or requests.Session()

    def gql(self, query: str, variables: dict | None = None) -> dict:
        resp = self.session.post(
            API, json={"query": query, "variables": variables or {}}, headers=self._auth, timeout=30
        )
        try:
            body = resp.json()
        except ValueError:
            body = {}
        errors = body.get("errors") or []
        if errors:
            code = (errors[0].get("extensions") or {}).get("code", "")
            raise BufferError(_GQL_CODES.get(code) or f"Buffer {code or resp.status_code}: {errors[0].get('message', '')}")
        if resp.status_code == 401:
            raise BufferError(_GQL_CODES["UNAUTHORIZED"])
        if resp.status_code >= 400:
            raise BufferError(f"a API do Buffer respondeu HTTP {resp.status_code}")
        return body.get("data") or {}

    def channels(self) -> list[dict]:
        """Só leitura: todos os canais de todas as organizações da conta."""
        orgs = self.gql("query { account { organizations { id name } } }")["account"]["organizations"]
        out = []
        for org in orgs:
            q = (
                "query { channels(input: {organizationId: %s}) "
                "{ id name displayName service type isDisconnected isLocked isQueuePaused } }"
            ) % json.dumps(org["id"])
            out += [{**c, "organizationId": org["id"]} for c in self.gql(q)["channels"]]
        return out

    def upload_image(self, path: Path, org_id: str) -> str:
        """Envia a imagem (tus, pedido único) e espera que fique 'ready'. Devolve o id do asset."""
        data = path.read_bytes()
        meta = ",".join(
            f"{k} {base64.b64encode(v.encode()).decode()}"
            for k, v in (("filename", path.name), ("organizationId", org_id))
        )
        resp = self.session.post(
            UPLOADS, data=data, timeout=120,
            headers={
                **self._auth,
                "Tus-Resumable": "1.0.0",
                "Content-Type": "application/offset+octet-stream",
                "Upload-Length": str(len(data)),
                "Upload-Metadata": meta,
            },
        )
        if resp.status_code >= 400:
            raise BufferError(_UPLOAD_CODES.get(resp.status_code, f"upload da imagem falhou (HTTP {resp.status_code})"))
        asset = resp.json()
        asset_id = asset.get("id")
        if not asset_id:
            raise BufferError("o Buffer aceitou a imagem mas não devolveu o id do asset")
        for _ in range(30):
            if asset.get("status") == "ready":
                return asset_id
            if asset.get("status") == "failed":
                raise BufferError("imagem rejeitada pelo Buffer (processamento falhou)")
            time.sleep(2)
            q = "query { assets(input: {organizationId: %s, ids: [%s]}) { edges { node { id status } } } }" % (
                json.dumps(org_id), json.dumps(asset_id))
            edges = self.gql(q)["assets"]["edges"]
            asset = edges[0]["node"] if edges else {}
        raise BufferError("a imagem continua em processamento no Buffer; tenta de novo daqui a pouco")

    def create_post(self, channel_id: str, service: str, text: str, asset_ids: list[str], due_at: str | None,
                    kind: str = "post") -> dict:
        """Um post (várias imagens = carrossel) ou uma história (kind="story") num canal. Sem due_at publica já (shareNow); com due_at agenda (customScheduled)."""
        meta = {"instagram": {"type": kind, "shouldShareToFeed": kind == "post"}} if service == "instagram" \
            else {"facebook": {"type": kind}}
        inp = {
            "channelId": channel_id,
            "schedulingType": "automatic",
            "mode": "customScheduled" if due_at else "shareNow",
            "assets": [{"image": {"id": a}} for a in asset_ids],
            "metadata": meta,
        }
        if text:  # as histórias não têm legenda
            inp["text"] = text
        if due_at:
            inp["dueAt"] = due_at
        q = (
            "mutation($input: CreatePostInput!) { createPost(input: $input) { "
            "... on PostActionSuccess { post { id status dueAt } } ... on MutationError { message } } }"
        )
        res = self.gql(q, {"input": inp})["createPost"]
        if not res.get("post"):
            raise BufferError(f"o Buffer recusou o post: {res.get('message') or 'sem detalhe'}")
        return res["post"]
