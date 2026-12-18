"""Cliente mínimo da Bot API do Telegram (13/12/2026), só com requests.

Usado pelo pedido de fotos do Ralph Lauren (ralph/pedido_fotos.py). Secrets:
  TELEGRAM_BOT_TOKEN  token do bot (BotFather)
  TELEGRAM_CHAT_RALPH id do grupo/conversa onde os cartões chegam
O token NUNCA vai para log, para o acervo nem para a IA: a URL de arquivo do Telegram contém o
token, por isso as fotos são baixadas aqui e viram data URL (baixar_foto_data_url).
"""
from __future__ import annotations

import base64
import os

import requests

API = "https://api.telegram.org"


class TelegramErro(RuntimeError):
    pass


def configurado() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() and os.environ.get("TELEGRAM_CHAT_RALPH", "").strip())


def _token() -> str:
    return os.environ["TELEGRAM_BOT_TOKEN"].strip()


def chat_ralph() -> str:
    return os.environ["TELEGRAM_CHAT_RALPH"].strip()


def chamar(metodo: str, **params) -> dict | list:
    try:
        r = requests.post(f"{API}/bot{_token()}/{metodo}", json=params, timeout=30)
        dados = r.json()
    except Exception as e:  # noqa: BLE001
        # a mensagem da exceção do requests pode conter a URL (com o token): não repassar
        raise TelegramErro(f"{metodo}: falha de rede ({type(e).__name__})") from None
    if not dados.get("ok"):
        raise TelegramErro(f"{metodo}: {dados.get('error_code')} {str(dados.get('description'))[:150]}")
    return dados["result"]


def baixar_foto_data_url(file_id: str, max_bytes: int = 8_000_000) -> str | None:
    """Baixa um arquivo do Telegram e devolve data:image/jpeg;base64,... (None se falhar)."""
    try:
        info = chamar("getFile", file_id=file_id)
        caminho = info.get("file_path")
        if not caminho or (info.get("file_size") or 0) > max_bytes:
            return None
        r = requests.get(f"{API}/file/bot{_token()}/{caminho}", timeout=60)
        if r.status_code != 200:
            return None
        ext = caminho.rsplit(".", 1)[-1].lower()
        mime = {"png": "image/png", "webp": "image/webp"}.get(ext, "image/jpeg")
        return f"data:{mime};base64," + base64.b64encode(r.content).decode()
    except Exception:  # noqa: BLE001
        return None
