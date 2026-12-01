"""Relatório da busca-sombra (scrape/sombra.py): a busca aberta vê antes os anúncios atrasados?

Para cada anúncio da Espanha publicado com o radar ligado (07h–19h55 BRT) depois do início
da sombra, compara:
  - publicado: estimado pelo "hace X" da página (build/votacao_items._publicado_em);
  - visto: `primeiro_visto` do acervo (busca filtrada, a de produção);
  - sombra: 1ª vez na busca aberta (data/sombra-<marca>.json).
Atrasado = visto 20 min ou mais depois de publicado. A pergunta do teste: nesses, a sombra viu antes?

Uso: python -m src.build.sombra_relatorio [--dias 7]
"""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .votacao_items import _publicado_em

DATA = Path(__file__).resolve().parent.parent.parent / "data"
BRT = timezone(timedelta(hours=-3))
FONTES = [("sundek", "coleta-classificada.json"), ("ville", "coleta-ville-classificada.json")]
ATRASO_MIN = 20


def _dt(s):
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=float, default=7)
    a = ap.parse_args()
    desde = datetime.now(timezone.utc) - timedelta(days=a.dias)

    for marca, arq in FONTES:
        som_arq = DATA / f"sombra-{marca}.json"
        if not som_arq.exists():
            print(f"== {marca}: ainda sem data/sombra-{marca}.json")
            continue
        som = {k: _dt(v) for k, v in json.loads(som_arq.read_text(encoding="utf-8")).items()}
        inicio = min(som.values())
        # Só conta anúncio publicado depois que a sombra já rodava (senão ela não teve chance).
        corte = max(desde, inicio + timedelta(minutes=10))
        linhas = []
        for it in json.loads((DATA / arq).read_text(encoding="utf-8")):
            if "co.uk" in (it.get("url") or ""):
                continue
            visto, pub = _dt(it.get("primeiro_visto")), _dt(_publicado_em(it))
            if not visto or not pub or pub < corte or visto - pub > timedelta(days=1):
                continue
            # Publicado com o radar desligado (antes das 07h ou depois das 19h55 BRT) atrasa pelo
            # horário do radar, não pelo Vinted: fica fora.
            hp = pub.astimezone(BRT)
            if not (7 <= hp.hour < 20) or (hp.hour == 19 and hp.minute > 55):
                continue
            s = som.get(str(it.get("id")))
            linhas.append((visto, pub, s, it))

        atras = [x for x in linhas if (x[0] - x[1]).total_seconds() / 60 >= ATRASO_MIN]
        ganhou = [x for x in atras if x[2] and (x[0] - x[2]).total_seconds() / 60 >= 8]
        print(f"== {marca}: sombra desde {inicio.astimezone(BRT):%d/%m %H:%M} BRT; "
              f"{len(linhas)} anúncios novos da Espanha no período")
        print(f"   atrasados (vistos {ATRASO_MIN}+ min depois de publicados): {len(atras)}; "
              f"desses, a busca aberta viu antes (8+ min): {len(ganhou)}")
        for visto, pub, s, it in sorted(atras, key=lambda x: x[0]):
            atraso = (visto - pub).total_seconds() / 60
            if s:
                dif = (visto - s).total_seconds() / 60
                txt = f"sombra viu {dif:+.0f} min antes" if dif > 0 else f"sombra viu {-dif:.0f} min depois"
            else:
                txt = "sombra nunca viu"
            print(f"   {visto.astimezone(BRT):%d/%m %H:%M}  {it.get('id')}  atraso {atraso:3.0f} min  "
                  f"{txt:26} {it.get('status', ''):8} {(it.get('titulo') or '')[:40]}")
        # Quanto a busca aberta costuma adiantar nos que chegaram no prazo (ruído da rodada).
        difs = sorted((v - s).total_seconds() / 60 for v, p, s, it in linhas if s)
        if difs:
            print(f"   em todos com sombra ({len(difs)}): mediana {difs[len(difs) // 2]:+.1f} min "
                  f"(positivo = sombra antes); a sombra não viu {len(linhas) - len(difs)}")


if __name__ == "__main__":
    main()
