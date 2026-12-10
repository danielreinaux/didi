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

Hora do e-mail (`email_em`, pedido do Daniel em 09/12/2026, "bom que a gente até pega as
divergências"): copiada dos registros do e-mail (data/notificados.json, do job sundek, e
data/notificados-ville.json, do job ville) enquanto a oferta está na lista, e guardada aqui,
porque o registro esquece o que tem mais de 30 dias e já saiu do app (notify/ledger.podar).
Quando há reaviso (a oferta virou premiada, o preço caiu), o registro grava a hora nova; aqui fica
a primeira. Sem `email_em` = o e-mail não saiu (a Ville antes de 13/11/2026 era só app).

Hora de publicação no Vinted (`publicado_em`) e da 1ª vez que o radar viu o anúncio (`visto_em`),
pedido do Daniel em 09/12/2026 ("pra vermos as diferenças"): as da 1ª montagem do items.json com
a oferta, porque uma coleta seguinte troca o "há 5 minutos" da página por "há 18 horas" e a
estimativa perde a precisão. A publicação vem do "há X" que a página mostrava na coleta
(votacao_items._publicado_em; no items.json desde 27/10/2026, antes disso pelo acervo) e nunca
fica depois da 1ª visita do radar (o "há 2 horas" arredonda para baixo).

O que o arquivo NÃO filtra: arquivadas, "não gostei"/"discordo", as marcadas com "Já comprei"
na própria aba e as que o cliente mandou em Decisões › Comprei. Isso sai no navegador, pela API
do app (GET /api/archive, /api/reactions, /api/compradas, /api/exemplos), como a tela Ofertas já
faz com as arquivadas: o job deploy não tem acesso ao Redis (nenhum segredo novo) e o cliente
pode arquivar entre um deploy e outro.

Uso:
    python -m src.build.perdidas            # a cada deploy, depois do votacao_items
    python -m src.build.perdidas --semear   # refaz o arquivo pelo histórico do git do items.json
                                            # (uma vez; precisa do histórico completo do main)
    python -m src.build.perdidas --emails   # só põe a hora do e-mail no arquivo que já existe, pelo
                                            # histórico do git dos registros do e-mail (uma vez)
"""
import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import APP_DESDE, VILLE_APP_DESDE, VILLE_EMAIL
from .votacao_items import _num, _publicado_em, _recente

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

# Registros do e-mail (ver o começo do arquivo).
REGISTROS_EMAIL = (DATA / "notificados.json", DATA / "notificados-ville.json")
# E-mail da Ville ligado em 13/11/2026 18:10 BRT (commit f90218a). Antes disso o registro dela era o
# do modo sombra: anúncio anotado, sem e-mail.
VILLE_EMAIL_DESDE = datetime(2026, 11, 13, 21, 10, 59, tzinfo=timezone.utc)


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


def _linha_do_tempo(it: dict, a: dict | None) -> dict:
    """Publicação no Vinted e 1ª visita do radar (ver o começo do arquivo). `it` é a oferta no
    items.json; `a`, o anúncio no acervo (para os items.json de antes de 27/10/2026)."""
    a = a or {}
    visto = _dt(it.get("primeiro_visto")) or _dt(a.get("primeiro_visto")) or _dt(a.get("coletado_em"))
    pub = _dt(it.get("publicado_em")) or _dt(_publicado_em(a))
    if pub and visto and pub > visto:
        pub = visto
    return {k: _iso(v) for k, v in (("publicado_em", pub), ("visto_em", visto)) if v}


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


def _primeiro(*horas: datetime | None) -> datetime | None:
    validas = [h for h in horas if h]
    return min(validas) if validas else None


def _foi_email(marca: str | None, quando: datetime, ville_email: bool = VILLE_EMAIL) -> bool:
    """O registro foi um e-mail de verdade (e não a Ville anotada em modo sombra)."""
    return marca != "vilebrequin" or (ville_email and quando >= VILLE_EMAIL_DESDE)


def _somar_emails(emails: dict[str, datetime], registro: object, ville_email: bool = VILLE_EMAIL) -> None:
    """Junta um registro do e-mail (id → {notificado_em, marca, …}) em `emails`, ficando a 1ª hora."""
    if not isinstance(registro, dict):
        return
    for id_, e in registro.items():
        quando = _dt(e.get("notificado_em")) if isinstance(e, dict) else None
        if quando and _foi_email(e.get("marca"), quando, ville_email):
            emails[str(id_)] = _primeiro(emails.get(str(id_)), quando)


def carregar_emails() -> dict[str, datetime]:
    """id → hora do e-mail, pelos registros do e-mail de agora (os dos dois jobs)."""
    emails: dict[str, datetime] = {}
    for caminho in REGISTROS_EMAIL:
        try:
            _somar_emails(emails, json.loads(caminho.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return emails


def _preencher_emails(estado: dict, emails: dict[str, datetime]) -> None:
    """Põe a hora do e-mail (ou uma mais antiga) nas perdidas e em quem está no registro do app."""
    for reg in [*(estado.get("itens") or []), *(estado.get("no_app") or {}).values()]:
        quando = _primeiro(_dt(reg.get("email_em")), emails.get(str(reg.get("id") or "")))
        if quando:
            reg["email_em"] = _iso(quando)


def atualizar(estado: dict, itens_app: list[dict], acervo: dict, agora: datetime,
              entrada_estimada: bool = False, emails: dict[str, datetime] | None = None) -> dict:
    """Uma montagem do items.json: registra quem entrou e resolve quem saiu.
    `entrada_estimada`: sem registro anterior (1ª vez sem --semear), a hora de entrada dos que já
    estão na lista é o primeiro_visto deles, não a desta montagem.
    `emails`: id → hora do e-mail (carregar_emails), para guardar a de quem está ou esteve no app."""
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
        # Card com os dados mais recentes (o preço pode ter caído, a foto pode ter trocado); a hora
        # do e-mail, a de publicação e a da 1ª visita já guardadas continuam.
        antes = no_app.get(id_) or {}
        guardadas = {k: antes[k] for k in ("publicado_em", "visto_em", "email_em") if antes.get(k)}
        no_app[id_] = {"entrou_em": _iso(entrou), **_cartao(it),
                       **_linha_do_tempo(it, acervo.get(id_)), **guardadas}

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
    # Também nas perdidas: o e-mail pode sair depois de a oferta deixar a lista (a Ville avisa no
    # job dela, e a venda pode ser vista antes).
    if emails:
        _preencher_emails(estado, emails)
    return estado


def _saida(estado: dict) -> dict:
    return {
        "gerado_em": _iso(datetime.now(timezone.utc)),
        # A partir de quando a lista do app vale como "ao vivo" (e-mail + app), por marca.
        "desde": DESDE,
        # A partir de quando a marca tem e-mail (antes disso, perdida sem e-mail é o esperado).
        "email_desde": {"sundek": APP_DESDE, "vilebrequin": _iso(VILLE_EMAIL_DESDE)},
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


def _versoes_git(caminhos: list[str], desde: str | None = None):
    """(hora do commit, conteúdo) de cada versão dos arquivos que o git guarda, da mais velha para
    a mais nova; conteúdo None = o arquivo foi apagado naquele commit."""
    git = ["git", "-C", str(ROOT)]
    if subprocess.run(git + ["rev-parse", "--is-shallow-repository"], capture_output=True,
                      text=True).stdout.strip() == "true":
        sys.exit("--semear e --emails precisam do histórico completo (o checkout está raso: git fetch --unshallow).")
    log = subprocess.run(git + ["log", "--reverse", "--format=C %ct", "--raw", "--no-abbrev"]
                         + ([f"--since={desde}"] if desde else []) + ["--", *caminhos],
                         capture_output=True, text=True, check=True).stdout
    versoes, ts = [], None
    for linha in log.splitlines():
        if linha.startswith("C "):
            ts = int(linha.split()[1])
        elif linha.startswith(":") and ts is not None:
            versoes.append((ts, linha.split()[3]))
    leitor = subprocess.Popen(git + ["cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        for ts, blob in versoes:
            if set(blob) == {"0"}:
                yield ts, None
                continue
            leitor.stdin.write(f"{blob}\n".encode())
            leitor.stdin.flush()
            tamanho = int(leitor.stdout.readline().split()[2])
            conteudo = leitor.stdout.read(tamanho)
            leitor.stdout.read(1)
            yield ts, conteudo
    finally:
        leitor.stdin.close()
        leitor.wait()


def emails_do_historico() -> dict[str, datetime]:
    """id → hora do primeiro e-mail, por todas as versões dos registros do e-mail desde a semana
    antes da era ao vivo (o registro de agora já podou as antigas) e pelos registros de agora.
    A Ville teve e-mail de 13/11/2026 até hoje sem interrupção: vale a data, não o config de agora."""
    emails = carregar_emails()
    desde = (_dt(APP_DESDE) - timedelta(days=7)).date().isoformat()
    for _, conteudo in _versoes_git([str(c.relative_to(ROOT)) for c in REGISTROS_EMAIL], desde):
        try:
            _somar_emails(emails, json.loads(conteudo or b"{}"), ville_email=True)
        except ValueError:
            continue
    return emails


def semear(acervo: dict) -> dict:
    """Refaz o registro rodando `atualizar` em cada versão do items.json que o git guarda (cada
    commit "data: history+items" do job deploy é uma montagem publicada), com a hora do commit.
    A hora do e-mail vem depois, do histórico dos registros do e-mail."""
    estado: dict = {}
    n = 0
    for ts, conteudo in _versoes_git(["votacao/public/items.json"]):
        n += 1
        agora = datetime.fromtimestamp(ts, timezone.utc)
        if conteudo is None:
            itens = []
        else:
            try:
                itens = json.loads(conteudo)
            except ValueError:
                continue
        atualizar(estado, _do_app(itens, acervo), acervo, agora)
    print(f"semeado com {n} versões do items.json")
    _preencher_emails(estado, emails_do_historico())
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
    ap.add_argument("--emails", action="store_true",
                    help="só põe a hora do e-mail no arquivo que já existe, pelo histórico do git dos registros do e-mail")
    args = ap.parse_args()

    anterior = None
    if args.semear:
        estado = semear(carregar_acervo())
    elif args.emails:
        if not OUT.exists():
            sys.exit("perdidas.json não existe: rode com --semear.")
        anterior = json.loads(OUT.read_text(encoding="utf-8"))
        estado = json.loads(json.dumps({"itens": anterior.get("itens") or [], "no_app": anterior.get("no_app") or {}}))
        _preencher_emails(estado, emails_do_historico())
    else:
        if not ITEMS.exists():
            print("items.json não existe — perdidas.json fica como está.")
            return
        acervo = carregar_acervo()
        anterior = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
        estado = json.loads(json.dumps({"itens": (anterior or {}).get("itens") or [],
                                        "no_app": (anterior or {}).get("no_app") or {}}))
        itens_app = json.loads(ITEMS.read_text(encoding="utf-8"))
        atualizar(estado, itens_app, acervo, datetime.now(timezone.utc), entrada_estimada=anterior is None,
                  emails=carregar_emails())

    novo = _saida(estado)
    if anterior and all(anterior.get(k) == novo[k] for k in ("desde", "email_desde", "itens", "no_app")):
        # Nada mudou: não regrava (senão o gerado_em sozinho viraria uma linha nova no commit da rodada).
        print(f"perdidas.json sem mudança ({len(novo['itens'])} vendidas no app, {len(novo['no_app'])} no registro)")
        return
    OUT.write_text(json.dumps(novo, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    com_email = sum(1 for x in novo["itens"] if x.get("email_em"))
    print(f"OK -> {OUT}  (vendidas enquanto estavam no app, antes do filtro de arquivadas: "
          f"{_resumo(estado.get('itens') or [])}; {com_email} com e-mail; "
          f"no app agora: {len(estado.get('no_app') or {})})")


if __name__ == "__main__":
    main()
