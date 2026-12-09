"""Gera votacao/public/perdidas.json — a aba "Perdidas" do app.

Pedido do Daniel (08/12/2026): as ofertas que o radar pôs no app e que foram vendidas no Vinted
antes de o cliente arquivar ou comprar. Roda no job `deploy`, logo depois do votacao_items (só
biblioteca padrão: o job não tem pip install).

Como sabe que a oferta estava no app: o próprio perdidas.json guarda o registro `no_app` (id →
quando entrou na lista + o resumo do card), atualizado a cada montagem do items.json. Quando um
id sai do items.json, o acervo diz por quê:
  - `status: vendido`, visto vendido até a saída → vendeu enquanto estava no app → vai para `itens`;
  - vendido DEPOIS de sair (a regra mudou e ele saiu antes), `removido` (o vendedor apagou) ou
    sumido do acervo → sai do registro sem contar;
  - ainda `ativo` (a decisão mudou) → fica no registro por FOLGA_SAIDA; se voltar à lista, mantém
    a hora de entrada; se não voltar, sai sem contar.
Por que não refazer tudo pelo acervo a cada rodada: a reanálise e as regras novas recalculam a
decisão dos anúncios já vendidos (de 08/11 a 08/12/2026, 9 Ville que estavam no app como
compráveis/barganhas hoje são "descartado" e 4 Sundek que nunca estiveram no app hoje são
"compravel"), e a hora de entrada no app não é o `primeiro_visto` quando a oferta entrou por
reanálise.

O que o arquivo NÃO filtra: arquivadas, "não gostei"/"discordo" e as que o cliente mandou em
Decisões › Comprei. Isso sai no navegador, pela API do app (GET /api/archive, /api/reactions,
/api/exemplos), como a tela Ofertas já faz com as arquivadas: o job deploy não tem acesso ao
Redis (nenhum segredo novo) e o cliente pode arquivar entre um deploy e outro.

Uso:
    python -m src.build.perdidas            # a cada deploy, depois do votacao_items
    python -m src.build.perdidas --semear   # refaz o arquivo pelo histórico do git do items.json
                                            # (uma vez; precisa do histórico completo do main)
"""
import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import APP_DESDE, VILLE_APP_DESDE
from .votacao_items import _num, _recente

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "data"
ITEMS = ROOT / "votacao" / "public" / "items.json"
OUT = ROOT / "votacao" / "public" / "perdidas.json"
ACERVOS = (("coleta-classificada.json", "sundek"), ("coleta-ville-classificada.json", "vilebrequin"))

# A Ville vendida entra no app no deploy seguinte ao commit do job ville (~5 min); a saída pela
# venda vem logo depois do "visto vendido". Folga para os relógios dos dois jobs.
TOLERANCIA = timedelta(minutes=10)
# Saiu da lista ainda à venda (regra nova, reanálise): espera isso antes de esquecer. Se voltar
# nesse meio-tempo, a hora de entrada continua a primeira.
FOLGA_SAIDA = timedelta(days=3)
DESDE = {"sundek": APP_DESDE, "vilebrequin": VILLE_APP_DESDE}


def _dt(iso: str | None) -> datetime | None:
    try:
        d = datetime.fromisoformat(iso or "")
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def _cartao(it: dict) -> dict:
    """O que a aba mostra de cada oferta, copiado do items.json enquanto ela está no app (a decisão
    e o preço de quando estava à venda, não os de hoje)."""
    c = {
        "id": str(it.get("id") or ""),
        "marca": it.get("marca") or "sundek",
        "url": it.get("url") or "",
        "titulo": it.get("titulo") or "",
        "tamanho": it.get("tamanho") or "",
        "foto": (it.get("fotos") or [None])[0],
        "decisao": it.get("decisao"),
        "score": it.get("score"),
        # items.json de antes de 27/10/2026 não tinha preco_base: vale o texto do anúncio.
        "preco_base": it.get("preco_base") if it.get("preco_base") is not None else _num(it.get("preco")),
        "teto": it.get("teto"),
    }
    if it.get("site") == "uk":
        c.update(site="uk", preco_original=it.get("preco_original"))
    if it.get("premiado"):
        c["premiado"] = True
    return {k: v for k, v in c.items() if v not in (None, "")}


def carregar_acervo() -> dict[str, dict]:
    """id → anúncio do acervo (status, verificado_em, primeiro_visto), das duas marcas."""
    acervo = {}
    for nome, marca in ACERVOS:
        caminho = DATA / nome
        if not caminho.exists():
            continue
        for it in json.loads(caminho.read_text(encoding="utf-8")):
            acervo[str(it.get("id") or "")] = {**it, "_marca": marca}
    return acervo


def atualizar(estado: dict, itens_app: list[dict], acervo: dict, agora: datetime,
              entrada_estimada: bool = False) -> dict:
    """Uma montagem do items.json: registra quem entrou e resolve quem saiu.
    `entrada_estimada`: sem registro anterior (1ª vez sem --semear), a hora de entrada dos que já
    estão na lista é o primeiro_visto deles, não a desta montagem."""
    no_app = estado.setdefault("no_app", {})
    perdidas = {x["id"]: x for x in estado.get("itens") or []}
    atuais = {str(i.get("id")): i for i in itens_app if i.get("id")}

    for id_, it in atuais.items():
        if id_ in no_app:
            entrou = _dt(no_app[id_]["entrou_em"])
        else:
            entrou = agora
            if entrada_estimada:
                entrou = min(agora, _dt(it.get("primeiro_visto")) or agora)
            # O relógio não começa antes da era ao vivo da marca (os 12 do e-mail de 21/10 já
            # estavam na lista antes dela).
            entrou = max(entrou, _dt(DESDE.get(it.get("marca") or "sundek", APP_DESDE)))
        # Card com os dados mais recentes (o preço pode ter caído, a foto pode ter trocado).
        no_app[id_] = {"entrou_em": _iso(entrou), **_cartao(it)}

    for id_ in [i for i in no_app if i not in atuais]:
        reg = no_app[id_]
        reg.setdefault("saiu_em", _iso(agora))
        saiu, entrou = _dt(reg["saiu_em"]), _dt(reg["entrou_em"])
        a = acervo.get(id_)
        status = (a or {}).get("status")
        if status == "vendido":
            vendido = _dt(a.get("verificado_em"))
            if vendido and entrou - TOLERANCIA <= vendido <= saiu + TOLERANCIA:
                perdidas[id_] = {**{k: v for k, v in reg.items() if k != "saiu_em"},
                                 "vendido_em": _iso(vendido),
                                 "minutos": max(0, round((vendido - entrou).total_seconds() / 60))}
            del no_app[id_]
        elif a is None or status in ("removido", "inativo") or agora - saiu > FOLGA_SAIDA:
            del no_app[id_]

    estado["itens"] = sorted(perdidas.values(), key=lambda x: x["vendido_em"], reverse=True)
    return estado


def _saida(estado: dict) -> dict:
    return {
        "gerado_em": _iso(datetime.now(timezone.utc)),
        # A partir de quando a lista do app vale como "ao vivo" (e-mail + app), por marca.
        "desde": DESDE,
        "itens": estado.get("itens") or [],
        # Registro: quem está na lista agora (e quem saiu há pouco ainda à venda) e desde quando.
        "no_app": dict(sorted((estado.get("no_app") or {}).items())),
    }


def _do_app(itens: list[dict], acervo: dict) -> list[dict]:
    """Só os anúncios da era ao vivo (mesma regra do votacao_items: vistos pela 1ª vez depois de
    config.APP_DESDE / VILLE_APP_DESDE). Antes de 26/10/2026 o items.json ainda trazia o acervo
    antigo; depois disso o filtro já vem dele."""
    dentro = []
    for it in itens:
        a = acervo.get(str(it.get("id")))
        marca = it.get("marca") or (a or {}).get("_marca") or "sundek"
        if a is not None and _recente(a, DESDE.get(marca, APP_DESDE)):
            dentro.append(it)
    return dentro


def semear(acervo: dict) -> dict:
    """Refaz o registro rodando `atualizar` em cada versão do items.json que o git guarda (cada
    commit "data: history+items" do job deploy é uma montagem publicada), com a hora do commit."""
    git = ["git", "-C", str(ROOT)]
    if subprocess.run(git + ["rev-parse", "--is-shallow-repository"], capture_output=True,
                      text=True).stdout.strip() == "true":
        sys.exit("--semear precisa do histórico completo (o checkout está raso: git fetch --unshallow).")
    log = subprocess.run(git + ["log", "--reverse", "--format=C %ct", "--raw", "--no-abbrev", "--",
                                "votacao/public/items.json"], capture_output=True, text=True, check=True).stdout
    versoes, ts = [], None
    for linha in log.splitlines():
        if linha.startswith("C "):
            ts = int(linha.split()[1])
        elif linha.startswith(":") and ts is not None:
            versoes.append((ts, linha.split()[3]))
    leitor = subprocess.Popen(git + ["cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    estado: dict = {}
    for ts, blob in versoes:
        agora = datetime.fromtimestamp(ts, timezone.utc)
        if set(blob) == {"0"}:
            itens = []
        else:
            leitor.stdin.write(f"{blob}\n".encode())
            leitor.stdin.flush()
            tamanho = int(leitor.stdout.readline().split()[2])
            conteudo = leitor.stdout.read(tamanho)
            leitor.stdout.read(1)
            try:
                itens = json.loads(conteudo)
            except ValueError:
                continue
        atualizar(estado, _do_app(itens, acervo), acervo, agora)
    leitor.stdin.close()
    leitor.wait()
    print(f"semeado com {len(versoes)} versões do items.json")
    return estado


def _resumo(itens: list[dict]) -> str:
    partes = []
    for marca in ("sundek", "vilebrequin"):
        xs = [x for x in itens if x.get("marca") == marca]
        if not xs:
            continue
        mins = sorted(x["minutos"] for x in xs)
        mediana = (mins[len(mins) // 2] + mins[(len(mins) - 1) // 2]) / 2
        total = sum(x.get("preco_base") or 0 for x in xs)
        partes.append(f"{marca}: {len(xs)} (€{total:.0f}, mediana {mediana:.0f} min)")
    return "; ".join(partes) or "nenhuma"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--semear", action="store_true", help="refaz pelo histórico do git do items.json")
    args = ap.parse_args()

    acervo = carregar_acervo()
    anterior = None
    if args.semear:
        estado = semear(acervo)
    else:
        if not ITEMS.exists():
            print("items.json não existe — perdidas.json fica como está.")
            return
        anterior = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
        estado = json.loads(json.dumps({"itens": (anterior or {}).get("itens") or [],
                                        "no_app": (anterior or {}).get("no_app") or {}}))
        itens_app = json.loads(ITEMS.read_text(encoding="utf-8"))
        atualizar(estado, itens_app, acervo, datetime.now(timezone.utc), entrada_estimada=anterior is None)

    novo = _saida(estado)
    if anterior and all(anterior.get(k) == novo[k] for k in ("desde", "itens", "no_app")):
        # Nada mudou: não regrava (senão o gerado_em sozinho viraria uma linha nova no commit da rodada).
        print(f"perdidas.json sem mudança ({len(novo['itens'])} vendidas no app, {len(novo['no_app'])} no registro)")
        return
    OUT.write_text(json.dumps(novo, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OK -> {OUT}  (vendidas enquanto estavam no app, antes do filtro de arquivadas: "
          f"{_resumo(estado.get('itens') or [])}; no app agora: {len(estado.get('no_app') or {})})")


if __name__ == "__main__":
    main()
