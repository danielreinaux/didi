"""Agente de LOTE do Sundek: a ficha de cada short de um anúncio com várias peças (09/12/2026).

Pedido do Daniel (09/12/2026), sobre 11083049731 ("Lot de 4 maillots de bain Sundek taille M",
€45, descartado por listra_na_frente — a foto mostra 4 shorts clássicos deitados, com o bolso e
a listra nas costas): "se reconhecer que é lote, ver quantos tem, faz a média de preço, se os
modelos fazem sentido... pelo menos 3/4 dos modelos fazerem sentido". Os agentes do short único
(tipo, cor, listra, elástico, bolso) olham o lote como se fosse UMA peça; o classify/run.py manda
o anúncio que o agente de marca chamou de lote (2+ peças) para cá, no lugar deles, e a decisão é
do score (classify/score.py, _score_lote).

Gravado em item["lote"]:
  {"pecas": [<ficha de cada short> + "tier"/"tier_final"], "qtd_pecas_total": int, "evidencia": str}
O tier de cada peça passa pelas mesmas correções do agente de cor: pelo NOME da cor
(cor._normalizar_tier) e pela listra (utils/listra_tier.avaliar_combo). O run.py refaz essa conta
a cada rodada (recalcular_pecas), como faz com o combo cor + listra dos shorts únicos.
"""
import json

from ..config import IA
from ..prompts import lote as prompt
from ..utils import llm
from ..utils.listra_tier import avaliar_combo
from .cor import _normalizar_tier

MAX_FOTOS = 8  # o lote espalha as peças por mais fotos que o short único (6)
_TIERS = ("maravilhoso", "muito_boa", "boa", "ok", "ruim")
_BOLSOS = ("patch_com_nome", "patch_so_icone", "ziper", "sem", "nao_visivel")
_BOOLS = ("listra_na_frente", "estampado_ou_logo_grande", "desbotado_ou_gasto", "tecido_brilhoso")
_COS = ("elastico", "reto", "nao_visivel")                       # 10/12/2026
_FECHAMENTOS = ("cordao", "botao", "velcro", "nao_visivel")      # 10/12/2026


def _bool(v) -> bool | None:
    if isinstance(v, bool):
        return v
    t = str(v).strip().lower() if v is not None else ""
    if t in ("true", "sim", "yes"):
        return True
    if t in ("false", "nao", "não", "no"):
        return False
    return None


def _inteiro(v) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def _tier(p: dict) -> dict:
    """tier (nome da cor) e tier_final (com a listra) da peça, a partir do tier_cor do modelo."""
    cor = {"cor_principal": p.get("cor_principal") or "", "tier": p.get("tier_cor"),
           "justificativa": p.get("justificativa") or ""}
    if cor["tier"] not in _TIERS:
        p["tier"] = p["tier_final"] = None
        return p
    _normalizar_tier(cor)
    p["tier"] = cor["tier"]
    p["tier_final"] = avaliar_combo(cor["cor_principal"], p.get("cores_listras") or [], cor["tier"])["tier_final"]
    return p


def _peca(bruta: dict) -> dict:
    """Ficha da resposta com os tipos certos (o que vier fora do formato vira None)."""
    p = {
        "onde": str(bruta.get("onde") or ""),
        "tipo_peca": bruta.get("tipo_peca") if bruta.get("tipo_peca") in ("short_de_banho", "sunga", "outra") else None,
        "e_sundek": bruta.get("e_sundek") if bruta.get("e_sundek") in ("sim", "nao", "indefinido") else None,
        "cor_principal": str(bruta.get("cor_principal") or ""),
        "cores_listras": [str(c) for c in (bruta.get("cores_listras") or []) if str(c).strip()]
                         if isinstance(bruta.get("cores_listras"), list) else [],
        # listra: true | false | "nao_visivel" (peça escondida ou só de frente — não é "sem listra")
        "tem_listra_sundek": ("nao_visivel" if bruta.get("tem_listra_sundek") == "nao_visivel"
                              else _bool(bruta.get("tem_listra_sundek"))),
        **{k: _bool(bruta.get(k)) for k in _BOOLS},
        "bolso_traseiro": bruta.get("bolso_traseiro") if bruta.get("bolso_traseiro") in _BOLSOS else None,
        # cós e fly de cada peça (10/12/2026); fora do formato vira "nao_visivel" (não aprova por isso)
        "cos": bruta.get("cos") if bruta.get("cos") in _COS else "nao_visivel",
        "fechamento_fly": (bruta.get("fechamento_fly") if bruta.get("fechamento_fly") in _FECHAMENTOS
                           else "nao_visivel"),
        "tier_cor": bruta.get("tier_cor") if bruta.get("tier_cor") in _TIERS else None,
        "justificativa": str(bruta.get("justificativa") or ""),
    }
    return _tier(p)


def recalcular_pecas(lote: dict) -> dict:
    """Refaz tier/tier_final das peças com as regras de cor de HOJE (sem IA)."""
    for p in lote.get("pecas") or []:
        if isinstance(p, dict):
            _tier(p)
    return lote


def avaliar_lote(item: dict) -> dict:
    """Ficha de cada short do lote. Levanta exceção se a chamada falhar ou a resposta não trouxer
    peça nenhuma: o run.py deixa o anúncio em "erro" para a próxima rodada (nunca aprova sem
    resposta)."""
    fotos = (item.get("fotos") or [])[:MAX_FOTOS]
    if not fotos:
        raise ValueError("lote sem fotos")
    marca = item.get("marca_check") or {}
    conteudo = [{"type": "text", "text": prompt.usuario(item.get("titulo") or "", item.get("tamanho"),
                                                        marca.get("qtd_pecas"))}]
    conteudo += [{"type": "image_url", "image_url": {"url": u, "detail": "high"}} for u in fotos]
    resp = llm.create(
        "sundek:lote",
        model=IA["model_detalhes"],  # sem a rota do OpenRouter, a chamada legada da OpenAI
        messages=[
            {"role": "system", "content": prompt.SISTEMA},
            {"role": "user", "content": conteudo},
        ],
        max_tokens=2500,
        temperature=0.1,
        response_format={"type": "json_object"},
    )
    parsed = json.loads((resp.choices[0].message.content or "").strip())
    pecas = [_peca(p) for p in (parsed.get("pecas") or []) if isinstance(p, dict)]
    if not pecas:
        raise ValueError("a resposta do lote não trouxe nenhuma peça")
    return {
        "pecas": pecas,
        "qtd_pecas_total": max(_inteiro(parsed.get("qtd_pecas_total")), len(pecas)),
        "evidencia": str(parsed.get("evidencia") or ""),
        "_usage": {
            "prompt_tokens": resp.usage.prompt_tokens if resp.usage else 0,
            "completion_tokens": resp.usage.completion_tokens if resp.usage else 0,
            "model": resp.model,
        },
    }
