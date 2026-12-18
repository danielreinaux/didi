"""Pedido de fotos do Ralph Lauren, fase 1 "um toque" (13/12/2026).

Nenhum robô manda mensagem no Vinted. O radar põe no Telegram um cartão por anúncio promissor
(status "pedir_fotos") com:
  💬 Abrir chat no Vinted  → https://www.vinted.<tld>/inbox/want_it?receiver_id=<vendedor>&item_id=<id>
  📋 Copiar mensagem       → texto pronto no idioma do vendedor, pedindo SÓ as fotos que faltam
  ✅ Pedi / ⏭ Pular        → o operador marca o que fez
O operador cola e envia pelo app do Vinted. Quando o vendedor responde, o operador RESPONDE AO
CARTÃO no Telegram com as fotos (salvas do chat ou print); o radar baixa, junta às fotos do anúncio
e a IA reanalisa na rodada seguinte; o resultado volta como resposta no cartão.
Por quê: os Termos do Vinted (out/2026) proíbem bots e mensagens em massa; a fase 2 (robô numa VPS
com IP fixo) só depois de medir resposta dos vendedores (reports/Pedido de fotos no Vinted.md).

Uso (job `ralph`, depois de classify.ralph_run):
    python -m src.classify.ralph_pedidos            # lê botões/fotos, prazos, resultados e cartões novos
    python -m src.classify.ralph_pedidos --seco     # mostra os cartões que mandaria, sem Telegram
Estado em data/ralph/pedidos.json; no item: item["pedido_fotos"].
"""
from __future__ import annotations

import argparse
import html
import json
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from ..config import (RALPH_PEDIDO_MAX_HORAS, RALPH_PEDIDO_PRAZO_H, RALPH_PEDIDO_SCORE_MIN,
                      RALPH_PEDIDOS_DIA, RALPH_PEDIDOS_POR_RODADA, RALPH_PEDIDOS_TELEGRAM)
from ..notify import telegram as tg
from .ralph_filtro import _norm
from .ralph_run import carregar, salvar

ESTADO = Path(__file__).resolve().parent.parent.parent / "data" / "ralph" / "pedidos.json"
MADRI = ZoneInfo("Europe/Madrid")
MAX_FOTOS_VENDEDOR = 8

# ---------- textos ----------
# "QR" fica fora do texto de propósito: o chat do Vinted alerta contra QR codes (filtro de spam).
FOTOS_TXT = {
    "es": {"etiqueta_superior": "la etiqueta del cuello", "etiqueta_qr": "la etiqueta interior con el código",
           "etiqueta_lavagem": "la etiqueta de lavado/composición", "peca_inteira": "la prenda entera de frente",
           "logo_bordado": "el logo bordado de cerca", "costura_interna_logo": "el logo por dentro (el revés del bordado)"},
    "en": {"etiqueta_superior": "the neck label", "etiqueta_qr": "the inner label with the code",
           "etiqueta_lavagem": "the care/composition label", "peca_inteira": "the whole item from the front",
           "logo_bordado": "a close-up of the embroidered logo",
           "costura_interna_logo": "the inside of the logo (back of the embroidery)"},
    "fr": {"etiqueta_superior": "l'étiquette du col", "etiqueta_qr": "l'étiquette intérieure avec le code",
           "etiqueta_lavagem": "l'étiquette de lavage/composition", "peca_inteira": "le vêtement entier de face",
           "logo_bordado": "le logo brodé de près", "costura_interna_logo": "l'envers du logo brodé (à l'intérieur)"},
    "nl": {"etiqueta_superior": "het neklabel", "etiqueta_qr": "het binnenlabel met de code",
           "etiqueta_lavagem": "het was-/samenstellingslabel", "peca_inteira": "het hele kledingstuk van voren",
           "logo_bordado": "het geborduurde logo van dichtbij",
           "costura_interna_logo": "de binnenkant van het logo (achterkant van het borduurwerk)"},
    "de": {"etiqueta_superior": "das Nackenetikett", "etiqueta_qr": "das Innenetikett mit dem Code",
           "etiqueta_lavagem": "das Wasch-/Materialetikett", "peca_inteira": "das ganze Teil von vorne",
           "logo_bordado": "das gestickte Logo aus der Nähe",
           "costura_interna_logo": "die Innenseite des Logos (Rückseite der Stickerei)"},
    "it": {"etiqueta_superior": "l'etichetta del collo", "etiqueta_qr": "l'etichetta interna con il codice",
           "etiqueta_lavagem": "l'etichetta di lavaggio/composizione", "peca_inteira": "il capo intero di fronte",
           "logo_bordado": "il logo ricamato da vicino",
           "costura_interna_logo": "il rovescio del logo ricamato (all'interno)"},
}
E_TXT = {"es": " y ", "en": " and ", "fr": " et ", "it": " e ", "nl": " en ", "de": " und "}
MODELOS = {
    "es": ["¡Hola! Me interesa la prenda. ¿Me podrías mandar fotos de {lista}? Con buena luz, si puede ser. ¡Gracias!",
           "Hola, buenas. Antes de comprar, ¿podrías enviarme fotos de {lista}? Que se vean nítidas. ¡Muchas gracias!",
           "¡Hola! ¿Sería posible ver {lista}? Es para comprobar la prenda antes de comprarla. ¡Gracias!"],
    "en": ["Hi! I'm interested in this. Could you send photos of {lista}, please? In good light if possible. Thanks!",
           "Hello, before buying, could you send me photos of {lista}? Clear ones if possible. Many thanks!",
           "Hi! Would it be possible to see {lista}? Just checking the item before I buy. Thank you!"],
    "fr": ["Bonjour ! L'article m'intéresse. Pourriez-vous m'envoyer des photos de {lista} ? Avec une bonne lumière si possible. Merci !",
           "Bonjour, avant d'acheter, pourriez-vous m'envoyer des photos de {lista} ? Bien nettes si possible. Merci beaucoup !",
           "Bonjour ! Serait-il possible de voir {lista} ? C'est pour vérifier l'article avant l'achat. Merci !"],
    "nl": ["Hoi! Ik ben geïnteresseerd. Kun je foto's sturen van {lista}? Graag met goed licht. Bedankt!",
           "Hallo, voordat ik koop: kun je me foto's sturen van {lista}? Graag scherp. Alvast bedankt!",
           "Hoi! Zou ik {lista} mogen zien? Even controleren voordat ik koop. Dank je wel!"],
    "de": ["Hallo! Der Artikel interessiert mich. Könntest du mir Fotos von {lista} schicken? Gerne bei gutem Licht. Danke!",
           "Hallo, bevor ich kaufe: Könntest du mir Fotos von {lista} senden? Gerne scharf. Vielen Dank!",
           "Hallo! Wäre es möglich, {lista} zu sehen? Nur zur Kontrolle vor dem Kauf. Danke schön!"],
    "it": ["Ciao! Il capo mi interessa. Potresti mandarmi le foto di {lista}? Con buona luce se possibile. Grazie!",
           "Ciao, prima di comprare potresti inviarmi le foto di {lista}? Ben nitide se possibile. Grazie mille!",
           "Ciao! Sarebbe possibile vedere {lista}? È per controllare il capo prima dell'acquisto. Grazie!"],
}
FOTOS_PT = {"etiqueta_superior": "etiqueta do pescoço", "etiqueta_qr": "etiqueta QR",
            "etiqueta_lavagem": "etiqueta de lavagem", "peca_inteira": "peça inteira",
            "logo_bordado": "logo bordado", "costura_interna_logo": "avesso do bordado"}
_PISTAS = {
    "fr": r"\b(taille|pull|sweat|homme|veste|capuche|manches|bleu|marine|noir|blanc|gris|zippe|col|marron)\b",
    "it": r"\b(taglia|felpa|uomo|maglione|maglia|cerniera|blu|nero|bianco|grigio|cappuccio|zip intera)\b",
    "es": r"\b(talla|sudadera|hombre|jersey|cremallera|camiseta|azul|negro|blanco|gris oscuro|capucha|chaqueta)\b",
    "nl": r"\b(maat|trui|rits|heren|capuchon|donkerblauw|zwart|wit)\b",
    "de": r"\b(grosse|herren|kapuze|reissverschluss|dunkelblau|schwarz|weiss|gestickt)\b",
    "en": r"\b(size|mens|men|jumper|hoodie|navy|black|white|grey|small|medium|large|zip up)\b",
}


def idioma(it: dict) -> str:
    """Idioma do vendedor pelo título (o vinted.es mostra anúncios da França, Itália...); empate → site."""
    t = _norm(it.get("titulo") or "")
    pontos = {k: len(re.findall(rx, t)) for k, rx in _PISTAS.items()}
    padrao = "en" if it.get("site") == "uk" else "es"
    melhor = max(pontos, key=lambda k: (pontos[k], k == padrao))
    return melhor if pontos[melhor] > 0 else padrao


def texto_pedido(it: dict, faltam: list[str], lingua: str) -> str:
    nomes = [FOTOS_TXT[lingua][f] for f in faltam if f in FOTOS_TXT[lingua]]
    lista = nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + E_TXT[lingua] + nomes[-1]
    # variação estável por anúncio (texto repetido igual em série é sinal de spam)
    return random.Random(int(it["id"])).choice(MODELOS[lingua]).format(lista=lista)


def vendedor_id(it: dict) -> str | None:
    m = re.search(r"/member/(\d+)", ((it.get("vendedor") or {}).get("url") or ""))
    return m.group(1) if m else None


def link_chat(it: dict) -> str | None:
    vid = vendedor_id(it)
    if not vid:
        return None
    tld = "co.uk" if it.get("site") == "uk" else "es"
    return f"https://www.vinted.{tld}/inbox/want_it?receiver_id={vid}&item_id={it['id']}"


# ---------- estado ----------

def _agora() -> datetime:
    return datetime.now(timezone.utc)


def carregar_estado() -> dict:
    try:
        e = json.loads(ESTADO.read_text(encoding="utf-8"))
    except FileNotFoundError:
        e = {}
    e.setdefault("offset", 0)
    e.setdefault("cartoes", {})   # message_id → item id
    e.setdefault("grupos", {})    # media_group_id → item id (álbum de fotos respondendo ao cartão)
    e.setdefault("por_dia", {})   # data de Madri → cartões enviados
    return e


def salvar_estado(e: dict) -> None:
    hoje = datetime.now(MADRI).date()
    e["por_dia"] = {d: n for d, n in e["por_dia"].items() if d >= (hoje - timedelta(days=14)).isoformat()}
    ESTADO.write_text(json.dumps(e, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------- cartão ----------

def _teclado(it: dict, texto: str, marcado: str = "", copiar: bool = True) -> dict:
    linhas = []
    chat = link_chat(it)
    l1 = [{"text": "💬 Abrir chat no Vinted", "url": chat}] if chat else []
    if copiar and len(texto) <= 256:   # limite do botão de copiar
        l1.append({"text": "📋 Copiar mensagem", "copy_text": {"text": texto}})
    if l1:
        linhas.append(l1)
    if marcado:
        linhas.append([{"text": marcado, "callback_data": "nada"}])
    else:
        linhas.append([{"text": "✅ Pedi", "callback_data": f"pedi:{it['id']}"},
                       {"text": "⏭ Pular", "callback_data": f"pular:{it['id']}"}])
    linhas.append([{"text": "Ver anúncio", "url": it["url"]}])
    return {"inline_keyboard": linhas}


def legenda(it: dict, texto: str, lingua: str) -> str:
    an = it.get("analise") or {}
    faltam = ", ".join(FOTOS_PT.get(f, f) for f in an.get("fotos_faltando") or [])
    e = html.escape
    pais = "🇬🇧 Vinted UK" if it.get("site") == "uk" else "🇪🇸 Vinted ES"
    return (f"🐴 <b>{e((it.get('titulo') or '')[:90])}</b>\n"
            f"{e(str(an.get('peca') or ''))} · {e(str(an.get('cor') or ''))} · {e(str(it.get('tamanho') or ''))} · "
            f"€{an.get('preco_eur') or 0:.2f} · nota {an.get('score')}\n"
            f"Faltam: {e(faltam)}\n"
            + (f"⚠️ Defeitos: {e(', '.join(an['defeitos']))}\n" if an.get("defeitos") else "")
            + f"{pais} · vendedor {e((it.get('vendedor') or {}).get('username') or '?')}\n\n"
            f"Mensagem ({lingua}), toque para copiar:\n<code>{e(texto)}</code>\n\n"
            f"Quando o vendedor mandar as fotos, <b>responda a este cartão</b> com elas.")


def candidatos(acervo: dict, estado: dict) -> list[dict]:
    limite = (_agora() - timedelta(hours=RALPH_PEDIDO_MAX_HORAS)).isoformat()
    cs = [x for x in acervo.values()
          if x.get("status") == "pedir_fotos" and not x.get("pedido_fotos")
          and (x.get("primeiro_visto") or "") >= limite
          and ((x.get("analise") or {}).get("score") or 0) >= RALPH_PEDIDO_SCORE_MIN
          and link_chat(x)]
    return sorted(cs, key=lambda x: (-(x["analise"].get("score") or 0), -int(x["id"])))


def enviar_cartoes(acervo: dict, estado: dict, seco: bool) -> int:
    hoje = datetime.now(MADRI).date().isoformat()
    vagas = min(RALPH_PEDIDOS_POR_RODADA, RALPH_PEDIDOS_DIA - estado["por_dia"].get(hoje, 0))
    enviados = 0
    for it in candidatos(acervo, estado)[:max(vagas, 0)]:
        lingua = idioma(it)
        texto = texto_pedido(it, it["analise"].get("fotos_faltando") or [], lingua)
        cap = legenda(it, texto, lingua)
        if seco:
            print(f"--- {it['id']} ({lingua}) {link_chat(it)}\n{texto}")
            enviados += 1
            continue
        msg, erro = None, None
        # 1º com foto; se o Telegram recusar a foto (URL) ou o botão de copiar, tenta sem eles.
        for metodo, copiar in (("sendPhoto", True), ("sendPhoto", False), ("sendMessage", False)):
            kw = ({"photo": it["fotos"][0], "caption": cap} if metodo == "sendPhoto"
                  else {"text": cap, "link_preview_options": {"is_disabled": True}})
            try:
                msg = tg.chamar(metodo, chat_id=tg.chat_ralph(), parse_mode="HTML",
                                reply_markup=_teclado(it, texto, copiar=copiar), **kw)
                break
            except tg.TelegramErro as e:
                erro = e
        if not msg:
            print(f"  cartão {it['id']} falhou: {erro}")
            break
        it["_copiar"] = copiar
        estado["cartoes"][str(msg["message_id"])] = it["id"]
        it["pedido_fotos"] = {"cartao_em": _agora().isoformat(), "message_id": msg["message_id"],
                              "idioma": lingua, "texto": texto, "fotos_vendedor": [],
                              "copiar": it.pop("_copiar", True)}
        estado["por_dia"][hoje] = estado["por_dia"].get(hoje, 0) + 1
        enviados += 1
        print(f"  cartão {it['id']} enviado ({lingua})")
    return enviados


# ---------- respostas do operador ----------

def _marcar(it: dict, rotulo: str) -> None:
    p = it["pedido_fotos"]
    try:
        tg.chamar("editMessageReplyMarkup", chat_id=tg.chat_ralph(), message_id=p["message_id"],
                  reply_markup=_teclado(it, p.get("texto") or "", rotulo, copiar=p.get("copiar", True)))
    except tg.TelegramErro:
        pass


def _responder(it: dict, texto: str) -> None:
    try:
        tg.chamar("sendMessage", chat_id=tg.chat_ralph(), text=texto, parse_mode="HTML",
                  reply_parameters={"message_id": it["pedido_fotos"]["message_id"], "allow_sending_without_reply": True})
    except tg.TelegramErro as e:
        print(f"  resposta {it['id']} falhou: {e}")


def _file_id_imagem(msg: dict) -> str | None:
    if msg.get("photo"):
        return msg["photo"][-1]["file_id"]          # a maior resolução
    doc = msg.get("document") or {}
    if (doc.get("mime_type") or "").startswith("image/"):
        return doc["file_id"]
    return None


def processar_updates(acervo: dict, estado: dict) -> None:
    chat = str(tg.chat_ralph())
    ups = tg.chamar("getUpdates", offset=estado["offset"], timeout=0,
                    allowed_updates=["message", "callback_query"])
    recebidas: dict[str, int] = {}
    for up in ups:
        estado["offset"] = up["update_id"] + 1
        cq = up.get("callback_query")
        if cq:
            if str(((cq.get("message") or {}).get("chat") or {}).get("id")) != chat:
                continue
            acao, _, iid = (cq.get("data") or "").partition(":")
            it = acervo.get(iid)
            quem = (cq.get("from") or {}).get("first_name") or "?"
            if it and it.get("pedido_fotos") and acao in ("pedi", "pular"):
                p = it["pedido_fotos"]
                if acao == "pedi":
                    p["pedido_em"], p["pedido_por"] = _agora().isoformat(), quem
                    _marcar(it, f"✅ Pedido enviado por {quem}")
                else:
                    p["pulado_em"], p["pulado_por"] = _agora().isoformat(), quem
                    it["status"] = "pulado"
                    _marcar(it, f"⏭ Pulado por {quem}")
            try:
                tg.chamar("answerCallbackQuery", callback_query_id=cq["id"], text="Anotado")
            except tg.TelegramErro:
                pass
            continue
        msg = up.get("message") or {}
        if str((msg.get("chat") or {}).get("id")) != chat:
            continue
        fid = _file_id_imagem(msg)
        if not fid:
            continue
        resp = str(((msg.get("reply_to_message") or {}).get("message_id")) or "")
        grupo = msg.get("media_group_id")
        iid = estado["cartoes"].get(resp) or (estado["grupos"].get(grupo) if grupo else None)
        if not iid or iid not in acervo:
            continue
        if grupo:
            estado["grupos"][grupo] = iid
        it = acervo[iid]
        p = it.setdefault("pedido_fotos", {})
        fv = p.setdefault("fotos_vendedor", [])
        if fid not in fv and len(fv) < MAX_FOTOS_VENDEDOR:
            fv.append(fid)
            recebidas[iid] = recebidas.get(iid, 0) + 1
    for iid, n in recebidas.items():
        it = acervo[iid]
        p = it["pedido_fotos"]
        p["fotos_recebidas_em"] = _agora().isoformat()
        p.pop("resultado_avisado_em", None)
        it["status"] = "aguardando_analise"       # ralph_run reanalisa com as fotos do vendedor
        _responder(it, f"📥 {n} foto(s) recebida(s). A IA reanalisa na próxima rodada (~2 min).")
    estado["grupos"] = dict(list(estado["grupos"].items())[-200:])


def prazos(acervo: dict) -> None:
    agora = _agora()
    for it in acervo.values():
        p = it.get("pedido_fotos")
        if not p or it.get("status") != "pedir_fotos" or p.get("fotos_recebidas_em"):
            continue
        base = p.get("pedido_em") or p.get("cartao_em")
        horas = RALPH_PEDIDO_PRAZO_H if p.get("pedido_em") else RALPH_PEDIDO_MAX_HORAS
        if base and datetime.fromisoformat(base) < agora - timedelta(hours=horas):
            it["status"] = "sem_resposta" if p.get("pedido_em") else "expirado"
            _marcar(it, "⌛ Sem resposta no prazo" if p.get("pedido_em") else "⌛ Expirou sem pedido")


STATUS_PT = {"aprovado": "✅ APROVADO (original, confiança alta)",
             "autenticador": "🟡 vai para o autenticador (confiança média)",
             "descartado": "❌ descartado", "pedir_fotos": "📷 ainda faltam fotos"}


def avisar_resultados(acervo: dict) -> None:
    for it in acervo.values():
        p = it.get("pedido_fotos") or {}
        an = it.get("analise") or {}
        if (not p.get("fotos_recebidas_em") or p.get("resultado_avisado_em")
                or (an.get("analisado_em") or "") < p["fotos_recebidas_em"] or it.get("status") == "aguardando_analise"):
            continue
        linhas = [f"Resultado com as fotos do vendedor: <b>{STATUS_PT.get(it['status'], it['status'])}</b>"]
        if it["status"] == "pedir_fotos":
            linhas.append("Faltam: " + ", ".join(FOTOS_PT.get(f, f) for f in an.get("fotos_faltando") or []))
        elif an.get("motivo"):
            linhas.append(html.escape(an["motivo"][:200]))
        ev = (an.get("autenticidade") or {}).get("evidencia")
        if ev:
            linhas.append("<i>" + html.escape(ev[:400]) + "</i>")
        _responder(it, "\n".join(linhas))
        p["resultado_avisado_em"] = _agora().isoformat()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seco", action="store_true")
    a = ap.parse_args()
    if not RALPH_PEDIDOS_TELEGRAM:
        print("[pedidos] desligado (RALPH_PEDIDOS_TELEGRAM)")
        return
    acervo = carregar()
    estado = carregar_estado()
    if a.seco:
        n = enviar_cartoes(acervo, estado, seco=True)
        print(f"[pedidos] {n} cartões (seco)")
        return
    if not tg.configurado():
        print("[pedidos] sem TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_RALPH — não roda")
        return
    try:
        processar_updates(acervo, estado)
    except tg.TelegramErro as e:
        print(f"[pedidos] getUpdates falhou: {e}")
    prazos(acervo)
    avisar_resultados(acervo)
    n = enviar_cartoes(acervo, estado, seco=False)
    salvar(acervo)
    salvar_estado(estado)
    print(f"[pedidos] {n} cartões novos")


if __name__ == "__main__":
    main()
