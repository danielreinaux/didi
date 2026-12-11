"""Coleta enxuta (09/12/2026): a busca da Espanha só abre o anúncio que precisa ser aberto.

Até aqui toda rodada abria as 20 páginas da busca filtrada, uma a uma (~5,7 s cada no Sundek),
mesmo quando 19 delas já estavam analisadas no acervo e nada tinha mudado: ~2 min por rodada no
Sundek e ~1 min na Ville. Como a próxima rodada só começa quando esta acaba, isso deixava o radar
~2 min mais lento para ver o anúncio novo, e o anúncio novo esperava a coleta dos outros 19 para
seguir para a análise e o e-mail.

Agora, nas rodadas comuns:
- anúncio que ainda não está no acervo, que a IA não analisou ou que falhou na análise: abre;
- anúncio ativo já analisado com o MESMO preço no cartão da busca: não abre. Entra no
  data/coleta*.json a cópia dos campos da coleta guardados no acervo (com `reaproveitado`),
  e o classify o trata como hoje trata quem tem as mesmas fotos: pula e só renova o
  `ultimo_visto`;
- preço do cartão diferente do acervo (ou cartão sem preço legível): abre, como antes.

Uma rodada a cada REFRESCO_MIN minutos (as que começam nos primeiros JANELA_MIN minutos do
bloco) abre todos, como antes: pega fotos trocadas, atualiza o histórico de preços do Sundek e
dá amostra para o guard das fotos (scrape/guard.py), que só olha os anúncios abertos de fato.

Para voltar a abrir todos em toda rodada: ENXUTA = False (ou COLETA_COMPLETA=1 no ambiente).
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

ENXUTA = True
REFRESCO_MIN = 20   # de quanto em quanto tempo uma rodada abre os 20
JANELA_MIN = 3      # rodadas que começam nos 3 primeiros minutos do bloco de 20

# Campos que o extract_item grava (scrape/extract.py): só eles vão para o data/coleta*.json, para
# o arquivo da rodada ter o mesmo formato de sempre.
CAMPOS_COLETA = ("id", "url", "titulo", "resumo", "marca", "tamanho", "estado", "cor", "upload",
                 "envio", "preco", "preco_total", "vendedor", "fotos_count", "fotos", "fotos_fonte",
                 "acoes", "coletado_em")

# Cartões da grade (mesmo seletor da busca-sombra, scrape/sombra.py): id e preço de cada anúncio.
_JS_PRECOS = """() => {
  const out = {};
  for (const a of document.querySelectorAll('a[href*="/items/"]')) {
    if (a.closest('[data-testid^="closet-promotion"]')) continue;
    const m = a.href.match(/\\/items\\/(\\d+)/);
    if (!m || (m[1] in out)) continue;
    const p = document.querySelector('[data-testid="product-item-id-' + m[1] + '--price-text"]');
    out[m[1]] = p ? p.textContent : '';
  }
  return out;
}"""


def euro(txt) -> float | None:
    """"12,00 €" / "1.250,00 €" / "12,00\xa0€" → 12.0 / 1250.0 / 12.0."""
    m = re.search(r"(\d[\d.]*,\d{2}|\d+)", str(txt or "").replace("\xa0", " "))
    if not m:
        return None
    try:
        return float(m.group(1).replace(".", "").replace(",", "."))
    except ValueError:
        return None


def rodada_completa(agora: datetime | None = None) -> bool:
    """True se esta rodada deve abrir todos os anúncios da busca."""
    if not ENXUTA or os.environ.get("COLETA_COMPLETA") == "1":
        return True
    m = (agora or datetime.now(timezone.utc)).minute
    return m % REFRESCO_MIN < JANELA_MIN


def precos_cartoes(page) -> dict[str, float | None]:
    """{id: preço em euro} dos cartões da página de busca aberta. Falhou → {} (aí abre todos)."""
    try:
        bruto = page.evaluate(_JS_PRECOS) or {}
    except Exception as e:  # noqa: BLE001 — sem preço, a rodada só abre todos, como antes
        print(f"    (não li os preços dos cartões: {str(e)[:100]} — abrindo todos)")
        return {}
    return {str(k): euro(v) for k, v in bruto.items()}


def _falhou(x: dict) -> bool:
    """Análise que falhou por chamada de IA (classify/run.py e classify/ville_run._falha_ia)."""
    cl = x.get("classificacao") or {}
    if cl.get("tipo") in (None, "erro"):
        return True
    evid = str((x.get("marca_check") or {}).get("evidencia") or "")
    return cl.get("tipo") == "sem_evidencia" and evid.startswith("erro:")


def conhecidos(acervo: Path) -> dict[str, dict]:
    """{id: item} do acervo que pode ser reaproveitado: ativo, analisado sem falha, com fotos."""
    try:
        itens = json.loads(Path(acervo).read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001 — sem acervo, abre todos
        print(f"    (não li o acervo {Path(acervo).name}: {str(e)[:100]} — abrindo todos)")
        return {}
    out = {}
    for x in itens:
        rid = str(x.get("id") or "")
        if not rid or _falhou(x) or not x.get("fotos"):
            continue
        if (x.get("status") or "ativo") != "ativo":
            continue
        out[rid] = x
    return out


def id_da_url(url: str) -> str:
    m = re.search(r"/items/(\d+)", url or "")
    return m.group(1) if m else ""


def reaproveitar(url: str, acervo: dict[str, dict], precos: dict[str, float | None]) -> dict | None:
    """Cópia dos campos da coleta do acervo, se o anúncio não precisa ser aberto; senão None."""
    rid = id_da_url(url)
    velho = acervo.get(rid)
    if velho is None:
        return None
    no_cartao = precos.get(rid)
    guardado = euro(velho.get("preco"))
    if no_cartao is None or guardado is None or abs(no_cartao - guardado) >= 0.01:
        return None
    copia = {k: velho[k] for k in CAMPOS_COLETA if k in velho}
    copia["id"] = rid
    copia["url"] = velho.get("url") or url
    copia["reaproveitado"] = True
    return copia


def avisar_busca_vazia(marca: str) -> None:
    """Busca filtrada da Espanha vazia duas vezes: marca a rodada para terminar VERMELHA.

    Não derruba o passo (o Vinted UK coletado depois continua indo para a análise e o commit sai):
    grava `busca_vazia=1` nas saídas do passo e o passo "Confere a busca da Espanha", no fim do job,
    falha a rodada. Fora do GitHub Actions só imprime.
    """
    print(f"::error::[busca vazia] {marca}: a busca filtrada do Vinted (Espanha) voltou sem nenhum anúncio "
          "duas vezes (bloqueio, página de erro ou seletor quebrado em sources/vinted.py)")
    saida = os.environ.get("GITHUB_OUTPUT")
    if saida:
        with open(saida, "a", encoding="utf-8") as f:
            f.write("busca_vazia=1\n")


# Repescagem (11/12/2026). A coleta só olha os MAX_ITEMS (20) anúncios mais novos da busca. Depois da
# parada de 07/12 16h11 → 08/12 18h51, a 1ª rodada viu só os 20 do topo e ~49 anúncios do Sundek
# publicados durante a parada nunca foram abertos (o cliente achou 2 deles à venda em 11/12:
# 11138474788 e 11138754770). O mesmo vale para anúncio antigo que BAIXA de preço e entra na faixa
# da busca: ele aparece no lugar da data em que foi publicado, abaixo do topo, e nunca era visto.
# Agora cada rodada também lê os cartões das REPESCA_PAGINAS primeiras páginas da busca (96 por
# página) e abre até REPESCA_ABRIR que nunca entraram no acervo (de qualquer status). Cada um é
# aberto uma vez só: depois de analisado, fica no acervo, mesmo se descartado.
REPESCA = True
REPESCA_PAGINAS = 2
REPESCA_ABRIR = 8


def repescar(page, urls_topo: list[str], acervo: Path) -> list[str]:
    """URLs abaixo do topo da busca que nunca entraram no acervo (no máximo REPESCA_ABRIR, os mais
    novos primeiro). Lê as páginas da busca a partir da que está aberta. Falhou → []."""
    if not REPESCA or os.environ.get("REPESCA") == "0":
        return []
    from ..sources.vinted import listar_urls_items
    from ..sources.vinted_uk import ids_conhecidos
    try:
        todas = listar_urls_items(page, 96 * REPESCA_PAGINAS)
        topo = {id_da_url(u) for u in urls_topo}
        conhecidos = ids_conhecidos(Path(acervo))
        if not conhecidos:   # sem acervo legível, não repesca (abriria a busca inteira)
            return []
        fora = [u for u in todas if (i := id_da_url(u)) and i not in topo and i not in conhecidos]
    except Exception as e:  # noqa: BLE001 — a repescagem nunca derruba a coleta
        print(f"    (repescagem falhou: {str(e)[:120]})")
        return []
    if fora:
        print(f"    repescagem: {len(fora)} anúncio(s) abaixo do topo nunca vistos; abrindo "
              f"{min(len(fora), REPESCA_ABRIR)} nesta rodada")
    return fora[:REPESCA_ABRIR]
