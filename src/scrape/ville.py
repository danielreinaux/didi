"""Coleta de Vilebrequin no Vinted.

Uso:
    python -m src.scrape_ville                  # browser visível
    HEADLESS=true python -m src.scrape_ville    # silencioso
"""
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from ..utils.browser import abrir_sessao_vinted
from ..config import MAX_ITEMS_POR_RODADA, TETO_ANUNCIO_S, VINTED_UK
from . import enxuta, sombra, vigia
from .espera import CATALOGO, esperar
from .extract import extract_item
from .guard import checar_fotos
from ..sources.vinted import listar_urls_items
from ..sources.vinted_ville import montar_url_ville_hombre
from ..sources import vinted_uk

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "data"
SHOTS = DATA / "screenshots"


def main() -> None:
    DATA.mkdir(exist_ok=True)
    SHOTS.mkdir(exist_ok=True)

    print("=== Didi · radar Vilebrequin (Vinted) ===\n")
    t0 = time.time()

    with sync_playwright() as p:
        print("[1] Abrindo sessão (vinted.pt → Espanha → cookies)")
        marca_nav = vigia.nova_marca()
        browser, _, page = abrir_sessao_vinted(p, marca_nav)

        url = montar_url_ville_hombre()
        print(f"[2] Catálogo filtrado:\n    {url}")
        page.goto(url, wait_until="domcontentloaded")
        esperar(page, CATALOGO, teto_ms=15000)  # era networkidle de até 15 s (scrape/espera.py)
        page.wait_for_timeout(2500)

        try:
            if page.locator('text="Where do you live?"').is_visible(timeout=2000):
                page.locator('text=España').first.click()
                page.wait_for_timeout(1000)
        except Exception:
            pass

        page.screenshot(path=str(SHOTS / "00-catalogo-ville.png"))

        # Preço de cada cartão da busca, para não abrir o que já está analisado e não mudou
        # (scrape/enxuta.py). Lido antes da listagem, com a 1ª página da busca na tela.
        completa = enxuta.rodada_completa()
        precos = {} if completa else enxuta.precos_cartoes(page)
        acervo_ok = {} if completa else enxuta.conhecidos(DATA / "coleta-ville-classificada.json")

        print(f"[3] Listando até {MAX_ITEMS_POR_RODADA} URLs de items...")
        urls = listar_urls_items(page, MAX_ITEMS_POR_RODADA)
        if not urls:
            # Busca filtrada sem nenhum anúncio não existe no mundo real (sempre há centenas):
            # é página de erro/bloqueio do Vinted ou seletor quebrado. Tenta mais uma vez; se
            # continuar vazia, a rodada termina vermelha no fim do job (enxuta.avisar_busca_vazia).
            print("    busca veio vazia — recarregando a página uma vez")
            try:
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                if not completa:
                    precos = enxuta.precos_cartoes(page)
                urls = listar_urls_items(page, MAX_ITEMS_POR_RODADA)
            except Exception as e:  # noqa: BLE001
                print(f"    recarregar falhou: {str(e)[:120]}")
        busca_vazia = not urls
        # Repescagem (scrape/enxuta.py, 11/12/2026): abaixo do topo, o que nunca entrou no acervo.
        if urls:
            urls = urls + enxuta.repescar(page, urls, DATA / "coleta-ville-classificada.json")
        print(f"    {len(urls)} URLs.\n")
        if not completa:
            print(f"    rodada enxuta: abre só os anúncios novos ou com preço mudado "
                  f"({len(precos)} preços lidos nos cartões, {len(acervo_ok)} analisados no acervo)\n")

        print("[4] Extraindo dados de cada item")
        out = DATA / "coleta-ville.json"
        coletados = []

        reaproveitados = 0
        for i, u in enumerate(urls):
            idx = f"{i + 1:02d}"
            copia = None if completa else enxuta.reaproveitar(u, acervo_ok, precos)
            if copia is not None:
                coletados.append(copia)
                reaproveitados += 1
                continue
            print(f"    [{i + 1}/{len(urls)}] {u}")
            # Teto por anúncio (scrape/vigia.py), como no Sundek.
            with vigia.Teto(TETO_ANUNCIO_S, marca_nav) as teto:
                try:
                    item = extract_item(page, u)
                    page.screenshot(path=str(SHOTS / f"ville-{idx}.png"))
                    print(
                        f"        {item['titulo']} — {item['preco']} · "
                        f"{item['tamanho']} · {item['estado']} · {item['cor']}"
                    )
                    coletados.append(item)
                except Exception as e:
                    msg = str(e)[:120]
                    print(f"        ERRO: {msg}")
                    coletados.append({"url": u, "erro": str(e)})

            if teto.estourou:
                print(f"        TRAVOU: passou de {TETO_ANUNCIO_S} s neste anúncio; navegador fechado à força "
                      "(o anúncio entra na rodada seguinte). Reabrindo o navegador.")
                try:
                    marca_nav = vigia.nova_marca()
                    browser, _, page = abrir_sessao_vinted(p, marca_nav)
                except Exception as e:  # noqa: BLE001
                    print(f"        não reabriu ({str(e)[:120]}) — fim da coleta desta rodada")
                    break

            if (i + 1) % 20 == 0:
                out.write_text(json.dumps(coletados, indent=2, ensure_ascii=False), encoding="utf-8")

        out.write_text(json.dumps(coletados, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n[5] {len(coletados)} itens salvos em data/coleta-ville.json"
              + (f" ({reaproveitados} sem abrir: já analisados, mesmo preço)" if reaproveitados else ""))

        # [5b] Vinted UK: só os anúncios ainda não vistos, depois da Espanha (sources/vinted_uk.py).
        #      Ficam fora do guard abaixo, que continua só com a Espanha.
        uk: list[dict] = []
        if VINTED_UK:
            uk = vinted_uk.coletar(browser, montar_url_ville_hombre(vinted_uk.BASE_URL, vinted_uk.MOEDA),
                                   DATA / "coleta-ville-classificada.json", {c.get("id") for c in coletados},
                                   marca_nav=marca_nav)
            if uk:
                out.write_text(json.dumps(coletados + uk, indent=2, ensure_ascii=False), encoding="utf-8")
                print(f"    {len(coletados) + len(uk)} itens em data/coleta-ville.json ({len(uk)} do UK)")
        # [5c] Busca-sombra (scrape/sombra.py, 01/12/2026): a busca só com o texto entrega para a
        #      análise o anúncio novo que a filtrada ainda não trouxe (mesmos filtros, conferidos
        #      antes da IA). Fica fora do histórico e do guard, como o UK. Nunca derruba a rodada.
        extra = sombra.coletar(page, "ville", "vilebrequin", DATA / "coleta-ville-classificada.json",
                               {str(c["id"]) for c in coletados if c.get("id")}, marca_nav)
        if extra:
            out.write_text(json.dumps(coletados + uk + extra, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"    {len(coletados) + len(uk) + len(extra)} itens em data/coleta-ville.json "
                  f"({len(extra)} da busca aberta)")

        # Guard-rail: se a extração de fotos quebrou, falha o step (ver guard.py).
        # Vem DEPOIS do save (e do histórico) pra não perder o que já foi coletado.
        # Só os abertos nesta rodada: a cópia do acervo sempre tem foto e esconderia um seletor
        # quebrado (scrape/enxuta.py; as rodadas completas dão a amostra de 20).
        checar_fotos([c for c in coletados if not c.get("reaproveitado")], "ville")

        print(f"\n    duração total: {time.time() - t0:.1f}s")

        try:
            browser.close()
        except Exception:  # noqa: BLE001 — navegador já fechado à força pelo teto
            pass

        if busca_vazia:
            enxuta.avisar_busca_vazia("Ville")


if __name__ == "__main__":
    main()
