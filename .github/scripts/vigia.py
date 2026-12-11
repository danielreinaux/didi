#!/usr/bin/env python3
"""Vigia do radar (vigia.yml), reescrito em 09/12/2026. Só biblioteca padrão + `gh`.

Fica acordado na janela das rodadas (RADAR_INICIO–RADAR_FIM, BRT, "H:MM") e faz duas coisas:

1. A cada VIGIA_PASSO_S (2 min) confere a corrente de rodadas (scrape-cron.yml). Se não há rodada
   andando e a última terminou há mais de PARADA_MAX_S (7 min), dispara outra. Antes eram 5 min
   entre conferências e 12 min de folga: até ~17 min de radar parado.
   "Andando" agora quer dizer andando de verdade:
   - rodada "in_progress" há menos de RODANDO_MAX_S (75 min; o job tem teto de 60);
   - rodada na fila ("queued"/"pending"/"waiting") há menos de FILA_MAX_S (15 min).
   Em 07/12/2026 a 47899497755 ficou "queued" para sempre, sem job (o GitHub recusa até o
   force-cancel). O vigia antigo contava qualquer rodada não terminada e passou o dia achando que
   a corrente andava: radar parado de 07/12 16h11 a 08/12 18h51.

2. A cada SAUDE_A_CADA voltas (10 min) confere o que o verde do Actions não mostra e abre uma
   issue no repositório (rótulo `radar-alerta`; o GitHub avisa o dono por e-mail/app) quando há
   problema, comenta se continua (no máximo a cada 2 h) e fecha sozinho quando resolve:
   - saldo do OpenRouter baixo (ele zerou 4 vezes desde novembro e o radar seguia "verde");
   - rodadas falhando seguido (qual passo);
   - busca da Espanha sem trazer anúncio (data/saude.json, montado no job 'deploy');
   - anúncio parado sem análise porque a IA falhou;
   - oferta no app que não virou e-mail;
   - app (items/saude) sem atualizar;
   - app publicado (o que o cliente vê) velho: o deploy na Vercel falhando (token vencido, como em
     22–23/11/2026) não aparece em data/saude.json, que é commitado antes do deploy;
   - corrente caindo e sendo religada várias vezes.
   Com o secret ALERTA_TO (e o SMTP do notify), também manda um e-mail curto ao abrir e ao fechar.
   Os alertas comuns NUNCA vão para o e-mail do cliente. A exceção é o SALDO (11/12/2026, pedido
   do Daniel): o aviso de créditos acabando, o de quase zerado e o de recarregado vão para o dono
   (ALERTA_TO), para o cliente (NOTIFY_TO) e para os extras de SALDO_TO.

No fim da janela confere se o despertador (que religa as rodadas de manhã) está de pé e chama um
se não estiver. Perto do limite de 6 h do job chama o próximo vigia. Cada rodada também confere
se o vigia está de pé (passo "Dispara a próxima rodada"): um religa o outro.

Teste local sem efeito nenhum: VIGIA_ENSAIO=1 (só imprime o que dispararia/abriria), com
VIGIA_VOLTAS=N para parar depois de N voltas e RADAR_INICIO/RADAR_FIM para simular a janela.
"""
from __future__ import annotations

import json
import os
import smtplib
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText

BRT = timezone(timedelta(hours=-3))
REPO = os.environ.get("REPO") or os.environ.get("GITHUB_REPOSITORY") or "danielreinaux/didi"
def _min_dia(s: str) -> int:
    """"5:30", "05:30" ou "7" -> minutos desde a meia-noite."""
    h, _, m = s.strip().partition(":")
    return int(h) * 60 + int(m or 0)


INICIO = _min_dia(os.environ.get("RADAR_INICIO") or "5:30")   # minutos do dia, BRT
FIM = _min_dia(os.environ.get("RADAR_FIM") or "20:00")
PASSO_S = int(os.environ.get("VIGIA_PASSO_S") or 120)
FOLGA_S = int(os.environ.get("VIGIA_FOLGA_S") or 120)      # largada: o despertador acabou de disparar
VOLTAS = int(os.environ.get("VIGIA_VOLTAS") or 0)           # 0 = até o fim da janela (teste: N)
ENSAIO = os.environ.get("VIGIA_ENSAIO") == "1"
PARADA_MAX_S = 7 * 60
FILA_MAX_S = 15 * 60
RODANDO_MAX_S = 75 * 60
LIMITE_JOB_S = 5 * 3600 + 30 * 60
SAUDE_A_CADA = 5

# Limites dos alertas
# Saldo do OpenRouter (11/12/2026, pedido do Daniel: "alerta quando a IA tiver os tokens acabando", por
# e-mail para ele e para o cliente). Dois níveis, cada um com e-mail ao abrir; o de aviso fecha (e manda
# "recarregado") só quando o saldo passa de SALDO_AVISO_USD + SALDO_FOLGA_USD, para não repetir e-mail
# com o saldo oscilando perto do limite.
# Aviso só pelo valor (Daniel, 11/12/2026: "na real quando tiver abaixo de 2,5"); era < US$ 4 ou < 3 dias.
SALDO_AVISO_USD = float(os.environ.get("SALDO_AVISO_USD") or 2.5)
SALDO_URGENTE_USD = float(os.environ.get("SALDO_URGENTE_USD") or 1.5)  # ou quando dá para menos de 1 dia
SALDO_FOLGA_USD = 1.0
RITMO_PADRAO_USD_DIA = 1.3  # média do radar em nov–dez/2026, se a API não der o uso da semana
LINK_RECARGA = "https://openrouter.ai/settings/credits"
FALHAS_MIN = 3              # de FALHAS_JANELA rodadas terminadas (sem contar as canceladas)
FALHAS_JANELA = 8
COLETA_MAX_MIN = 20         # busca da Espanha sem trazer anúncio
IA_MAX_MIN = 30             # anúncio parado sem análise
EMAIL_MAX_MIN = 15          # oferta no app sem e-mail
SAUDE_MAX_MIN = 25          # data/saude.json (job 'deploy') sem atualizar
SITE_MAX_MIN = 80           # app publicado velho (o deploy roda na rodada que muda ofertas e em toda
                            # rodada dos primeiros 15 min de cada hora; 80 min = deploy falhando)
SITE_STATUS = os.environ.get("SITE_STATUS") or "https://votacao-two.vercel.app/status.json"
RELIGADAS_MAX = 2           # religadas da corrente em 60 min
COMENTA_A_CADA_S = 2 * 3600
ROTULO = "radar-alerta"

TITULOS = {
    "saldo": "Saldo do OpenRouter acabando",
    "saldo_urgente": "Saldo do OpenRouter quase zerado",
    "falhas": "Rodadas do radar falhando",
    "coleta": "Busca do Vinted sem trazer anúncios",
    "ia": "Anúncios parados sem análise da IA",
    "email": "Oferta no app sem e-mail",
    "app": "App e saúde do radar sem atualizar",
    "site": "App publicado (Vercel) desatualizado",
    "corrente": "Corrente de rodadas caindo",
}


def agora() -> datetime:
    return datetime.now(timezone.utc)


def hhmm(t: datetime | None) -> str:
    return t.astimezone(BRT).strftime("%d/%m %H:%M") if t else "?"


def log(msg: str) -> None:
    print(f"{agora().astimezone(BRT).strftime('%d/%m %H:%M')} {msg}", flush=True)


def quando(s) -> datetime | None:
    if not s:
        return None
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def gh(*args: str, escreve: bool = False, timeout: int = 60) -> str | None:
    """Roda o `gh`. Comando que escreve (dispara, abre/comenta/fecha issue) só imprime no ensaio."""
    if escreve and ENSAIO:
        print("    [ensaio] gh " + " ".join(a if len(a) < 80 else a[:77] + "..." for a in args), flush=True)
        return ""
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as e:
        log(f"gh {args[0]} {args[1] if len(args) > 1 else ''}: {e}")
        return None
    if r.returncode != 0:
        log(f"gh {' '.join(args[:3])}: {r.stderr.strip()[:200]}")
        return None
    return r.stdout


def gh_json(*args: str):
    out = gh(*args)
    if out is None:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


def disparar(workflow: str, *extra: str) -> bool:
    """`gh workflow run` com 6 tentativas (o GitHub às vezes responde HTTP 500 no dispatch)."""
    for i in range(6):
        if gh("workflow", "run", workflow, "--repo", REPO, "--ref", "main", *extra, escreve=True) is not None:
            return True
        log(f"dispatch de {workflow} falhou ({i + 1}/6) — de novo em 20 s")
        time.sleep(20)
    return False


def rodadas(workflow: str, n: int = 10) -> list[dict] | None:
    return gh_json("run", "list", "-R", REPO, "--workflow", workflow, "-L", str(n),
                   "--json", "databaseId,status,conclusion,createdAt,updatedAt,event")


def idade_s(r: dict, t: datetime) -> float:
    c = quando(r.get("createdAt"))
    return (t - c).total_seconds() if c else 0.0


def andando(r: dict, t: datetime) -> bool:
    st = r.get("status")
    if st == "completed":
        return False
    if st == "in_progress":
        return idade_s(r, t) < RODANDO_MAX_S
    return idade_s(r, t) < FILA_MAX_S  # queued / pending / waiting / requested


def presa(r: dict, t: datetime) -> bool:
    return r.get("status") != "completed" and not andando(r, t)


def na_janela(t: datetime) -> bool:
    b = t.astimezone(BRT)
    return INICIO <= b.hour * 60 + b.minute < FIM


# ---------------------------------------------------------------------------------------------
# Alertas (issues)
# ---------------------------------------------------------------------------------------------
class Alertas:
    def __init__(self) -> None:
        self.abertas: dict[str, dict] = {}   # chave -> {"numero", "comentado"}
        self.ok_seguidos: dict[str, int] = {}
        self._carregou = False

    def _carregar(self) -> None:
        if self._carregou:
            return
        gh("label", "create", ROTULO, "-R", REPO, "--color", "B60205", "--force",
           "--description", "Problema no radar visto pelo vigia (abre e fecha sozinho)", escreve=True)
        lista = gh_json("issue", "list", "-R", REPO, "--label", ROTULO, "--state", "open",
                        "--json", "number,body", "-L", "50")
        if lista is None:
            return  # tenta de novo na próxima conferência
        for it in lista:
            corpo = it.get("body") or ""
            for chave in TITULOS:
                if f"<!-- radar:{chave} -->" in corpo:
                    self.abertas[chave] = {"numero": it["number"], "comentado": time.time()}
        self._carregou = True
        if self.abertas:
            abertas = ", ".join("%s #%s" % (k, v["numero"]) for k, v in self.abertas.items())
            log(f"alertas já abertos: {abertas}")

    def aplicar(self, problemas: dict[str, str]) -> None:
        self._carregar()
        if not self._carregou:
            return
        t = agora()
        for chave, texto in problemas.items():
            self.ok_seguidos[chave] = 0
            corpo = f"{texto}\n\nVisto pelo vigia em {hhmm(t)} (BRT)."
            if chave not in self.abertas:
                titulo = f"[radar] {TITULOS[chave]}"
                dono = os.environ.get("GITHUB_REPOSITORY_OWNER") or REPO.split("/")[0]
                out = gh("issue", "create", "-R", REPO, "--title", titulo, "--label", ROTULO,
                         "--body", f"<!-- radar:{chave} -->\n{corpo}\n\nEsta issue fecha sozinha quando "
                                   f"o problema some (vigia.yml). @{dono}", escreve=True)
                if out is not None:
                    num = out.strip().rstrip("/").split("/")[-1]
                    self.abertas[chave] = {"numero": int(num) if num.isdigit() else 0, "comentado": time.time()}
                    log(f"ALERTA aberto: {titulo} — {texto[:160]}")
                    if chave == "saldo" and "saldo_urgente" in problemas:
                        pass  # caiu direto no urgente: um e-mail só, o urgente
                    elif chave.startswith("saldo"):
                        email_saldo(chave)
                    else:
                        email(f"[radar] {TITULOS[chave]}", corpo)
            elif time.time() - self.abertas[chave]["comentado"] > COMENTA_A_CADA_S:
                num = str(self.abertas[chave]["numero"])
                if gh("issue", "comment", num, "-R", REPO, "--body", f"Continua: {corpo}", escreve=True) is not None:
                    self.abertas[chave]["comentado"] = time.time()
                    log(f"alerta continua (#{num}): {texto[:120]}")
        for chave in list(self.abertas):
            if chave in problemas:
                continue
            self.ok_seguidos[chave] = self.ok_seguidos.get(chave, 0) + 1
            if self.ok_seguidos[chave] < 2:  # duas conferências seguidas sem o problema
                continue
            num = str(self.abertas[chave]["numero"])
            if gh("issue", "close", num, "-R", REPO, "--comment",
                  f"Resolvido: o vigia não vê mais o problema desde {hhmm(t)} (BRT).", escreve=True) is not None:
                log(f"alerta resolvido e fechado: {TITULOS[chave]} (#{num})")
                if chave == "saldo":
                    email_saldo("recarregado")
                elif chave != "saldo_urgente":
                    email(f"[radar] Resolvido: {TITULOS[chave]}", f"O vigia não vê mais o problema desde {hhmm(t)}.")
                del self.abertas[chave]


def email(assunto: str, texto: str) -> None:
    """E-mail curto para o dono do radar (secret ALERTA_TO), se configurado. Nunca para o cliente."""
    para = os.environ.get("ALERTA_TO")
    user, pwd = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS")
    if not (para and user and pwd):
        return
    if ENSAIO:
        print(f"    [ensaio] e-mail: {assunto}", flush=True)
        return
    try:
        msg = MIMEText(texto + "\n\nIssues abertas: https://github.com/" + REPO + "/issues?q=label%3A" + ROTULO,
                       "plain", "utf-8")
        msg["Subject"], msg["From"], msg["To"] = assunto, user, para
        with smtplib.SMTP(os.environ.get("SMTP_HOST", "smtp.gmail.com"),
                          int(os.environ.get("SMTP_PORT", "587")), timeout=30) as s:
            s.starttls()
            s.login(user, pwd)
            s.sendmail(user, [p.strip() for p in para.split(",") if p.strip()], msg.as_string())
    except Exception as e:  # noqa: BLE001 — o alerta principal é a issue
        log(f"e-mail de alerta não saiu: {str(e)[:150]}")


def _brl(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def _dias(d: float) -> str:
    n = max(int(round(d)), 1)
    return f"{n} dia" + ("" if n == 1 else "s")


def texto_saldo(tipo: str) -> tuple[str, str]:
    """(assunto, corpo) do e-mail do saldo. tipo: saldo | saldo_urgente | recarregado."""
    s, ritmo, dias = SALDO_INFO.get("saldo", 0.0), SALDO_INFO.get("ritmo", RITMO_PADRAO_USD_DIA), SALDO_INFO.get("dias", 0.0)
    quando_txt = hhmm(SALDO_INFO.get("visto"))
    if tipo == "recarregado":
        return ("Radar: créditos da IA recarregados",
                f"Oi! Os créditos da IA foram recarregados: o saldo agora é de US$ {_brl(s)}, "
                f"o que dá para uns {_dias(dias)} no ritmo atual (~US$ {_brl(ritmo)} por dia).\n\n"
                "O radar segue analisando e avisando normalmente.\n\n"
                f"Conferido em {quando_txt} (horário de Brasília).")
    if tipo == "saldo_urgente":
        prazo = "menos de 1 dia" if dias < 1 else f"cerca de {_dias(dias)}"
        return (f"Radar: créditos da IA quase no fim (US$ {_brl(s)})",
                f"Oi! Os créditos da IA estão quase no fim: sobram US$ {_brl(s)}, {prazo} de uso.\n\n"
                "Quando zerar, o radar continua olhando o Vinted, mas para de analisar as peças e de mandar "
                "os avisos até a recarga. O que aparecer nesse meio-tempo é analisado depois da recarga.\n\n"
                f"Recarregar aqui: {LINK_RECARGA}\n\n"
                f"Conferido em {quando_txt} (horário de Brasília).")
    return (f"Radar: créditos da IA acabando (US$ {_brl(s)}, ~{_dias(dias)})",
            f"Oi! Só um aviso: os créditos da IA que analisa os anúncios estão acabando. O saldo está em "
            f"US$ {_brl(s)} e o radar gasta mais ou menos US$ {_brl(ritmo)} por dia, então dá para uns "
            f"{_dias(dias)}.\n\n"
            "Vale recarregar nos próximos dias para o radar não parar de avisar.\n\n"
            f"Recarregar aqui: {LINK_RECARGA}\n\n"
            f"Conferido em {quando_txt} (horário de Brasília).")


def email_saldo(tipo: str) -> None:
    """E-mail do saldo para o dono do radar E para o cliente (pedido do Daniel em 11/12/2026):
    ALERTA_TO + NOTIFY_TO + SALDO_TO (opcional, extras), sem repetir endereço."""
    destinos: list[str] = []
    for var in ("ALERTA_TO", "NOTIFY_TO", "SALDO_TO"):
        for e in (os.environ.get(var) or "").split(","):
            if e.strip() and e.strip().lower() not in [d.lower() for d in destinos]:
                destinos.append(e.strip())
    user, pwd = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS")
    assunto, corpo = texto_saldo(tipo)
    if ENSAIO:
        print(f"    [ensaio] e-mail do saldo para {len(destinos)} endereço(s): {assunto}", flush=True)
        if os.environ.get("VIGIA_MOSTRA_EMAIL") == "1":
            print(corpo, flush=True)
        return
    if not (destinos and user and pwd):
        log("e-mail do saldo sem destinatário ou SMTP configurado")
        return
    try:
        msg = MIMEText(corpo, "plain", "utf-8")
        msg["Subject"], msg["From"], msg["To"] = assunto, user, ", ".join(destinos)
        with smtplib.SMTP(os.environ.get("SMTP_HOST", "smtp.gmail.com"),
                          int(os.environ.get("SMTP_PORT", "587")), timeout=30) as smtp:
            smtp.starttls()
            smtp.login(user, pwd)
            smtp.sendmail(user, destinos, msg.as_string())
        log(f"e-mail do saldo enviado ({tipo}) para {len(destinos)} endereço(s)")
    except Exception as e:  # noqa: BLE001
        log(f"e-mail do saldo não saiu: {str(e)[:150]}")


# ---------------------------------------------------------------------------------------------
# Conferências de saúde
# ---------------------------------------------------------------------------------------------
def saldo_openrouter() -> float | None:
    chave = os.environ.get("OPENROUTER_API_KEY")
    if not chave:
        return None
    try:
        req = urllib.request.Request("https://openrouter.ai/api/v1/credits",
                                     headers={"Authorization": f"Bearer {chave}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.load(r).get("data") or {}
        return float(d.get("total_credits") or 0) - float(d.get("total_usage") or 0)
    except Exception as e:  # noqa: BLE001
        log(f"não li o saldo do OpenRouter: {str(e)[:120]}")
        return None


def ritmo_radar() -> float | None:
    """Gasto do radar em US$/dia pela chave do radar (/api/v1/key: uso da semana e do mês, em UTC).
    A conta do OpenRouter pode ter gasto de outras chaves; isso aparece no saldo, não aqui."""
    chave = os.environ.get("OPENROUTER_API_KEY")
    if not chave:
        return None
    try:
        req = urllib.request.Request("https://openrouter.ai/api/v1/key",
                                     headers={"Authorization": f"Bearer {chave}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.load(r).get("data") or {}
    except Exception as e:  # noqa: BLE001
        log(f"não li o uso da chave do OpenRouter: {str(e)[:120]}")
        return None
    t = agora()
    segunda = (t - timedelta(days=t.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    dias_semana = (t - segunda).total_seconds() / 86400
    dias_mes = (t - t.replace(day=1, hour=0, minute=0, second=0, microsecond=0)).total_seconds() / 86400
    try:
        if dias_semana >= 2 and d.get("usage_weekly") is not None:
            return float(d["usage_weekly"]) / dias_semana
        if dias_mes >= 2 and d.get("usage_monthly") is not None:
            return float(d["usage_monthly"]) / dias_mes
    except (TypeError, ValueError):
        pass
    return None


# Último saldo lido (para o e-mail do saldo, montado na hora de abrir o alerta).
SALDO_INFO: dict = {}


def site_gerado_em() -> datetime | None | str:
    """`gerado_em` do status.json do app PUBLICADO (o que o cliente abre). "erro" se não abriu."""
    try:
        req = urllib.request.Request(f"{SITE_STATUS}?vigia={int(time.time())}",
                                     headers={"User-Agent": "radar-vigia", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return quando((json.load(r) or {}).get("gerado_em"))
    except Exception as e:  # noqa: BLE001
        log(f"não abri o status.json do app publicado: {str(e)[:120]}")
        return "erro"


def ler_saude() -> dict | None:
    """data/saude.json do main (montado no job 'deploy'; src/build/saude.py)."""
    d = gh_json("api", f"repos/{REPO}/contents/data/saude.json?ref=main",
                "-H", "Accept: application/vnd.github.raw+json")
    return d if isinstance(d, dict) else None


def passos_com_falha(run_id) -> str:
    d = gh_json("run", "view", str(run_id), "-R", REPO, "--json", "jobs")
    nomes = []
    for job in (d or {}).get("jobs") or []:
        for st in job.get("steps") or []:
            if st.get("conclusion") == "failure":
                nomes.append(f"{job.get('name')}: {st.get('name')}")
    return "; ".join(nomes[:4])


ALERTAS: "Alertas | None" = None


class Memoria:
    """O que o vigia precisa lembrar entre uma conferência e outra."""

    def __init__(self) -> None:
        self.religadas: list[float] = []
        self.email_visto: dict[str, float] = {}  # id da oferta -> 1ª vez vista sem e-mail
        self.inicio_janela_s: float | None = None
        self.site_erros = 0


def conferir_saude(mem: Memoria, lista_rodadas: list[dict] | None) -> dict[str, str]:
    t = agora()
    problemas: dict[str, str] = {}
    # Folga da manhã: nos primeiros 20 min da janela a coleta e o app ainda estão "de ontem".
    manha = t.astimezone(BRT).replace(hour=INICIO // 60, minute=INICIO % 60, second=0, microsecond=0)
    aquecendo = (t - manha).total_seconds() < 20 * 60

    s = saldo_openrouter()
    if s is not None:
        ritmo = ritmo_radar() or RITMO_PADRAO_USD_DIA
        dias = s / ritmo if ritmo > 0 else 99.0
        SALDO_INFO.update(saldo=s, ritmo=ritmo, dias=dias, visto=t)
        abertas = ALERTAS.abertas if ALERTAS else {}
        texto = (f"Saldo do OpenRouter: US$ {s:.2f}; o radar gasta ~US$ {ritmo:.2f}/dia, dá para ~{dias:.1f} dia(s). "
                 f"Sem saldo, os anúncios ficam parados sem análise e não sai e-mail. Recarregar: {LINK_RECARGA}")
        if (s < SALDO_AVISO_USD
                or ("saldo" in abertas and s < SALDO_AVISO_USD + SALDO_FOLGA_USD)):
            problemas["saldo"] = texto
        if (s < SALDO_URGENTE_USD or dias < 1
                or ("saldo_urgente" in abertas and s < SALDO_URGENTE_USD + SALDO_FOLGA_USD)):
            problemas["saldo_urgente"] = texto

    terminadas = [r for r in (lista_rodadas or []) if r.get("status") == "completed"
                  and r.get("conclusion") in ("success", "failure")][:FALHAS_JANELA]
    falhas = [r for r in terminadas if r.get("conclusion") == "failure"]
    if len(falhas) >= FALHAS_MIN:
        ult = falhas[0]
        onde = passos_com_falha(ult.get("databaseId")) or "ver o log"
        problemas["falhas"] = (f"{len(falhas)} das últimas {len(terminadas)} rodadas falharam. Última: "
                               f"https://github.com/{REPO}/actions/runs/{ult.get('databaseId')} ({onde}).")

    sa = ler_saude()
    if sa is None:
        if not aquecendo:
            problemas["app"] = "Não consegui ler data/saude.json no main (o job 'deploy' não montou?)."
    else:
        gerado = quando(sa.get("gerado_em"))
        if not aquecendo and (gerado is None or (t - gerado).total_seconds() > SAUDE_MAX_MIN * 60):
            problemas["app"] = (f"O job 'deploy' (app + data/saude.json) não atualiza desde {hhmm(gerado)}. "
                                "O app do cliente pode estar mostrando oferta vendida ou sem as novas.")
        coleta, ia = [], []
        for marca, d in (sa.get("marcas") or {}).items():
            nome = "Sundek" if marca == "sundek" else "Ville"
            uc = quando(d.get("ultima_coleta"))
            if not aquecendo and (uc is None or (t - uc).total_seconds() > COLETA_MAX_MIN * 60):
                coleta.append(f"{nome}: último anúncio visto na busca em {hhmm(uc)}")
            desde = quando(d.get("aguardando_ia_desde"))
            if d.get("aguardando_ia") and desde and (t - desde).total_seconds() > IA_MAX_MIN * 60:
                ia.append(f"{nome}: {d['aguardando_ia']} anúncio(s), o mais antigo visto em {hhmm(desde)}")
        if coleta:
            problemas["coleta"] = ("A busca filtrada da Espanha não está trazendo anúncios (bloqueio do Vinted, "
                                   "página mudou ou rodada falhando). " + "; ".join(coleta) + ".")
        if ia:
            problemas["ia"] = ("Anúncios parados sem análise porque a chamada de IA falhou (saldo, chave ou "
                               "modelo fora do ar). Eles voltam sozinhos para a análise por 48 h. "
                               + "; ".join(ia) + ".")
        pend = {str(p.get("id")): p for p in sa.get("email_pendente") or []}
        agora_s = time.time()
        for i in list(mem.email_visto):
            if i not in pend:
                del mem.email_visto[i]
        for i in pend:
            mem.email_visto.setdefault(i, agora_s)
        velhos = [i for i, desde_s in mem.email_visto.items() if agora_s - desde_s > EMAIL_MAX_MIN * 60]
        if velhos:
            problemas["email"] = (f"{len(velhos)} oferta(s) estão no app há mais de {EMAIL_MAX_MIN} min sem e-mail "
                                  f"(ids {', '.join(velhos[:5])}). Ver o passo \"Notificar por email\" das rodadas "
                                  "(SMTP_PASS vencida?).")

    if not aquecendo:
        g = site_gerado_em()
        if g == "erro":
            mem.site_erros += 1
            if mem.site_erros >= 3:  # 3 conferências seguidas (30 min) sem abrir o app
                problemas["site"] = f"O app publicado não abre ({SITE_STATUS}) há 3 conferências seguidas."
        else:
            mem.site_erros = 0
            if g is None or (t - g).total_seconds() > SITE_MAX_MIN * 60:
                problemas["site"] = (f"O app que o cliente abre é de {hhmm(g)}: o deploy na Vercel não sobe há mais "
                                     f"de {SITE_MAX_MIN} min (token VERCEL_KEY vencido? Ver o passo \"Deploy no "
                                     "Vercel\" do job 'deploy'). As rodadas e os e-mails seguem.")

    corte = time.time() - 3600
    mem.religadas = [x for x in mem.religadas if x > corte]
    if len(mem.religadas) >= RELIGADAS_MAX:
        problemas["corrente"] = (f"O vigia precisou religar a corrente de rodadas {len(mem.religadas)} vezes na "
                                 "última hora (rodada que não chama a próxima ou que fica presa na fila).")
    return problemas


# ---------------------------------------------------------------------------------------------
def garantir_despertador() -> None:
    """Fim da janela: o despertador (que religa as rodadas de manhã) tem que estar de pé."""
    for _ in range(10):  # espera a última rodada do dia terminar (ela chama o despertador)
        lista = rodadas("scrape-cron.yml", 5)
        if lista is not None and not any(andando(r, agora()) for r in lista):
            break
        time.sleep(60 if not ENSAIO else 0)
    desp = rodadas("despertador.yml", 5)
    if desp is None:
        log("não consegui ler o despertador — o agendamento de reserva dele cobre")
        return
    if any(andando(r, agora()) or r.get("status") == "in_progress" for r in desp):
        log("despertador de pé — ele religa as rodadas de manhã")
        return
    log("::warning::nenhum despertador de pé no fim do dia — chamando um")
    disparar("despertador.yml")


def main() -> int:
    if os.environ.get("RODADA_CONTINUA") == "false":
        log("rodadas pausadas (RODADA_CONTINUA=false) — nada a fazer")
        return 0
    inicio = time.time()
    global ALERTAS
    mem = Memoria()
    alertas = ALERTAS = Alertas()
    if FOLGA_S:
        time.sleep(FOLGA_S)
    volta = 0
    while True:
        t = agora()
        if not na_janela(t):
            log("fora da janela das rodadas")
            garantir_despertador()
            return 0
        lista = rodadas("scrape-cron.yml", 10)
        if lista is None:
            log("não consegui ler as rodadas — confiro de novo na próxima volta")
        else:
            presas = [str(r.get("databaseId")) for r in lista if presa(r, t)]
            if presas:
                log(f"::warning::rodada(s) presa(s), ignorada(s): {', '.join(presas)}")
            if not any(andando(r, t) for r in lista):
                ultima = max((quando(r.get("updatedAt")) for r in lista if r.get("updatedAt")), default=None)
                parada = (t - ultima).total_seconds() if ultima else 10 ** 9
                if parada > PARADA_MAX_S:
                    log(f"nenhuma rodada andando há {parada / 60:.0f} min — religando a corrente")
                    if disparar("scrape-cron.yml", "-f", "automatico=true"):
                        mem.religadas.append(time.time())
        if volta % SAUDE_A_CADA == 0:
            try:
                problemas = conferir_saude(mem, lista)
                if problemas:
                    log("saúde: " + " | ".join(f"{k}: {v[:90]}" for k, v in problemas.items()))
                alertas.aplicar(problemas)
            except Exception as e:  # noqa: BLE001 — a conferência de saúde nunca derruba o vigia
                log(f"conferência de saúde falhou: {e!r}"[:200])
        volta += 1
        if VOLTAS and volta >= VOLTAS:
            log(f"fim do teste ({volta} voltas)")
            return 0
        if time.time() - inicio > LIMITE_JOB_S:
            log("perto do limite de 6 h do job — chamando o próximo vigia")
            disparar("vigia.yml")
            return 0
        time.sleep(PASSO_S)


if __name__ == "__main__":
    sys.exit(main())
