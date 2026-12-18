"""Resumo da coleta de Ralph Lauren (data/ralph/acervo.json), para calibrar com o cliente.

Uso:
    python -m src.build.ralph_relatorio            # tudo
    python -m src.build.ralph_relatorio --dias 1   # só o que apareceu nas últimas 24 h
"""
import argparse
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..classify.ralph_filtro import _preco_eur, tamanho_base

ACERVO = Path(__file__).resolve().parent.parent.parent / "data" / "ralph" / "acervo.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=float, default=None)
    a = ap.parse_args()
    itens = json.loads(ACERVO.read_text(encoding="utf-8"))
    if a.dias:
        desde = (datetime.now(timezone.utc) - timedelta(days=a.dias)).isoformat()
        itens = [x for x in itens if (x.get("primeiro_visto") or "") >= desde]
    analisados = [x for x in itens if x.get("analise")]
    if analisados:
        print(f"\nANÁLISE: {len(analisados)} analisados · por status: "
              f"{dict(Counter(x['status'] for x in analisados).most_common())} · "
              f"US${sum(x['analise'].get('custo_usd') or 0 for x in analisados):.3f}")
        desc = [x for x in analisados if x["status"] == "descartado"]
        print("  descartados por motivo:", dict(Counter(
            (x["analise"].get("motivo") or "").split(":")[0].split(" €")[0][:40] for x in desc).most_common(12)))
        bons = sorted((x for x in analisados if x["status"] in ("aprovado", "autenticador", "pedir_fotos")),
                      key=lambda x: -(x["analise"].get("score") or 0))
        print("  peça dos que seguem:", dict(Counter(x["analise"].get("peca") for x in bons).most_common()))
        for x in bons[:15]:
            an = x["analise"]
            print(f"   {an.get('score'):>3} {x['status']:12s} {an.get('peca'):13s} {an.get('cor') or '':13s} "
                  f"{x.get('tamanho')!s:4s} €{an.get('preco_eur') or 0:.0f}  {x['url']}")
    abertos = [x for x in itens if x.get("status") == "aguardando_analise"]
    reprov = [x for x in itens if x.get("status") == "descartado_cartao"]
    print(f"{len(itens)} anúncios vistos · {len(abertos)} abertos (aguardando análise) · "
          f"{len(reprov)} reprovados no cartão")
    print("\nreprovados por motivo:", dict(Counter((x.get("motivo") or "").split(" ")[0] for x in reprov).most_common()))
    print("abertos por site:", dict(Counter(x.get("site") for x in abertos)))
    print("abertos por peça (pelo título/categoria):", dict(Counter(x.get("peca_provavel") for x in abertos).most_common()))
    print("abertos por tamanho:", dict(Counter(tamanho_base(x.get("tamanho")) for x in abertos).most_common()))
    print("fotos por anúncio:", dict(sorted(Counter(min(x.get("fotos_count") or 0, 10) for x in abertos).items())))
    for peca in ("tshirt", "hoodie", "zip", "quarter_zip", "indefinido"):
        ps = sorted(p for x in abertos if x.get("peca_provavel") == peca
                    and (p := _preco_eur((x.get("cartao") or {}).get("preco_txt"), x.get("site") or "es")) is not None)
        if ps:
            print(f"  {peca:12s} n={len(ps):3d}  preço €{ps[0]:.0f}–{ps[-1]:.0f}, mediana €{ps[len(ps) // 2]:.0f}")


if __name__ == "__main__":
    main()
