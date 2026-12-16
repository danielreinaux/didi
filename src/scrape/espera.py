"""Espera de página do Vinted (16/12/2026).

Até 13/12 as páginas do Vinted chegavam a "networkidle" (rede parada) em 2 a 4 s. Desde 14/12,
nos servidores do GitHub, quase nunca chegam: algo segue pedindo dados, e cada página esperava o
teto inteiro (12 a 15 s). Cada anúncio aberto passou de ~3 s para ~14 s; a rodada do Sundek e
da Ville caiu de ~470 para ~310 por dia, e o job do Ralph Lauren passou de ~1 para ~5,5 min (a
fila cancelava metade deles). No meu computador, em 16/12, os dados do anúncio aparecem em 1 a
1,6 s e a rede para em 3 a 4 s.

Agora a espera é pelo que a gente lê (um seletor da página), com o mesmo teto de antes, e a rede
parada vira só um bônus curto (IDLE_MS). Página que não carrega espera o mesmo que antes.
"""

IDLE_MS = 2500

# Página de anúncio: os atributos (estado, tamanho...) ou o resumo do anúncio já na tela.
ANUNCIO = '[data-testid="item-attributes-status"], [data-testid="item-page-summary-plugin"]'
# Catálogo e busca: os cartões já na tela (os leitores pegam os links /items/).
CATALOGO = 'a[href*="/items/"]'


def esperar(page, seletor: str | None, teto_ms: int, idle_ms: int = IDLE_MS) -> None:
    """Espera o seletor aparecer (até teto_ms) e dá no máximo idle_ms para a rede parar."""
    if seletor:
        try:
            page.wait_for_selector(seletor, timeout=teto_ms)
        except Exception:  # noqa: BLE001 — quem chama lê o que houver, como antes
            pass
    try:
        page.wait_for_load_state("networkidle", timeout=idle_ms)
    except Exception:  # noqa: BLE001
        pass
