"""Busca-sombra (01/12/2026): a busca aberta, só com o texto, como segunda porta de entrada.

Alguns anúncios (quase sempre de vendedor italiano ou francês) só aparecem na busca filtrada
(marca, categoria, tamanho, estado, preço) ~40 min depois de publicados, e o cliente perde a
compra (11044465759, €10, vendido 7 min depois do aviso). Em cada rodada, depois da coleta da
Espanha, a sombra abre a busca só com o texto ("sundek" / "vilebrequin"), mais novos primeiro, e:

1. anota a 1ª vez que viu cada anúncio (`aberta`) e a 1ª vez que a busca filtrada o trouxe
   (`filtrada`), em data/sombra-<marca>.json — é a medição do teste;
2. entrega para a análise (SOMBRA_ENTREGA, pedido do Daniel em 01/12/2026: "dos que viu antes,
   já jogar") o anúncio novo que a filtrada ainda não trouxe, se passar pelos MESMOS filtros da
   busca filtrada, conferidos antes de qualquer IA:
     - no cartão da busca: marca, estado, preço e, na Ville, tamanho (S–XL); no Sundek o
       tamanho fica com o pré-filtro do classify, como na busca filtrada, que não filtra tamanho;
     - na página do anúncio: a categoria do caminho ("Hombre" no Sundek, "Hombre > Ropa" na Ville).
   Entra no data/coleta*.json como os do UK (fora do histórico e do guard das fotos), com
   `fonte: "sombra"`, e segue o caminho normal: classify, e-mail, app. Quando a filtrada o
   trouxer depois, ele já está no acervo: não gasta IA de novo nem reavisa.

Nunca derruba a rodada: qualquer falha só imprime e devolve o que já tiver. Teto de 60 s na
busca e em cada anúncio aberto (scrape/vigia.py). Relatório: python -m src.build.sombra_relatorio.
Para desligar a entrega: SOMBRA_ENTREGA = False; para desligar tudo: SOMBRA = False.

Teste do vinted.it e do vinted.fr (30/12/2026, pedido do Daniel). Anúncio de vendedor italiano ou
francês às vezes só aparece na busca da Espanha ~40 min depois de publicado, e vende antes (Sundek
11338691602, 27/12). Depois da busca aberta da Espanha, a sombra abre a mesma busca no vinted.it e
no vinted.fr e só ANOTA a 1ª vez que viu cada anúncio lá (`aberta_it`, `aberta_fr`), sem entregar
nada para a análise. Comparando com `aberta` (vinted.es) dá para saber se esses anúncios aparecem
antes lá. Se aparecerem, a entrega pode passar a usar essas buscas, com o link do vinted.es (o
número do anúncio é o mesmo e a página abre na Espanha). Para desligar: SOMBRA_OUTROS = {}.
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus

from ..config import SUNDEK, TETO_ANUNCIO_S, VILEBREQUIN, VINTED
from . import vigia
from .espera import CATALOGO, esperar

SOMBRA = True
SOMBRA_ENTREGA = True
SOMBRA_OUTROS = {"it": "https://www.vinted.it", "fr": "https://www.vinted.fr"}  # só medição
MAX_ABRIR = 4          # anúncios abertos por rodada (normal: 0 ou 1; o resto a filtrada pega)
GUARDA_DIAS = 10
DATA = Path(__file__).resolve().parent.parent.parent / "data"

# Mesmos critérios das URLs filtradas (sources/vinted.py e sources/vinted_ville.py).
FILTROS = {
    "sundek": {"marca": SUNDEK["marca"], "estados": set(SUNDEK["status_ids_vinted"]),
               "preco": (SUNDEK["preco_min"], SUNDEK["preco_max"]), "tamanhos": None,
               "categoria": VINTED["catalog_id_hombre"]},
    "ville": {"marca": VILEBREQUIN["marca"], "estados": set(VILEBREQUIN["status_ids_vinted"]),
              "preco": (VILEBREQUIN["preco_min"], VILEBREQUIN["preco_max"]),
              "tamanhos": set(VILEBREQUIN["size_ids_vinted"]),
              "categoria": VINTED["catalog_id_banho_hombre"]},
}

# Cartões da grade (sem o "armário em destaque", como em sources/vinted._extrair_urls_pagina).
_JS_CARTOES = """() => {
  const out = [], vistos = new Set();
  for (const a of document.querySelectorAll('a[href*="/items/"]')) {
    if (a.closest('[data-testid^="closet-promotion"]')) continue;
    const m = a.href.match(/\\/items\\/(\\d+)/);
    if (!m || vistos.has(m[1])) continue;
    vistos.add(m[1]);
    const q = (s) => document.querySelector('[data-testid="product-item-id-' + m[1] + s + '"]');
    out.push({id: m[1], url: a.href.split('?')[0],
              alt: q('--image--img')?.getAttribute('alt') || '',
              preco: q('--price-text')?.textContent || ''});
  }
  return out;
}"""

# Ids das categorias no caminho do anúncio ("Hombre > Ropa > Bañadores").
_JS_CATEGORIAS = """() => Array.from(document.querySelectorAll(
    'a[href*="referrer=item-crumbs"], [data-testid="breadcrumb"] a, a[data-testid="breadcrumb"]'))
  .map(a => (a.getAttribute('href') || '').match(/\\/catalog\\/(\\d+)/)).filter(Boolean).map(m => +m[1])"""


def url_aberta(texto: str) -> str:
    return f'{VINTED["es_base_url"]}/catalog?search_text={quote_plus(texto)}&order=newest_first'


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", "_", s.strip().lower())


def _euro(txt: str) -> float | None:
    """"12,00 €" / "1.250,00 €" → 12.0 / 1250.0."""
    m = re.search(r"(\d[\d.]*,\d{2}|\d+)", (txt or "").replace("\xa0", " "))
    if not m:
        return None
    try:
        return float(m.group(1).replace(".", "").replace(",", "."))
    except ValueError:
        return None


def ler_cartao(c: dict) -> dict:
    """Campos do texto alternativo da foto do cartão: "<título>, marca: X, estado: Y, tamaño: Z,
    12.00 €, 13.30 €" (título pode ter vírgula; os rótulos não). Preço vem do texto do cartão.
    Rótulo sem diferença de maiúscula: até 02/12/2026 ~10h55 BRT o Vinted escrevia "Marca:" e
    depois passou a "marca:" (a sombra recusou tudo por "marca None" até a correção). Vale a
    última ocorrência, porque o título vem antes e pode ter "marca: ..." no meio."""
    alt = c.get("alt") or ""

    def campo(rot: str) -> str | None:
        achados = re.findall(rf"\b{rot}:\s*([^,]+)", alt, re.I)
        return achados[-1].strip() if achados else None

    return {"marca": campo("marca"), "estado": campo("estado"),
            "talla": campo("tamaño") or campo("talla") or campo("size"),
            "preco": _euro(c.get("preco") or "")}


def passa_cartao(c: dict, f: dict) -> str | None:
    """None se o cartão passa pelos filtros da busca filtrada; senão, o motivo."""
    d = ler_cartao(c)
    if _norm(d["marca"] or "") != _norm(f["marca"]):
        return f"marca {d['marca']}"
    if _norm(d["estado"] or "") not in f["estados"]:
        return f"estado {d['estado']}"
    lo, hi = f["preco"]
    if d["preco"] is None or not (lo <= d["preco"] <= hi):
        return f"preço {d['preco']}"
    # Infantil fica fora da categoria "Hombre" da busca filtrada: corta já no cartão.
    if re.search(r"\b(años|meses|anos|mois|ans|years?|months?)\b", d["talla"] or "", re.I):
        return f"tamanho {d['talla']}"
    if f["tamanhos"] is not None:
        t = (d["talla"] or "").strip().upper()
        if re.split(r"[\s/|(]", t)[0] not in f["tamanhos"]:
            return f"tamanho {d['talla']}"
    return None


def _ler_registro(arq: Path) -> dict:
    try:
        reg = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}
    except Exception:  # noqa: BLE001 — arquivo corrompido: recomeça
        reg = {}
    if reg and "aberta" not in reg:  # formato da 1ª versão (só medição): {id: hora}
        reg = {"aberta": reg}
    for k in ("aberta", "filtrada", "entregues", *(f"aberta_{p}" for p in SOMBRA_OUTROS)):
        reg.setdefault(k, {})
    return reg


def medir_outros(page, texto: str, reg: dict, agora: str, marca_nav: str | None) -> None:
    """Teste de 30/12/2026: a mesma busca aberta no vinted.it e no vinted.fr, só anotando em
    reg["aberta_<país>"] a 1ª vez que viu cada anúncio. Não entrega nada. Nunca levanta erro.
    Se o teto matar o navegador, para (é o último passo do navegador na rodada)."""
    for pais, base in SOMBRA_OUTROS.items():
        chave = f"aberta_{pais}"
        try:
            with vigia.Teto(TETO_ANUNCIO_S, marca_nav) as teto:
                page.goto(f"{base}/catalog?search_text={quote_plus(texto)}&order=newest_first",
                          wait_until="domcontentloaded", timeout=30000)
                esperar(page, CATALOGO, teto_ms=10000)
                page.wait_for_timeout(1500)
                ids = [c["id"] for c in page.evaluate(_JS_CARTOES)]
        except Exception as e:  # noqa: BLE001
            print(f"[sombra {pais}] falhou: {str(e)[:150]}")
            if teto.estourou:
                return
            continue
        if teto.estourou:
            print(f"[sombra {pais}] travou e passou de {TETO_ANUNCIO_S} s; fica para a próxima rodada")
            return
        novos = [i for i in ids if i not in reg[chave]]
        for i in novos:
            reg[chave][i] = agora
        antes = [i for i in novos if i not in reg["aberta"]]
        print(f"[sombra {pais}] busca aberta '{texto}' no vinted.{pais}: {len(ids)} anúncios, {len(novos)} novos"
              + (f", {len(antes)} ainda não vistos no vinted.es: {', '.join(antes[:5])}" if antes else ""))


def coletar(page, marca: str, texto: str, acervo: Path, ids_filtrada: set[str],
            marca_nav: str | None) -> list[dict]:
    """Roda a sombra na `page` (no fim da coleta da Espanha; o navegador pode morrer pelo teto).
    `ids_filtrada`: ids que a busca filtrada trouxe nesta rodada. Devolve os anúncios a juntar
    à coleta (com `fonte: "sombra"`). Nunca levanta erro."""
    if not SOMBRA:
        return []
    from ..sources.vinted_uk import ids_conhecidos
    from .extract import extract_item

    arq = DATA / f"sombra-{marca}.json"
    f = FILTROS[marca]
    entregar: list[dict] = []
    try:
        with vigia.Teto(TETO_ANUNCIO_S, marca_nav) as teto:
            page.goto(url_aberta(texto), wait_until="domcontentloaded", timeout=30000)
            esperar(page, CATALOGO, teto_ms=10000)  # era networkidle de até 10 s (scrape/espera.py)
            page.wait_for_timeout(1500)
            cartoes = page.evaluate(_JS_CARTOES)
        if teto.estourou:
            print(f"[sombra] travou e passou de {TETO_ANUNCIO_S} s; fica para a próxima rodada")
            return []
    except Exception as e:  # noqa: BLE001
        print(f"[sombra] falhou: {str(e)[:150]}")
        return []

    reg = _ler_registro(arq)
    agora = datetime.now(timezone.utc).isoformat()
    novos = [c for c in cartoes if c["id"] not in reg["aberta"]]
    for c in novos:
        reg["aberta"][c["id"]] = agora
    for i in ids_filtrada:
        reg["filtrada"].setdefault(str(i), agora)
    print(f"[sombra] busca aberta '{texto}': {len(cartoes)} anúncios, {len(novos)} novos")

    try:
        if SOMBRA_ENTREGA and novos:
            filtrada_agora = {str(i) for i in ids_filtrada}
            passam = []
            for c in novos:
                if c["id"] in filtrada_agora:
                    continue
                motivo = passa_cartao(c, f)
                print(f"    [sombra] {c['id']}: " + (f"fora ({motivo})" if motivo else "passa nos filtros do cartão"))
                if not motivo:
                    passam.append(c)
            # O acervo (dezenas de MB) só é lido quando algum cartão passa.
            conhecidos = ids_conhecidos(acervo) if passam else set()
            candidatos = []
            for c in passam:
                if c["id"] in conhecidos:
                    print(f"    [sombra] {c['id']}: já está no acervo")
                else:
                    candidatos.append(c)
            if len(candidatos) > MAX_ABRIR:
                print(f"    [sombra] {len(candidatos)} candidatos; abrindo {MAX_ABRIR} (o resto fica com a busca filtrada)")
            for c in candidatos[:MAX_ABRIR]:
                with vigia.Teto(TETO_ANUNCIO_S, marca_nav) as teto:
                    try:
                        item = extract_item(page, c["url"])
                        cats = page.evaluate(_JS_CATEGORIAS)
                    except Exception as e:  # noqa: BLE001
                        print(f"    [sombra] {c['id']}: ERRO ao abrir: {str(e)[:120]}")
                        item, cats = None, []
                if teto.estourou:
                    print(f"    [sombra] travou em {c['id']}; o resto fica para a próxima rodada")
                    break
                if item is None:
                    continue
                if f["categoria"] not in cats:
                    print(f"    [sombra] {c['id']}: fora (categoria {cats or 'não lida'})")
                    continue
                item["fonte"] = "sombra"
                reg["entregues"][c["id"]] = agora
                entregar.append(item)
                print(f"    [sombra] {c['id']}: ENTRA na análise — {item.get('titulo')} — {item.get('preco')} · "
                      f"{item.get('tamanho')} · {item.get('estado')} · {item.get('upload')}")
    except Exception as e:  # noqa: BLE001
        print(f"[sombra] falhou na entrega: {str(e)[:150]}")
    try:
        medir_outros(page, texto, reg, agora, marca_nav)
    except Exception as e:  # noqa: BLE001
        print(f"[sombra] falhou no vinted.it/.fr: {str(e)[:150]}")
    finally:
        try:
            corte = (datetime.now(timezone.utc) - timedelta(days=GUARDA_DIAS)).isoformat()
            reg = {k: {i: t for i, t in v.items() if t >= corte} for k, v in reg.items()}
            arq.write_text(json.dumps(reg, indent=0, sort_keys=True), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            print(f"[sombra] não gravou o registro: {str(e)[:150]}")
    if entregar:
        print(f"[sombra] {len(entregar)} anúncio(s) entregue(s) para a análise antes da busca filtrada")
    return entregar
