"""Análise com IA dos anúncios de Ralph Lauren (semana 2, 11/12/2026).

Uso (o job `ralph` chama depois da coleta):
    python -m src.classify.ralph_run                 # analisa até RALPH_ANALISE_POR_RODADA aguardando
    python -m src.classify.ralph_run --ids 111,222   # só esses (teste; não muda outros)
    python -m src.classify.ralph_run --seco          # não grava o acervo

Cascata, do mais barato ao mais caro (config.RALPH_ANALISE):
  1. grátis   — preço x teto do cliente (+15% de folga), tamanho e cor declarada da t-shirt;
  2. ficha    — gemini-2.5-flash-lite: peça, cor, estado, logo e quais das 6 fotos existem;
  3. autent.  — Claude Haiku 5.5: etiqueta, QR, lavagem, bordado (frente/avesso), zíper.
Status final do item:
  descartado    (motivo em analise.motivo)
  aprovado      original com confiança alta e as 6 fotos → vai ao cliente (app/e-mail: semana 3)
  autenticador  confiança média → autenticador humano (Telegram: semana 3)
  pedir_fotos   promissor mas faltam fotos do cliente → perguntar ao vendedor (lista em analise.fotos_faltando)
  erro_ia       a IA falhou 3 vezes nesse anúncio
  expirado      ficou mais de RALPH_ANALISE_MAX_HORAS aguardando (não gasta IA)
Falha da IA deixa o item em "aguardando_analise" (volta na rodada seguinte).
SEM e-mail aqui (Daniel, 11/12/2026: e-mail do Ralph só quando ele pedir).
"""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import (RALPH, RALPH_ANALISE, RALPH_ANALISE_MAX_HORAS, RALPH_ANALISE_POR_RODADA,
                      RALPH_ANALISE_TEMPO_S, RALPH_CORES_DECLARADAS_FORA, RALPH_FOLGA_TETO,
                      RALPH_AUT_SCORE_MIN, RALPH_FOTOS_OBRIGATORIAS, RALPH_PENALIDADE_DEFEITO,
                      RALPH_TETO_MAX_EUR)
from ..prompts import ralph as P
from ..utils import llm
from ..utils.cost_tracker import PRECOS
from .ralph_filtro import _norm, _preco_eur, tamanho_base

ACERVO = Path(__file__).resolve().parent.parent.parent / "data" / "ralph" / "acervo.json"
AGUARDANDO = "aguardando_analise"
PECAS_ACEITAS = {"tshirt", "quarter_zip", "zip", "hoodie", "moletom_careca"}
MAX_FOTOS = 10
MAX_FOTOS_AUT = 7
TRABALHADORES = 4


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def carregar() -> dict[str, dict]:
    return {str(x["id"]): x for x in json.loads(ACERVO.read_text(encoding="utf-8")) if x.get("id")}


def salvar(acervo: dict[str, dict]) -> None:
    """Mesmo formato do scrape/ralph.py (uma linha por anúncio, id decrescente)."""
    vivos = sorted(acervo.values(), key=lambda x: int(x["id"]), reverse=True)
    ACERVO.write_text("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in vivos) + "\n]\n",
                      encoding="utf-8")


# ---------- 1. regras grátis ----------

def preco_eur(it: dict) -> float | None:
    """Preço TOTAL em euro (preço + taxa de proteção do comprador): o teto do cliente já inclui a taxa
    (03/12/2026). Os dois sites já vêm em euro (o UK é convertido na coleta). Sem total, o preço."""
    return _preco_eur(it.get("preco_total") or it.get("preco") or (it.get("cartao") or {}).get("preco_txt"), "es")


def teto(peca: str) -> float:
    return RALPH["tetos_eur"].get(peca if peca in RALPH["tetos_eur"] else "hoodie", 38.5)


def limite(peca: str) -> float:
    return max(teto(peca) * RALPH_FOLGA_TETO, RALPH_TETO_MAX_EUR.get(peca, 0))


def _cores_declaradas(it: dict) -> list[str]:
    return [c.strip().lower() for c in (it.get("cor") or "").split(",") if c.strip()]


# Capuz no título: aí a peça não é quarter zip, e a cor declarada já pode tirar o casaco/moletom sem IA.
# Sem capuz no título, "zip"/"sweat" pode ser um quarter zip (que aceita qualquer cor, com nota menor):
# quem decide é a ficha, pela foto.
_CAPUZ = re.compile(r"\b(capucha|capuche|cappuccio|kapuze|hood|hoodie|hooded|hoody)\b")
_NOME = {"tshirt": "t-shirt", "zip": "casaco de zíper", "hoodie": "moletom", "moletom_careca": "moletom"}


def triagem(it: dict) -> str:
    """Motivo de descarte sem IA ('' = segue)."""
    peca = it.get("peca_provavel") or "indefinido"
    p = preco_eur(it)
    if p is not None and peca != "indefinido" and p > limite(peca) + 0.01:
        return f"preço €{p:.2f} acima do teto €{teto(peca):.1f} (+15%)"
    if tamanho_base(it.get("tamanho")) not in RALPH["tamanhos_aceitos"]:
        return f"tamanho {it.get('tamanho')!r}"
    cores = _cores_declaradas(it)
    so_cor = peca == "tshirt" or (peca in ("zip", "hoodie") and _CAPUZ.search(_norm(it.get("titulo"))))
    if so_cor and cores and all(c in RALPH_CORES_DECLARADAS_FORA for c in cores):
        return f"cor {it.get('cor')} ({_NOME[peca]} só preto, marinho e branco)"
    if not it.get("fotos"):
        return "sem fotos"
    return ""


# ---------- chamadas ----------

def _custo(resp) -> float:
    u, pr = resp.usage, PRECOS.get(resp.model, {"in": 0, "out": 0})
    return ((u.prompt_tokens or 0) * pr["in"] + (u.completion_tokens or 0) * pr["out"]) / 1e6


def _chamar(agente: str, sistema: str, texto: str, fotos: list[str], max_tokens: int) -> tuple[dict, float, str]:
    conteudo = [{"type": "text", "text": texto},
                *[{"type": "image_url", "image_url": {"url": u, "detail": "high"}} for u in fotos[:MAX_FOTOS]]]
    resp = llm.create(agente, fallback=False, model="", max_tokens=max_tokens, temperature=0.1,
                      response_format={"type": "json_object"},
                      messages=[{"role": "system", "content": sistema}, {"role": "user", "content": conteudo}])
    return json.loads(resp.choices[0].message.content or "{}"), _custo(resp), resp.model


def fotos_analise(it: dict) -> tuple[list[str], int]:
    """(fotos, quantas do vendedor no fim). As fotos que o vendedor mandou pelo chat (pedido de fotos,
    classify/ralph_pedidos.py) vêm do Telegram como file_id e viram data URL aqui (a URL de arquivo do
    Telegram tem o token do bot: nunca vai para a IA)."""
    ids = ((it.get("pedido_fotos") or {}).get("fotos_vendedor") or [])[:8]
    extra = []
    if ids:
        from ..notify import telegram as tg
        if tg.configurado():
            extra = [u for u in (tg.baixar_foto_data_url(f) for f in ids) if u]
    anuncio = (it.get("fotos") or [])[:max(4, MAX_FOTOS - len(extra))]
    return anuncio + extra, len(extra)


def ficha(it: dict, fotos: list[str]) -> tuple[dict, float, str]:
    cat = (it.get("categoria") or {}).get("nome") or ""
    desc = " ".join((it.get("descricao") or "").split())[:800] or "(sem descrição)"
    return _chamar("ralph:ficha", P.FICHA_SISTEMA,
                   P.FICHA_USUARIO.format(titulo=it.get("titulo") or "", cor=it.get("cor") or "?", categoria=cat,
                                          descricao=desc),
                   fotos, 900)


def fotos_para_autenticar(fotos: list[str], f: dict, n_vendedor: int = 0) -> list[str]:
    """Só as fotos de detalhe que a ficha apontou (+ a 1ª, a peça inteira) e TODAS as do vendedor: no
    Haiku cada foto custa ~1.100 tokens, e mandar as 10 dobrava o custo da etapa (11/12/2026)."""
    if n_vendedor:
        base = [fotos[0]] + fotos[len(fotos) - n_vendedor:]
        return base[:MAX_FOTOS_AUT + 4]
    idx = []
    for n in f.get("fotos_autenticacao") or []:
        try:
            n = int(n)
        except (TypeError, ValueError):
            continue
        if 1 <= n <= len(fotos) and n not in idx:
            idx.append(n)
    if not idx:
        return fotos[:MAX_FOTOS_AUT]
    idx = ([1] if 1 not in idx else []) + idx
    return [fotos[n - 1] for n in idx[:MAX_FOTOS_AUT]]


def autenticar(it: dict, f: dict, fotos: list[str], n_vendedor: int = 0) -> tuple[dict, float, str]:
    return _chamar("ralph:autenticidade", P.AUT_SISTEMA,
                   P.AUT_USUARIO.format(titulo=it.get("titulo") or "", peca=f.get("peca"), cor=f.get("cor"),
                                        preco=preco_eur(it) or 0),
                   fotos_para_autenticar(fotos, f, n_vendedor), 2000)


# ---------- 2. regras da ficha ----------

def regra_ficha(it: dict, f: dict) -> str:
    """Motivo de descarte pela ficha ('' = segue para a autenticidade)."""
    if f.get("e_ralph_lauren") == "nao":
        return "não é Ralph Lauren (pela foto)"
    peca = f.get("peca")
    if peca not in PECAS_ACEITAS:
        return f"peça '{peca}' fora das 4"
    if f.get("feminina_ou_infantil"):
        return "feminina ou infantil (pela foto)"
    if peca == "tshirt":
        if f.get("camiseta_basica") is False or f.get("logo") == "estampa_ou_texto":
            return "t-shirt não é básica (estampa/texto)"
        if f.get("cor") not in RALPH["cores_tshirt"]:
            return f"cor {f.get('cor')} (t-shirt só preto, marinho e branco)"
    if peca in ("zip", "hoodie", "moletom_careca") and f.get("cor") not in RALPH["cores_zip_hoodie"]:
        return f"cor {f.get('cor')} ({_NOME[peca]} só preto, marinho e branco)"
    # Defeito NÃO descarta mais (cliente, 15/12/2026): só tira nota, em score().
    p = preco_eur(it)
    if p is not None and p > limite(peca) + 0.01:
        return f"preço €{p:.2f} acima do teto €{teto(peca):.1f} (+15%)"
    return ""


def score(it: dict, f: dict) -> int:
    """0–100, para ordenar o que vai ao cliente. Regras do cliente (10/12/2026)."""
    peca, tam, s = f.get("peca"), tamanho_base(it.get("tamanho")), 60
    if tam in ("S", "M"):
        s += 15
    elif peca == "quarter_zip":       # quarter zip: penalizar mais XS e G
        s -= 15
    else:
        s -= 5
    p, t = preco_eur(it), teto(peca)
    if p is not None:
        s += 15 if p <= 0.8 * t else 5 if p <= t else -10
    cor = f.get("cor")
    if peca == "quarter_zip":
        s += 10 if cor in RALPH["cores_quarter_zip_top"] else 0 if cor in RALPH["cores_quarter_zip_boas"] else -15
    if f.get("estado") == "otimo":
        s += 5
    elif f.get("estado") == "com_defeitos":
        s -= RALPH_PENALIDADE_DEFEITO
    if peca == "moletom_careca":      # entra até o cliente confirmar se "moletom" inclui sem capuz
        s -= 10
    return max(0, min(100, s))


# ponto da autenticidade → foto do cliente que ele prova que existe
_PONTO_FOTO = {"etiqueta_superior": "etiqueta_superior", "etiqueta_qr": "etiqueta_qr",
               "etiqueta_lavagem": "etiqueta_lavagem", "bordado": "logo_bordado",
               "avesso_bordado": "costura_interna_logo"}


def fotos_presentes(f: dict, a: dict) -> set[str]:
    """Foto existe se a ficha OU a autenticidade a viu (a ficha barata às vezes não acha o QR que o
    Haiku leu, 11173995786 em 11/12/2026)."""
    tem = {k for k, v in (f.get("fotos") or {}).items() if v}
    tem |= {foto for ponto, foto in _PONTO_FOTO.items()
            if (a.get("pontos") or {}).get(ponto) not in (None, "nao_visivel")}
    return tem


def decidir(f: dict, a: dict) -> tuple[str, str, list[str]]:
    """(status, motivo, fotos_faltando)."""
    tem = fotos_presentes(f, a)
    faltam = [k for k in RALPH_FOTOS_OBRIGATORIAS if k not in tem]
    ver, conf = a.get("veredito"), a.get("confianca")
    if ver == "falso" and conf in ("alta", "media"):
        return "descartado", f"falso ({conf}): {(a.get('evidencia') or '')[:160]}", faltam
    if ver == "original" and conf == "alta" and not faltam:
        return "aprovado", "", faltam
    if faltam:
        return "pedir_fotos", "faltam " + ", ".join(faltam), faltam
    if conf == "baixa":
        return "descartado", f"autenticidade {ver} com confiança baixa", faltam
    return "autenticador", f"{ver} ({conf})", faltam


# ---------- item ----------

def _defeitos(f: dict) -> list[str]:
    """Defeitos que a ficha viu, só quando ela marcou a peça como "com_defeitos" (o cliente vê no cartão)."""
    return [str(d)[:60] for d in (f.get("defeitos") or [])][:5] if f.get("estado") == "com_defeitos" else []


def analisar(it: dict) -> dict:
    """Devolve o bloco 'analise' + status. Levanta exceção se a IA falhar (item fica aguardando)."""
    an = {"analisado_em": _agora(), "custo_usd": 0.0}
    motivo = triagem(it)
    if motivo:
        return {**an, "etapa": "triagem", "status": "descartado", "motivo": motivo}
    fotos, n_vend = fotos_analise(it)
    f, c, m = ficha(it, fotos)
    an.update(custo_usd=c, ficha=f, modelo_ficha=m)
    motivo = regra_ficha(it, f)
    if motivo:
        return {**an, "etapa": "ficha", "status": "descartado", "motivo": motivo}
    sc = score(it, f)
    faltam_ficha = [k for k in RALPH_FOTOS_OBRIGATORIAS if not (f.get("fotos") or {}).get(k)]
    if sc < RALPH_AUT_SCORE_MIN and faltam_ficha and not n_vend:
        # Abaixo da nota mínima e sem as fotos: a autenticidade espera as fotos do vendedor (economia:
        # é a etapa cara). Com as 6 fotos sempre autentica.
        return {**an, "etapa": "ficha", "status": "pedir_fotos", "aut_pendente": True,
                "motivo": "faltam " + ", ".join(faltam_ficha), "fotos_faltando": faltam_ficha,
                "peca": f.get("peca"), "cor": f.get("cor"), "tecido": f.get("tecido"), "score": sc,
                "preco_eur": preco_eur(it), "defeitos": _defeitos(f)}
    a, c2, m2 = autenticar(it, f, fotos, n_vend)
    st, motivo, faltam = decidir(f, a)
    return {**an, "etapa": "autenticidade", "custo_usd": round(c + c2, 6), "autenticidade": a,
            "modelo_aut": m2, "status": st, "motivo": motivo, "fotos_faltando": faltam,
            "peca": f.get("peca"), "cor": f.get("cor"), "tecido": f.get("tecido"), "score": sc, "preco_eur": preco_eur(it),
            "defeitos": _defeitos(f)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="")
    ap.add_argument("--seco", action="store_true")
    ap.add_argument("--max", type=int, default=RALPH_ANALISE_POR_RODADA)
    a = ap.parse_args()
    if not RALPH_ANALISE:
        print("[ralph] análise desligada (RALPH_ANALISE)")
        return
    if not llm.tem_rota("ralph:ficha"):
        print("[ralph] sem OPENROUTER_API_KEY — análise não roda")
        return
    acervo = carregar()
    limite_t = (datetime.now(timezone.utc) - timedelta(hours=RALPH_ANALISE_MAX_HORAS)).isoformat()
    if a.ids:
        fila = [acervo[i] for i in a.ids.split(",") if i in acervo]
    else:
        pend = [x for x in acervo.values() if x.get("status") == AGUARDANDO]
        for x in pend:
            # com fotos do vendedor chegando pelo pedido de fotos, não expira
            if (x.get("primeiro_visto") or "") < limite_t and not (x.get("pedido_fotos") or {}).get("fotos_recebidas_em"):
                x["status"] = "expirado"
        fila = sorted((x for x in pend if x["status"] == AGUARDANDO), key=lambda x: int(x["id"]),
                      reverse=True)[:a.max]
    print(f"[ralph] {len(fila)} para analisar")
    ini, custo, cont = time.time(), 0.0, {}
    with ThreadPoolExecutor(TRABALHADORES) as ex:
        futs = {}
        for it in fila:
            futs[ex.submit(analisar, it)] = it
        for fu in as_completed(futs):
            it = futs[fu]
            if fu.cancelled():
                continue
            try:
                an = fu.result()
            except Exception as e:  # noqa: BLE001
                # Volta na próxima rodada; na 3ª falha do mesmo anúncio desiste (não gastar em loop).
                it["tentativas_ia"] = (it.get("tentativas_ia") or 0) + 1
                if it["tentativas_ia"] >= 3:
                    it["status"] = "erro_ia"
                print(f"  {it['id']} erro IA ({it['tentativas_ia']}ª): {str(e)[:120]}")
                cont["erro"] = cont.get("erro", 0) + 1
                continue
            it["status"] = an.pop("status")
            it["analise"] = an
            custo += an.get("custo_usd") or 0
            cont[it["status"]] = cont.get(it["status"], 0) + 1
            print(f"  {it['id']} {it['status']:12s} {an.get('peca') or '':13s} "
                  f"{an.get('score', ''):>3} {an.get('motivo', '')[:90]}")
            if time.time() - ini > RALPH_ANALISE_TEMPO_S:
                for fu2 in futs:
                    fu2.cancel()
    print(f"[ralph] {cont} · US${custo:.4f} · {time.time() - ini:.0f}s")
    if not a.seco:
        # relê o acervo antes de gravar? Não: coleta e análise rodam em sequência no mesmo job.
        salvar(acervo)


if __name__ == "__main__":
    main()
