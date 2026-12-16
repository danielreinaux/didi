"""Extrai dados estruturados da página de detalhe de um item Vinted."""
import re
from datetime import datetime, timezone

from .espera import ANUNCIO, esperar
from .fotos_pagina import MAX_GUARDADAS, completar


def _strip_label(text: str | None, labels: list[str]) -> str | None:
    if not text:
        return None
    t = text.strip()
    for lbl in labels:
        if t.startswith(lbl):
            return t[len(lbl):].strip()
    return t


def extract_item(page, url: str) -> dict:
    page.goto(url, wait_until="domcontentloaded")
    esperar(page, ANUNCIO, teto_ms=12000)  # era networkidle de até 12 s (scrape/espera.py)
    page.wait_for_timeout(1200)

    raw = page.evaluate("""() => {
      const t = (sel) => document.querySelector(sel)?.textContent?.trim() || null;
      const exists = (sel) => !!document.querySelector(sel);

      const resumo = t('[data-testid="item-page-summary-plugin"]');
      const tituloEl = t('[data-testid="item-page-title"]') ||
        document.querySelector('h1')?.textContent?.trim() || null;

      const tamanhoRaw = t('[data-testid="item-attributes-size"]');
      const estadoRaw  = t('[data-testid="item-attributes-status"]');
      const corRaw     = t('[data-testid="item-attributes-color"]');
      const uploadRaw  = t('[data-testid="item-attributes-upload_date"]');
      const enviRaw    = t('[data-testid="item-shipping-banner-price"]');
      const marcaRaw   = t('[data-testid="item-attributes-brand-menu-button"]');

      // Pega só as fotos da galeria do anúncio (não do vendedor, não thumbnails de outros).
      // 1ª tentativa (layout atual, set/2026): cada foto vem num wrapper com
      // data-testid="item-photo-N" (o container [data-testid="item-photos-area"] e o
      // formato de URL com timestamp saíram do ar em 09/09/2026 — o scrape passou a
      // devolver fotos:[] e a IA marcava tudo como "indefinido" sem nem chamar a API).
      // 2ª: fallback pelo alt, que o Vinted preenche com "<título do anúncio> <n>".
      // 3ª: layout antigo (container + timestamp dominante), mantido por segurança.
      const ehFotoVinted = (u) => u.includes('vinted.net') && /\\/f\\d+\\//.test(u);
      let fotos = Array.from(
          document.querySelectorAll('[data-testid^="item-photo-"] img, img[data-testid^="item-photo-"]')
        )
        .map(img => img.src)
        .filter(ehFotoVinted);

      if (!fotos.length && tituloEl) {
        const alvo = tituloEl.trim().toLowerCase();
        fotos = Array.from(document.querySelectorAll('img'))
          .filter(img => (img.alt || '').trim().toLowerCase().startsWith(alvo))
          .map(img => img.src)
          .filter(ehFotoVinted);
      }

      if (!fotos.length) {
        const gallery = document.querySelector('[data-testid="item-photos-area"], [data-testid="image-carousel"]');
        if (gallery) {
          fotos = Array.from(gallery.querySelectorAll('img'))
            .map(img => img.src)
            .filter(ehFotoVinted);
        }
      }
      if (!fotos.length) {
        // Último recurso: pega todas, identifica o timestamp dominante e mantém só essas
        // (fotos do anúncio compartilhavam o mesmo upload_id; a do vendedor tinha outro).
        const todas = Array.from(document.querySelectorAll('img'))
          .map(img => img.src)
          .filter(ehFotoVinted);
        const tsRe = /\\/(\\d{10,})\\.webp/;
        const counts = {};
        todas.forEach(u => {
          const m = u.match(tsRe);
          if (m) counts[m[1]] = (counts[m[1]] || 0) + 1;
        });
        const dominante = Object.entries(counts).sort((a,b) => b[1]-a[1])[0]?.[0];
        fotos = todas.filter(u => {
          const m = u.match(tsRe);
          return m && m[1] === dominante;
        });
      }
      // dedupe mantendo ordem
      fotos = [...new Set(fotos)];

      const preco = t('[data-testid="item-price"]');
      const precoTotal = t('[data-testid="total-combined-price"]');

      const sellerLocation = t('[data-testid="seller-location"]');
      const sellerLastSeen = t('[data-testid="seller-last-logged-in"]');
      let sellerUsername = null, sellerUrl = null;
      const memberLinks = Array.from(document.querySelectorAll('a[href*="/member/"]'))
        .filter(a => !a.href.includes('signup') && !a.href.includes('login'));
      if (memberLinks.length) {
        const link = memberLinks[0];
        sellerUsername = link.querySelector('span')?.textContent?.trim() || link.textContent?.trim();
        sellerUrl = link.href;
      }

      return {
        tituloEl, resumo, tamanhoRaw, estadoRaw, corRaw, uploadRaw, enviRaw, marcaRaw,
        preco, precoTotal,
        sellerUsername, sellerUrl, sellerLocation, sellerLastSeen,
        fotos,
        podeBarganhar: exists('[data-testid="item-buyer-offer-button"]'),
        podeMensagem: exists('[data-testid="ask-seller-button"]'),
        podeComprar: exists('[data-testid="item-buy-button"]'),
      };
    }""")

    item_id_match = re.search(r"/items/(\d+)", url)

    # A tela só mostra 5 fotos; o resto vem dos dados embutidos na página (fotos_pagina.py).
    fotos = raw.get("fotos") or []
    try:
        fotos = completar(fotos, page.content(), item_id_match.group(1) if item_id_match else "")
    except Exception:
        pass

    marca_clean = None
    if raw.get("marcaRaw"):
        marca_clean = re.sub(r"Menú de la marca|Brand menu", "", raw["marcaRaw"], flags=re.I).strip()

    return {
        "id": item_id_match.group(1) if item_id_match else None,
        "url": url,
        "titulo": raw.get("tituloEl"),
        "resumo": raw.get("resumo"),
        "marca": marca_clean,
        "tamanho": _strip_label(raw.get("tamanhoRaw"), ["Tamaño", "Talla", "Tamanho", "Size"]),
        "estado": _strip_label(raw.get("estadoRaw"), ["Estado", "Condition"]),
        "cor": _strip_label(raw.get("corRaw"), ["Colour", "Color"]),  # UK: "Colour"
        "upload": _strip_label(raw.get("uploadRaw"), ["Subido", "Uploaded"]),
        "envio": _strip_label(raw.get("enviRaw"), ["Envío", "Shipping"]),
        "preco": raw.get("preco"),
        "preco_total": raw.get("precoTotal"),
        "vendedor": {
            "username": raw.get("sellerUsername"),
            "url": raw.get("sellerUrl"),
            "localizacao": raw.get("sellerLocation"),
            "ultima_visita": raw.get("sellerLastSeen"),
        },
        "fotos_count": len(fotos),          # total no anúncio (antes: só as 5 da tela)
        "fotos": fotos[:MAX_GUARDADAS],
        "fotos_fonte": "pagina",            # marca quem já foi coletado com a lista completa
        "acoes": {
            "pode_barganhar": raw.get("podeBarganhar"),
            "pode_mensagem": raw.get("podeMensagem"),
            "pode_comprar": raw.get("podeComprar"),
        },
        "coletado_em": datetime.now(timezone.utc).isoformat(),
    }
