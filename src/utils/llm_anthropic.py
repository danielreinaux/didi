"""Provedor "anthropic:" do llm.py: chamada direta na API da Anthropic (SDK oficial).

Rota: config.IA_ROTAS[agente] = {"to": "anthropic:claude-sonnet-5-6", "effort": "low"}.
Recebe os kwargs no formato chat.completions da OpenAI (o que os módulos já montam),
converte para a Messages API e devolve um objeto com a mesma cara da resposta da OpenAI
(choices[0].message.content, usage.prompt_tokens/completion_tokens, model).

- Fotos: data URL base64 vira bloco base64; URL http é baixada aqui e vai em base64.
  O "detail" da OpenAI não existe na Anthropic e é ignorado.
- Sonnet 5.6 / Opus 5.6: o raciocínio não desliga e temperature dá 400, então o
  temperature é descartado e o esforço vem da opção "effort" da rota (padrão "low").
- Credencial: ANTHROPIC_API_KEY (GitHub) ou o login do `ant auth login` (máquina local).
- BENCH_LOG=<arquivo.jsonl>: anota agente, modelo e tokens de cada chamada (bench).
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
from pathlib import Path
from types import SimpleNamespace

_lock = threading.Lock()
_cliente = None
_TIPOS = {"image/jpeg", "image/png", "image/gif", "image/webp"}


def disponivel() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return True
    return (Path.home() / ".config" / "anthropic" / "credentials").exists()


def _client():
    global _cliente
    with _lock:
        if _cliente is None:
            import anthropic
            _cliente = anthropic.Anthropic(max_retries=4, timeout=180)
        return _cliente


def _tipo_por_bytes(b: bytes) -> str:
    if b[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    if b[:3] == b"GIF":
        return "image/gif"
    return "image/jpeg"


def _reduzir(dados_b64: str, tipo: str, lado: int) -> tuple[str, str]:
    """Encolhe a foto para o lado maior <= lado (a Anthropic cobra ~ largura*altura/750 tokens)."""
    import io
    from PIL import Image
    img = Image.open(io.BytesIO(base64.b64decode(dados_b64)))
    if max(img.size) <= lado:
        return dados_b64, tipo
    img.thumbnail((lado, lado))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=85)
    return base64.standard_b64encode(buf.getvalue()).decode(), "image/jpeg"


def _bloco_imagem(url: str, detail: str | None = None) -> dict:
    m = re.match(r"data:([^;]+);base64,(.*)$", url, flags=re.S)
    if m:
        dados = m.group(2)
        tipo = m.group(1).lower()
        if tipo not in _TIPOS:
            tipo = _tipo_por_bytes(base64.b64decode(dados[:64] + "=" * (-len(dados[:64]) % 4)))
    else:
        import requests  # está no requirements.txt (o httpx não vem mais com os SDKs)
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        tipo = _tipo_por_bytes(r.content)
        dados = base64.standard_b64encode(r.content).decode()
    lado = os.environ.get("BENCH_LADO_LOW" if detail == "low" else "BENCH_LADO_HIGH")
    if lado:
        dados, tipo = _reduzir(dados, tipo, int(lado))
    return {"type": "image", "source": {"type": "base64", "media_type": tipo, "data": dados}}


def _conteudo(c) -> list | str:
    if isinstance(c, str):
        return c
    blocos = []
    for p in c or []:
        if p.get("type") == "text":
            if p.get("text"):
                blocos.append({"type": "text", "text": p["text"]})
        elif p.get("type") == "image_url":
            blocos.append(_bloco_imagem(p["image_url"]["url"], p["image_url"].get("detail")))
    return blocos


def _converter(messages: list) -> tuple[str, list]:
    sistema, msgs = [], []
    for m in messages:
        if m.get("role") == "system":
            c = m.get("content")
            sistema.append(c if isinstance(c, str) else " ".join(
                p.get("text", "") for p in c if p.get("type") == "text"))
        else:
            msgs.append({"role": m["role"], "content": _conteudo(m.get("content"))})
    return "\n\n".join(s for s in sistema if s), msgs


def _log(agente: str, modelo: str, effort: str, u) -> None:
    caminho = os.environ.get("BENCH_LOG")
    if not caminho:
        return
    linha = {"agente": agente, "modelo": modelo, "effort": effort,
             "in": u.input_tokens, "out": u.output_tokens,
             "cache_in": getattr(u, "cache_read_input_tokens", 0) or 0}
    with _lock, open(caminho, "a") as f:
        f.write(json.dumps(linha) + "\n")


def chamar(agente: str, modelo: str, opts: dict, kw: dict, limpa_json):
    sistema, msgs = _converter(kw["messages"])
    json_mode = (kw.get("response_format") or {}).get("type") == "json_object"
    if json_mode:
        sistema = (sistema + "\n\n" if sistema else "") + \
            "Responda apenas com um objeto JSON válido, sem texto antes ou depois."
    effort = opts.get("effort", "low")
    mt = kw.get("max_tokens") or kw.get("max_completion_tokens") or 800
    # o raciocínio conta nos tokens de saída: folga para ele não cortar a resposta
    max_tokens = max(mt, opts.get("min_tokens") or 0, 8000)
    req = {"model": modelo, "max_tokens": max_tokens, "messages": msgs,
           "output_config": {"effort": effort}}
    if sistema:
        req["system"] = sistema
    resp = _client().messages.create(**req)
    _log(agente, modelo, effort, resp.usage)
    if resp.stop_reason == "refusal":
        raise ValueError(f"{modelo} recusou ({getattr(resp.stop_details, 'category', None)})")
    if resp.stop_reason == "max_tokens":
        raise ValueError(f"{modelo} cortou no max_tokens ({max_tokens})")
    texto = "".join(b.text for b in resp.content if b.type == "text")
    texto = limpa_json(texto)
    if json_mode:
        try:
            json.loads(texto)
        except Exception as e:
            raise ValueError(f"JSON inválido de {modelo}") from e
    u = resp.usage
    return SimpleNamespace(
        model=modelo,
        choices=[SimpleNamespace(message=SimpleNamespace(content=texto, role="assistant"),
                                 finish_reason="stop", index=0)],
        usage=SimpleNamespace(prompt_tokens=u.input_tokens, completion_tokens=u.output_tokens,
                              total_tokens=u.input_tokens + u.output_tokens),
    )
