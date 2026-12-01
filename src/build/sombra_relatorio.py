"""Relatório da busca-sombra (scrape/sombra.py).

Duas perguntas, por marca, só anúncios da Espanha:
1. O que a busca aberta entregou para a análise antes da filtrada, e quanto antes? Virou aviso?
2. Anúncios atrasados (vistos pela filtrada 20+ min depois de publicados, publicados com o radar
   ligado, 07h–19h55 BRT): a busca aberta viu antes?

Horários: publicado = estimado pelo "hace X" da página (build/votacao_items._publicado_em);
aberta/filtrada/entregue = data/sombra-<marca>.json; antes da entrega existir (01/12/2026), a hora
da filtrada é o `primeiro_visto` do acervo.

Uso: python -m src.build.sombra_relatorio [--dias 7]
"""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..scrape.sombra import _ler_registro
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


def _min(a, b) -> float:
    return (a - b).total_seconds() / 60


def _avisos() -> dict:
    out = {}
    for f in ("notificados.json", "notificados-ville.json"):
        try:
            out.update(json.loads((DATA / f).read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            pass
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=float, default=7)
    a = ap.parse_args()
    desde = datetime.now(timezone.utc) - timedelta(days=a.dias)
    avisos = _avisos()

    for marca, arq in FONTES:
        som_arq = DATA / f"sombra-{marca}.json"
        if not som_arq.exists():
            print(f"== {marca}: ainda sem data/sombra-{marca}.json")
            continue
        reg = _ler_registro(som_arq)
        aberta = {k: _dt(v) for k, v in reg["aberta"].items()}
        filtrada = {k: _dt(v) for k, v in reg["filtrada"].items()}
        entregues = {k: _dt(v) for k, v in reg["entregues"].items() if _dt(v) and _dt(v) >= desde}
        acervo = {str(it.get("id")): it for it in json.loads((DATA / arq).read_text(encoding="utf-8"))}
        inicio = min(aberta.values())
        print(f"== {marca}: busca aberta desde {inicio.astimezone(BRT):%d/%m %H:%M} BRT")

        # 1. Entregues pela busca aberta
        print(f"   entregues para a análise pela busca aberta: {len(entregues)}")
        for rid, t in sorted(entregues.items(), key=lambda x: x[1]):
            it = acervo.get(rid, {})
            pub = _dt(_publicado_em(it))
            f = filtrada.get(rid)
            dec = (it.get("score") or {}).get("decisao") or (it.get("classificacao") or {}).get("tipo") or "?"
            av = _dt((avisos.get(rid) or {}).get("notificado_em"))
            ganho = f"filtrada trouxe {_min(f, t):.0f} min depois" if f else "filtrada ainda não trouxe"
            print(f"   {t.astimezone(BRT):%d/%m %H:%M}  {rid}  publicado há {max(0, _min(t, pub)):.0f} min  "
                  f"{dec:12} {'AVISADO ' + format(av.astimezone(BRT), '%H:%M') if av else 'sem aviso':14} "
                  f"{ganho:28} {it.get('status', ''):8} {(it.get('titulo') or '')[:35]}"
                  if pub else f"   {t.astimezone(BRT):%d/%m %H:%M}  {rid}  (fora do acervo ainda)")

        # 2. Atrasados na busca filtrada
        corte = max(desde, inicio + timedelta(minutes=10))
        linhas = []
        for rid, it in acervo.items():
            if "co.uk" in (it.get("url") or ""):
                continue
            pub = _dt(_publicado_em(it))
            if not pub or pub < corte:
                continue
            # Publicado com o radar desligado atrasa pelo horário do radar, não pelo Vinted.
            hp = pub.astimezone(BRT)
            if not (7 <= hp.hour < 20) or (hp.hour == 19 and hp.minute > 55):
                continue
            # Hora da filtrada: o registro só começou com a entrega (01/12 ~10h35) e marca na 1ª
            # rodada da versão nova até o que ela já tinha visto; fora dos entregues, o
            # `primeiro_visto` do acervo é a 1ª vez da filtrada, então vale o menor dos dois.
            vf = filtrada.get(rid)
            pv = None if rid in entregues else _dt(it.get("primeiro_visto"))
            vf = min(vf, pv) if vf and pv else (vf or pv)
            if vf and _min(vf, pub) > 1440:
                continue
            linhas.append((pub, vf, aberta.get(rid), rid, it))
        atras = [x for x in linhas if x[1] and _min(x[1], x[0]) >= ATRASO_MIN]
        print(f"   {len(linhas)} anúncios novos da Espanha publicados com o radar ligado; "
              f"atrasados na busca filtrada ({ATRASO_MIN}+ min): {len(atras)}")
        for pub, vf, ab, rid, it in sorted(atras, key=lambda x: x[1]):
            if ab:
                d = _min(vf, ab)
                txt = f"aberta viu {d:.0f} min antes" if d > 0 else f"aberta viu {-d:.0f} min depois"
            else:
                txt = "aberta nunca viu"
            txt += " (ENTREGUE)" if rid in entregues else ""
            print(f"   {vf.astimezone(BRT):%d/%m %H:%M}  {rid}  atraso {_min(vf, pub):3.0f} min  {txt:36} "
                  f"{it.get('status', ''):8} {(it.get('titulo') or '')[:35]}")
        difs = sorted(_min(vf, ab) for pub, vf, ab, rid, it in linhas if vf and ab)
        if difs:
            print(f"   em todos vistos pelas duas ({len(difs)}): a aberta vê, na mediana, "
                  f"{difs[len(difs) // 2]:+.1f} min antes (ruído da rodada ≈ +1)")


if __name__ == "__main__":
    main()
