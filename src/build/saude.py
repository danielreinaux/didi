"""Saúde do radar (09/12/2026): data/saude.json, lido pelo vigia (.github/scripts/vigia.py).

Montado no job 'deploy' de cada rodada, a partir do main já com o que as duas marcas commitaram.
Responde às perguntas que o verde do GitHub Actions não responde:
- a busca da Espanha está trazendo anúncios? (`ultima_coleta`: o `ultimo_visto` mais novo dos
  anúncios do vinted.es; a análise renova esse campo de todo anúncio que a busca trouxe);
- tem anúncio parado sem análise porque a IA falhou? (`aguardando_ia`, desde quando);
- tem oferta no app que o e-mail ainda não avisou? (`email_pendente`, pela mesma regra do notify).

Só leitura dos JSONs + escrita de um arquivo pequeno; nunca derruba o job (stdlib pura, como o
resto do job 'deploy').
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "data"
OUT = DATA / "saude.json"
ITEMS = ROOT / "votacao" / "public" / "items.json"
ACERVOS = {"sundek": DATA / "coleta-classificada.json",
           "vilebrequin": DATA / "coleta-ville-classificada.json"}
LEDGERS = (DATA / "notificados.json", DATA / "notificados-ville.json")
JANELA_IA_H = 48  # mesma janela das novas tentativas (classify/run.py e classify/ville_run.py)


def _ler(path: Path, padrao):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — arquivo ausente ou corrompido não derruba nada
        return padrao


def _falhou(x: dict) -> bool:
    cl = x.get("classificacao") or {}
    if cl.get("tipo") == "erro":
        return True
    evid = str((x.get("marca_check") or {}).get("evidencia") or "")
    return cl.get("tipo") == "sem_evidencia" and evid.startswith("erro:")


def _marca(itens: list, agora: datetime) -> dict:
    desde = (agora - timedelta(hours=JANELA_IA_H)).isoformat()
    es = [x.get("ultimo_visto") or "" for x in itens if "vinted.es/" in (x.get("url") or "")]
    presos = sorted((x.get("primeiro_visto") or "") for x in itens
                    if (x.get("status") or "ativo") == "ativo" and _falhou(x)
                    and (x.get("primeiro_visto") or "") >= desde)
    return {"ultima_coleta": max(es) if es else None,
            "aguardando_ia": len(presos),
            "aguardando_ia_desde": presos[0] if presos else None}


def _email_pendente() -> list[dict]:
    """Ofertas do app que o notify ainda mandaria (notify/select.novos com os dois registros)."""
    try:
        from ..notify.select import novos
    except Exception:  # noqa: BLE001
        return []
    itens = _ler(ITEMS, [])
    visto = {}
    for p in LEDGERS:
        visto.update(_ler(p, {}))
    return [{"id": str(it.get("id")), "marca": it.get("marca"), "decisao": it.get("decisao"),
             "primeiro_visto": it.get("primeiro_visto")} for it in novos(itens, visto)]


def main() -> None:
    agora = datetime.now(timezone.utc)
    marcas = {}
    for marca, path in ACERVOS.items():
        itens = _ler(path, None)
        if isinstance(itens, list):
            marcas[marca] = _marca(itens, agora)
    saude = {"gerado_em": agora.isoformat(timespec="seconds"), "marcas": marcas,
             "email_pendente": _email_pendente()}
    OUT.write_text(json.dumps(saude, ensure_ascii=False, indent=1), encoding="utf-8")
    resumo = "; ".join(f"{m}: coleta {d['ultima_coleta'] or '-'}, {d['aguardando_ia']} esperando IA"
                       for m, d in marcas.items())
    print(f"saude.json -> {resumo}; {len(saude['email_pendente'])} oferta(s) sem e-mail")


if __name__ == "__main__":
    main()
