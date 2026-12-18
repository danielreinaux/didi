"""Coleta de Ralph Lauren no Vinted (10/12/2026, semana 1 do projeto Ralph Lauren).

Uso:
    HEADLESS=true python -m src.scrape.ralph

A cada rodada, para cada site (config.RALPH["sites"]) e cada busca (t-shirt e malha):
  1. abre a busca filtrada (marca, categoria de homem, tamanho XS–L, estado, preço) e lê os cartões;
  2. anúncio já no acervo: só renova `ultimo_visto` e o preço do cartão;
  3. anúncio novo: passa pelo filtro dos cartões (classify/ralph_filtro.py). Reprovado entra no
     acervo só com os dados do cartão e o motivo (`descartado_cartao`), sem abrir;
  4. aprovado: abre a página (extract_item), no máximo RALPH_MAX_ABRIR por rodada, os mais novos
     primeiro, com pausa entre aberturas. O resto fica para a rodada seguinte.
Os abertos ficam com status `aguardando_analise` até a análise por IA existir (semanas 2–3).

Arquivos (só este job escreve):
  data/ralph/acervo.json  — tudo que já foi visto (abertos completos + reprovados no cartão)
  data/ralph/coleta.json  — os abertos nesta rodada
"""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

from ..classify.ralph_filtro import filtrar_cartao, peca_provavel
from ..config import RALPH, RALPH_ATIVA, RALPH_MAX_ABRIR, RALPH_PAUSA_S, TETO_ANUNCIO_S
from ..sources import vinted_ralph, vinted_uk
from ..utils.browser import abrir_sessao_vinted
from . import enxuta, vigia
from .espera import CATALOGO, esperar
from .extract import extract_item

ROOT = Path(__file__).resolve().parent.parent.parent
PASTA = ROOT / "data" / "ralph"
ACERVO = PASTA / "acervo.json"
COLETA = PASTA / "coleta.json"
# Reprovados no cartão saem do acervo depois de tantos dias sem aparecer na busca (só servem para
# não reavaliar o mesmo cartão e para a contagem do relatório).
PODA_CARTAO_DIAS = 14
# Anúncios abertos (15/12/2026): o acervo guardava todos para sempre e crescia ~7 MB por dia (29 MB em
# 4 dias), o que passaria do limite de 100 MB por arquivo do GitHub por volta de 25/12. Os que já
# terminaram sem pedido de fotos (descartado, expirado, erro_ia, aguardando sem análise, e pedir_fotos
# que não virou pedido: metade dos analisados) ficam inteiros por COMPACTA_DIAS; depois só com o
# essencial para relatório e histórico (~0,5 KB em vez de ~2 KB); e saem depois de PODA_ABERTO_DIAS sem
# aparecer na busca. Aprovado e autenticador ficam inteiros e saem depois de PODA_BONS_DIAS; quem tem
# pedido de fotos fica sempre (são no máximo ~15 por dia).
COMPACTA_DIAS = 1
PODA_ABERTO_DIAS = 7
PODA_BONS_DIAS = 30
_TERMINADOS = {"descartado", "expirado", "erro_ia", "aguardando_analise", "pedir_fotos"}
_ESSENCIAL = ("id", "url", "titulo", "site", "preco", "preco_total", "tamanho", "cor", "estado", "busca",
              "peca_provavel", "categoria", "status", "motivo", "primeiro_visto", "ultimo_visto",
              "fotos_count")
_ANALISE_ESSENCIAL = ("analisado_em", "etapa", "motivo", "custo_usd", "peca", "cor", "score")
RENOVA_MIN = 30

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36")

# Breadcrumb e marca da página do anúncio: a categoria do Vinted ajuda a separar zip-up de hoodie
# e o id da marca confirma 88/4273 (o seletor de marca do extract_item nem sempre acha).
_JS_CRUMBS = """() => {
  const hs = Array.from(document.querySelectorAll('a[href*="/catalog/"]'))
    .map(a => [a.getAttribute('href') || '', (a.textContent || '').trim()]);
  const brand = hs.map(h => h[0].match(/\\/brand\\/(\\d+)-([^?]*)/)).find(Boolean);
  const cats = hs.filter(h => /^\\/catalog\\/\\d+-/.test(h[0]) && !h[0].includes('/brand/'))
    .map(h => [parseInt(h[0].match(/^\\/catalog\\/(\\d+)/)[1]), h[1]]);
  return {brand_id: brand ? parseInt(brand[1]) : null, brand_slug: brand ? brand[2] : null, cats};
}"""


# Descrição do vendedor (15/12/2026): a proposta diz que a análise usa fotos E descrição (defeito,
# idade, "réplica" costumam estar só no texto). Fica no bloco itemprop; o JSON-LD é a reserva.
_JS_DESC = """() => {
  const e = document.querySelector('[itemprop="description"]');
  if (e && e.innerText.trim()) return e.innerText;
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    try { const j = JSON.parse(s.textContent); if (j && j.description) return j.description; } catch (err) {}
  }
  return null;
}"""


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def carregar_acervo() -> dict[str, dict]:
    try:
        return {str(x["id"]): x for x in json.loads(ACERVO.read_text(encoding="utf-8")) if x.get("id")}
    except FileNotFoundError:
        return {}


def _enxugar(x: dict) -> dict:
    y = {k: x[k] for k in _ESSENCIAL if k in x}
    if x.get("analise"):
        y["analise"] = {k: x["analise"][k] for k in _ANALISE_ESSENCIAL if k in x["analise"]}
    y["compacto"] = True
    return y


def podar(acervo: dict[str, dict], agora: datetime | None = None) -> list[dict]:
    """O que fica no acervo (ver PODA_CARTAO_DIAS, COMPACTA_DIAS e PODA_ABERTO_DIAS)."""
    agora = agora or datetime.now(timezone.utc)
    lim_cartao = (agora - timedelta(days=PODA_CARTAO_DIAS)).isoformat()
    lim_compacta = (agora - timedelta(days=COMPACTA_DIAS)).isoformat()
    lim_aberto = (agora - timedelta(days=PODA_ABERTO_DIAS)).isoformat()
    lim_bons = (agora - timedelta(days=PODA_BONS_DIAS)).isoformat()
    vivos = []
    for x in acervo.values():
        st, visto = x.get("status"), x.get("ultimo_visto") or x.get("primeiro_visto") or ""
        if st == "descartado_cartao":
            if visto >= lim_cartao:
                vivos.append(x)
            continue
        if x.get("pedido_fotos"):
            vivos.append(x)
            continue
        if st in _TERMINADOS:
            if visto < lim_aberto:
                continue
            if (x.get("primeiro_visto") or "") < lim_compacta and not x.get("compacto"):
                x = _enxugar(x)
        elif visto < lim_bons:      # aprovado, autenticador
            continue
        vivos.append(x)
    return vivos


def salvar(acervo: dict[str, dict], coletados: list[dict]) -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    vivos = podar(acervo)
    vivos.sort(key=lambda x: int(x["id"]), reverse=True)
    # Uma linha por anúncio: diff de commit legível e ~25% menor que com indent.
    ACERVO.write_text("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in vivos) + "\n]\n",
                      encoding="utf-8")
    COLETA.write_text(json.dumps(coletados, indent=1, ensure_ascii=False), encoding="utf-8")


def _abrir_busca(page, url: str) -> list[dict]:
    page.goto(url, wait_until="domcontentloaded")
    esperar(page, CATALOGO, teto_ms=15000)  # era networkidle de até 15 s (scrape/espera.py)
    page.wait_for_timeout(2000)
    return vinted_ralph.ler_cartoes(page)


def _rate_limited(page) -> bool:
    try:
        return "rate limited" in (page.title() or "").lower() or \
            page.locator('text="You are rate limited"').count() > 0
    except Exception:  # noqa: BLE001
        return False


def _pagina_uk(browser):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-GB", user_agent=_UA)
    page = ctx.new_page()
    page.goto(vinted_ralph.SITES["uk"]["base"], wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    for sel in ("#onetrust-accept-btn-handler", 'button:has-text("Accept all")'):
        try:
            b = page.locator(sel).first
            if b.is_visible(timeout=1500):
                b.click()
                break
        except Exception:  # noqa: BLE001
            pass
    return page


def _completar(item: dict, page, site: str, busca: str, card: dict) -> dict:
    if site == "uk":
        vinted_uk.converter(item)
    else:
        item["site"] = "es"
    try:
        extra = page.evaluate(_JS_CRUMBS) or {}
    except Exception:  # noqa: BLE001
        extra = {}
    try:
        desc = page.evaluate(_JS_DESC)
    except Exception:  # noqa: BLE001
        desc = None
    item["descricao"] = (desc or "").strip()[:1500] or None
    cats = extra.get("cats") or []
    item["marca_id_vinted"] = extra.get("brand_id")
    item["categoria"] = {"id": cats[-1][0], "nome": cats[-1][1]} if cats else None
    item["busca"] = busca
    titulo = item.get("titulo") or card.get("titulo_slug") or ""
    peca = peca_provavel(titulo, busca)
    if peca == "indefinido" and item["categoria"]:
        # Pelo título não deu: a categoria do Vinted desempata (zip-through → zip; hoodies → hoodie).
        peca = {1812: "zip", 267: "hoodie"}.get(item["categoria"]["id"], "indefinido")
    item["peca_provavel"] = peca
    item["cartao"] = {k: card.get(k) for k in ("marca", "tamanho", "estado", "preco_txt")}
    item["status"] = "aguardando_analise"
    return item


def main() -> None:
    if not RALPH_ATIVA:
        print("Ralph Lauren desligada (config.RALPH_ATIVA = False)")
        return
    print("=== Didi · radar Ralph Lauren (Vinted) — coleta ===\n")
    t0 = time.time()
    acervo = carregar_acervo()
    agora = _agora()
    renova_antes = (datetime.now(timezone.utc) - timedelta(minutes=RENOVA_MIN)).isoformat()
    fila: list[tuple[str, str, dict]] = []
    contagem: dict[str, int] = {}
    buscas_vazias: list[str] = []
    coletados: list[dict] = []

    with sync_playwright() as p:
        marca_nav = vigia.nova_marca()
        browser, _, page_es = abrir_sessao_vinted(p, marca_nav)
        paginas = {"es": page_es}
        if "uk" in RALPH["sites"]:
            try:
                paginas["uk"] = _pagina_uk(browser)
            except Exception as e:  # noqa: BLE001 — o UK nunca derruba a Espanha
                print(f"    [UK] não abriu: {str(e)[:150]}")

        # [1] Buscas e filtro dos cartões
        for site in RALPH["sites"]:
            page = paginas.get(site)
            if page is None:
                continue
            for busca in RALPH["buscas"]:
                url = vinted_ralph.montar_url(busca, site)
                print(f"[{site}/{busca}] {url}")
                try:
                    cards = _abrir_busca(page, url)
                    if not cards:
                        print("    busca veio vazia — recarregando uma vez")
                        page.reload(wait_until="domcontentloaded")
                        page.wait_for_timeout(4000)
                        cards = vinted_ralph.ler_cartoes(page)
                except Exception as e:  # noqa: BLE001
                    print(f"    busca falhou: {str(e)[:150]}")
                    cards = []
                if not cards:
                    buscas_vazias.append(f"{site}/{busca}")
                    continue
                novos = reprov = 0
                for card in cards:
                    rid = card["id"]
                    velho = acervo.get(rid)
                    if velho is not None:
                        # Renova no máximo a cada RENOVA_MIN: sem isso o acervo mudaria em toda rodada
                        # e cada rodada viraria um commit do arquivo inteiro.
                        if (velho.get("ultimo_visto") or "") < renova_antes:
                            velho["ultimo_visto"] = agora
                        if card.get("preco_txt") and card["preco_txt"] != (velho.get("cartao") or {}).get("preco_txt"):
                            velho.setdefault("cartao", {})["preco_txt"] = card["preco_txt"]
                            velho["preco_mudou_em"] = agora
                        continue
                    ok, motivo = filtrar_cartao(card, busca, site)
                    if not ok:
                        reprov += 1
                        acervo[rid] = {"id": rid, "url": card["url"], "site": site, "busca": busca,
                                       "titulo_slug": card["titulo_slug"],
                                       "cartao": {k: card.get(k) for k in ("marca", "tamanho", "estado", "preco_txt")},
                                       "status": "descartado_cartao", "motivo": motivo,
                                       "primeiro_visto": agora, "ultimo_visto": agora}
                        contagem[motivo.split(" ")[0]] = contagem.get(motivo.split(" ")[0], 0) + 1
                        continue
                    novos += 1
                    fila.append((site, busca, card))
                print(f"    {len(cards)} cartões · {novos} novos para abrir · {reprov} reprovados no cartão")

        # [2] Abre os aprovados, os mais novos primeiro (id do Vinted cresce com o tempo)
        fila.sort(key=lambda x: int(x[2]["id"]), reverse=True)
        print(f"\n[abrir] {len(fila)} na fila; abrindo até {RALPH_MAX_ABRIR}")
        for i, (site, busca, card) in enumerate(fila[:RALPH_MAX_ABRIR]):
            page = paginas[site]
            print(f"    [{i + 1}] {site} {card['url']}")
            with vigia.Teto(TETO_ANUNCIO_S, marca_nav) as teto:
                try:
                    item = extract_item(page, card["url"])
                    if _rate_limited(page) or not item.get("titulo") or "rate limited" in (item.get("titulo") or "").lower():
                        print("        Vinted respondeu 'rate limited' — o resto fica para a próxima rodada")
                        break
                    item = _completar(item, page, site, busca, card)
                    item["primeiro_visto"] = item["ultimo_visto"] = agora
                    acervo[item["id"]] = item
                    coletados.append(item)
                    print(f"        {item['titulo']} — {item['preco']} · {item['tamanho']} · {item['estado']} · "
                          f"{item['peca_provavel']} · cat {(item['categoria'] or {}).get('nome')} · "
                          f"marca {item['marca_id_vinted']} · {item['fotos_count']} fotos")
                except Exception as e:  # noqa: BLE001
                    print(f"        ERRO: {str(e)[:120]}")
            if teto.estourou:
                print(f"        TRAVOU: passou de {TETO_ANUNCIO_S} s; o resto fica para a próxima rodada")
                break
            time.sleep(RALPH_PAUSA_S)

        try:
            browser.close()
        except Exception:  # noqa: BLE001
            pass

    salvar(acervo, coletados)
    sem_foto = sum(1 for x in coletados if not x.get("fotos"))
    print(f"\n[fim] {len(coletados)} abertos ({sem_foto} sem foto), {max(0, len(fila) - RALPH_MAX_ABRIR)} "
          f"ficaram para a próxima, reprovados no cartão por motivo: {contagem}")
    print(f"    acervo: {len(acervo)} anúncios · duração {time.time() - t0:.0f}s")
    if coletados and sem_foto * 2 > len(coletados):
        print("::warning::[Ralph] mais da metade dos anúncios abertos veio sem foto — conferir o extract_item")
    if buscas_vazias:
        print(f"::warning::[Ralph] buscas vazias: {', '.join(buscas_vazias)}")
        if any(b.startswith("es/") for b in buscas_vazias):
            enxuta.avisar_busca_vazia("Ralph Lauren")


if __name__ == "__main__":
    main()
