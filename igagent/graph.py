"""Cliente mínimo da Instagram Graph API (só comentários dos teus próprios posts)."""
from __future__ import annotations

import requests

from .config import Config


class GraphError(RuntimeError):
    pass


class GraphClient:
    def __init__(self, cfg: Config, session: requests.Session | None = None):
        self.cfg = cfg
        self.session = session or requests.Session()

    def _call(self, method: str, path: str, **params) -> dict:
        params["access_token"] = self.cfg.access_token
        url = f"{self.cfg.graph_base}/{self.cfg.graph_version}/{path.lstrip('/')}"
        kwargs = {"params": params} if method == "GET" else {"data": params}
        resp = self.session.request(method, url, timeout=20, **kwargs)
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400 or "error" in body:
            err = body.get("error", {})
            # nunca incluir o URL ou o token na mensagem
            raise GraphError(f"{resp.status_code} {err.get('type', '')}: {err.get('message', resp.text[:200])}")
        return body

    def recent_media(self, limit: int = 10) -> list[dict]:
        body = self._call(
            "GET", f"{self.cfg.ig_user_id}/media",
            fields="id,caption,permalink,timestamp", limit=limit,
        )
        return body.get("data", [])

    def comments(self, media_id: str, limit: int = 50) -> list[dict]:
        body = self._call(
            "GET", f"{media_id}/comments",
            fields="id,text,username,timestamp,replies{username}", limit=limit,
        )
        return body.get("data", [])

    def reply(self, comment_id: str, message: str) -> dict:
        return self._call("POST", f"{comment_id}/replies", message=message)
