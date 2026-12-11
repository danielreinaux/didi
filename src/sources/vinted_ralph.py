"""Source: Vinted (vinted.es e vinted.co.uk) — filtrado para Ralph Lauren (10/12/2026).

Duas buscas por site (config.RALPH["buscas"]): t-shirt e malha (hoodie, zip-up e quarter zip).
A grade da busca já traz, em cada cartão, a marca, o tamanho, o estado e o preço; o título vem
do slug da URL. Com isso o filtro dos cartões (classify/ralph_filtro.py) descarta o óbvio sem
abrir o anúncio.
"""
import re

from ..config import RALPH, VINTED
from .vinted import faixa_de_preco

SITES = {
    "es": {"base": VINTED["es_base_url"], "moeda": "EUR"},
    "uk": {"base": VINTED["uk_base_url"], "moeda": "GBP"},
}


def montar_url(busca: str, site: str = "es") -> str:
    cfg = RALPH["buscas"][busca]
    s = SITES[site]
    parts = [f"brand_ids[]={b}" for b in RALPH["brand_ids_vinted"]]
    parts += [f"catalog_ids[]={c}" for c in cfg["catalog_ids"]]
    parts += [f"size_ids[]={sid}" for sid in RALPH["size_ids_vinted"].values()]
    parts += [f"status_ids[]={st}" for st in RALPH["status_ids_vinted"]]
    p_min, p_max = faixa_de_preco(1, cfg["preco_max_eur"], s["moeda"])
    parts += [f"price_from={p_min}", f"price_to={p_max}", f"currency={s['moeda']}",
              "order=newest_first"]
    return f"{s['base']}/catalog?{'&'.join(parts)}"


# Cartões da grade, na ordem da busca (mais novos primeiro). Fora o "armário em destaque"
# (propaganda de um vendedor, ver sources/vinted.py).
_JS_CARTOES = """() => {
  const out = []; const seen = new Set();
  for (const a of document.querySelectorAll('a[href*="/items/"]')) {
    if (a.closest('[data-testid^="closet-promotion"]')) continue;
    const m = a.href.match(/\\/items\\/(\\d+)/);
    if (!m || seen.has(m[1])) continue;
    seen.add(m[1]);
    const g = (s) => document.querySelector('[data-testid="product-item-id-' + m[1] + '--' + s + '"]')
                       ?.textContent?.trim() || null;
    out.push({id: m[1], url: a.href.split('?')[0], marca: g('description-title'),
              sub: g('description-subtitle'), preco: g('price-text')});
  }
  return out;
}"""


def titulo_do_slug(url: str) -> str:
    """https://…/items/11170005439-14-zip-ralph-lauren-men-m → "14 zip ralph lauren men m"."""
    slug = (url or "").rstrip("/").rsplit("/", 1)[-1]
    return re.sub(r"^\d+-?", "", slug).replace("-", " ").strip()


def ler_cartoes(page) -> list[dict]:
    """Cartões da página de busca aberta: id, url, título (slug), marca, tamanho, estado, preço."""
    try:
        brutos = page.evaluate(_JS_CARTOES) or []
    except Exception as e:  # noqa: BLE001
        print(f"    (não li os cartões: {str(e)[:100]})")
        return []
    out = []
    for c in brutos:
        partes = [p.strip() for p in (c.get("sub") or "").split("·")]
        out.append({
            "id": c["id"],
            "url": c["url"],
            "titulo_slug": titulo_do_slug(c["url"]),
            "marca": c.get("marca"),
            "tamanho": partes[0] if partes and partes[0] else None,
            "estado": partes[1] if len(partes) > 1 else None,
            "preco_txt": c.get("preco"),
        })
    return out
