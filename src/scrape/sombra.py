"""Busca-sombra (teste pedido em 01/12/2026): o anúncio aparece antes numa busca mais aberta?

Alguns anúncios (quase sempre de vendedor italiano ou francês) só aparecem na busca filtrada
~40 min depois de publicados, e o cliente perde a compra. Para testar se é o filtro (marca,
tamanho, categoria, estado, preço) que atrasa, cada rodada também abre a busca só com o texto
("sundek" / "vilebrequin"), mais novos primeiro, e anota a hora em que viu cada anúncio pela
primeira vez em data/sombra-<marca>.json ({id: hora ISO}).

Só registra: não abre anúncio, não classifica, não manda e-mail. O relatório que compara com o
`primeiro_visto` do acervo está em src/build/sombra_relatorio.py. Para desligar: SOMBRA = False.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus

from ..config import TETO_ANUNCIO_S, VINTED
from ..sources.vinted import _extrair_urls_pagina
from . import vigia

SOMBRA = True
DATA = Path(__file__).resolve().parent.parent.parent / "data"
GUARDA_DIAS = 10


def url_aberta(texto: str) -> str:
    return f'{VINTED["es_base_url"]}/catalog?search_text={quote_plus(texto)}&order=newest_first'


def registrar(page, marca: str, texto: str, marca_nav: str | None) -> None:
    """Abre a busca aberta na `page` e grava os ids novos. Nunca levanta erro: falhar aqui não
    pode derrubar a rodada. Chamar no fim da coleta (o navegador pode morrer pelo teto)."""
    if not SOMBRA:
        return
    arq = DATA / f"sombra-{marca}.json"
    try:
        with vigia.Teto(TETO_ANUNCIO_S, marca_nav) as teto:
            page.goto(url_aberta(texto), wait_until="domcontentloaded", timeout=30000)
            try:
                page.wait_for_load_state("networkidle", timeout=10000)
            except Exception:  # noqa: BLE001
                pass
            page.wait_for_timeout(1500)
            urls = _extrair_urls_pagina(page)
        if teto.estourou:
            print(f"[sombra] travou e passou de {TETO_ANUNCIO_S} s; fica para a próxima rodada")
            return
    except Exception as e:  # noqa: BLE001
        print(f"[sombra] falhou: {str(e)[:150]}")
        return

    ids = [u.rstrip("/").split("/items/")[-1].split("-")[0] for u in urls if "/items/" in u]
    ids = [i for i in ids if i.isdigit()]
    agora = datetime.now(timezone.utc)
    try:
        reg = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}
    except Exception:  # noqa: BLE001 — arquivo corrompido: recomeça
        reg = {}
    novos = [i for i in ids if i not in reg]
    for i in novos:
        reg[i] = agora.isoformat()
    corte = (agora - timedelta(days=GUARDA_DIAS)).isoformat()
    reg = {k: v for k, v in reg.items() if v >= corte}
    arq.write_text(json.dumps(reg, indent=0, sort_keys=True), encoding="utf-8")
    print(f"[sombra] busca aberta '{texto}': {len(ids)} anúncios, {len(novos)} novos (registro: {len(reg)})")
