"""2ª olhada do padrão da Ville (16/12/2026), só no que a IA do padrão chamou de tartaruga grande.

A IA do padrão (gpt-4o, fotos em resolução baixa) deixou passar dois shorts fora do estilo do
cliente em 14–15/12: letras gigantes com hibiscos laranja (11227393369, lidos como "tartarugas
laranja") e tartaruga em mosaico (11217057115, cuja 4ª repostagem passou depois de 3 descartes).
Aqui um 2º modelo olha as mesmas fotos em resolução alta procurando só letras, flores e mosaico
(prompts/padrao_confere_ville.py). Se achar, o short vira "outro" e é descartado como os demais
padrões que o cliente não compra. Só roda em tartaruga grande: ~1 a 6 anúncios por dia.
"""
import json

from ..config import IA
from ..prompts import padrao_confere_ville as prompt
from ..utils import llm

AGENTE = "ville:padrao_confere"
MAX_FOTOS = 6


def motivo(r: dict) -> str | None:
    """O que tira o short do padrão clássico, ou None se nada tira."""
    if r.get("mosaico") is True:
        return "tartaruga em mosaico"
    if r.get("letras") is True:
        return "tartaruga com letras"
    if r.get("flores") is True and r.get("hibisco_turquesa_no_marinho") is not True:
        return "tartaruga com flores"
    return None


def conferir(item: dict) -> dict | None:
    """Resposta da 2ª olhada com "excluir" (motivo ou None) e "_usage".
    None quando não há rota ou foto (fica a resposta da 1ª IA). Erro de chamada sobe:
    quem chama retém o anúncio para a próxima rodada, como nas outras etapas que decidem."""
    fotos = (item.get("fotos") or [])[:MAX_FOTOS]
    if not fotos or not llm.tem_rota(AGENTE):
        return None
    conteudo = [{"type": "text", "text": prompt.usuario(item.get("titulo") or "", len(fotos))},
                *[{"type": "image_url", "image_url": {"url": u, "detail": "high"}} for u in fotos]]
    resp = llm.create(
        AGENTE,
        fallback=False,
        model=IA["model_detalhes"],
        messages=[{"role": "system", "content": prompt.SISTEMA},
                  {"role": "user", "content": conteudo}],
        max_tokens=600,
        temperature=0,
        response_format={"type": "json_object"},
    )
    r = json.loads(llm._limpa_json(resp.choices[0].message.content or "{}"))
    if not isinstance(r, dict):
        raise ValueError(f"resposta sem JSON: {str(r)[:80]}")
    out = {k: r.get(k) for k in ("letras", "flores", "hibisco_turquesa_no_marinho", "mosaico", "foto")}
    out["estampa"] = str(r.get("estampa") or "")[:200]
    out["evidencia"] = str(r.get("evidencia") or "")[:300]
    out["excluir"] = motivo(r)
    out["_usage"] = {"prompt_tokens": resp.usage.prompt_tokens,
                     "completion_tokens": resp.usage.completion_tokens, "model": resp.model}
    return out
