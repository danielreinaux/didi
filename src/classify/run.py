"""Lê data/coleta.json, classifica cada item via OpenAI Vision, salva em
data/coleta-classificada.json. Não re-scrapeia.

Pipeline por item:
  1. Prefilter de título (regex, sem IA)
  2. Verifica marca Sundek + formato (vision)
  2b. Põe em pé as fotos giradas e puxa a foto das costas para a 6ª (classify/orientacao.py)
  3. Liso/estampado/logo_grande (vision)
  4. Cor tier (vision, só nos lisos aprovados)
  5. Elástico + Etiqueta (vision, só nos lisos aprovados)

Uso: python -m src.classify_run [--workers N]   (padrão: 8)
"""
import json
import os
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from .tipo import classificar_item
from .desbotado import aplicar as aplicar_desbotado, checar_aprovado, precisa_checar_aprovado
from .bolso import verificar_bolso
from .brand import verificar_sundek, motivo_recheck, aceita_recheck
from .cor import classificar_cor
from .elastico import verificar_elastico
from .botao_fly import verificar_botao, verificar_velcro
from .etiqueta import verificar_etiqueta
from .listra import verificar_listra, precisa_confirmar, confirmar_faixa_unica
from . import orientacao
from . import reanalise
from .premiado import checar as checar_premiado, precisa_checar as precisa_checar_premiado
from .elastico_confere import conferir as conferir_elastico, precisa_conferir as precisa_conferir_elastico
from . import lote as lote_ag
from ..utils.cost_tracker import track as _track, relatorio as _relatorio, dump_json as _dump_cost
from ..utils.listra_tier import avaliar_combo, limao_salvavel
from .prefilter import parece_short
from .score import descarte_garantido, peca_faz_sentido
from ..utils.acervo_io import salvar_lista

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "data"

_print_lock = threading.Lock()
_counters_lock = threading.Lock()


def _salvar(resultados: list, itens_orig: list, acervo_previo: dict, path: Path) -> None:
    """Acumula por id: acervo prévio + resultados desta rodada (que sobrescrevem).
    Itens já vistos e AUSENTES do scrape atual são PRESERVADOS — nada se perde.
    Marca status/timestamps; reaparecer no scrape reativa (status='ativo')."""
    por_idx = {i: r for i, r in resultados}
    agora = datetime.now(timezone.utc).isoformat()
    acervo = dict(acervo_previo)  # id -> item (cópia)
    for i, item in enumerate(itens_orig):
        rid = item.get("id")
        if not rid:
            continue  # stub de scrape sem id — não acumula
        if i in por_idx:
            novo = por_idx[i]
        elif rid in acervo:
            novo = acervo[rid]  # cacheado (fotos iguais) — mantém classificação
        else:
            novo = item
        prev = acervo.get(rid, {})
        novo["primeiro_visto"] = prev.get("primeiro_visto") or prev.get("coletado_em") or agora
        novo["ultimo_visto"] = agora
        novo["status"] = "ativo"  # reapareceu no scrape → ativo
        acervo[rid] = novo
    with _print_lock:
        salvar_lista(path, list(acervo.values()), enxuga=True)


def _log(msg: str) -> None:
    with _print_lock:
        print(msg, flush=True)


def _pular_resto(c: dict, parcial: dict, etapa: str) -> str | None:
    """Early-exit "descarte garantido": se, com o que já se sabe depois de `etapa`, o score
    DESCARTA o item qualquer que seja a resposta das etapas seguintes, marca o motivo em
    `c` e devolve-o (o caller retorna sem chamar as etapas restantes). Decisão idêntica;
    só deixa de gastar IA. Ver score.descarte_garantido."""
    m = descarte_garantido(parcial, etapa)
    if m:
        c["descarte_garantido"] = {"etapa": etapa, "motivo": m}
    return m


def _falha(item: dict, marca: dict, etapa: str, e: Exception, onde: str,
           in_tok: int, out_tok: int) -> tuple[dict, int, int]:
    """A chamada de IA da `etapa` falhou (sem crédito, 429, timeout): o anúncio fica "erro" e
    volta para a análise, em vez de ser aprovado ou descartado sem a resposta dessa etapa.
    18/11/2026: o código seguia em frente — sem o elástico o score lia "sem elástico" (6 shorts
    em novembro, 5 deles no fim do saldo de 15/11) e sem o botão/bolso o short podia passar sem
    conferência. As voltas são dosadas em classify/reanalise.py. Só falha de chamada chega
    aqui: os agentes já tratam JSON inválido e recorte que não deu certo."""
    _log(f"{onde} | ERRO {etapa}: {str(e)[:80]}")
    return {**item, "marca_check": marca, "classificacao": reanalise.erro(etapa, e)}, in_tok, out_tok


def _inteiro(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _processar_lote(item: dict, marca: dict, prefix: str, in_tok: int, out_tok: int) -> tuple[dict, int, int]:
    """3'. Lote: a ficha de cada short (classify/lote.py); a decisão sai do score (_score_lote)."""
    try:
        av = lote_ag.avaliar_lote(item)
    except Exception as e:
        return _falha(item, marca, "lote", e, f"{prefix} → LOTE", in_tok, out_tok)
    u = av.pop("_usage", {})
    in_tok += u.get("prompt_tokens", 0)
    out_tok += u.get("completion_tokens", 0)
    _track("lote", u.get("model") or "", u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
    pecas = av.get("pecas") or []
    boas = sum(1 for p in pecas if peca_faz_sentido(p)[0])
    _log(f"{prefix} → LOTE {len(pecas)} peça(s) vista(s), {boas} fazem sentido "
         f"(total {av.get('qtd_pecas_total')})")
    c = {"tipo": "lote", "qtd_pecas": len(pecas), "lote_evidencia": av.get("evidencia")}
    return {**item, "marca_check": marca, "classificacao": c, "lote": av,
            "cor": None, "elastico": None, "etiqueta": None}, in_tok, out_tok


def _processar(item: dict, idx: str, total: int) -> tuple[dict, int, int]:
    """Processa um item completo. Retorna (resultado, input_tokens, output_tokens).
    O resultado sai com as URLs ORIGINAIS das fotos: os agentes podem ter visto versões
    postas em pé (classify/orientacao.py), que não vão para o acervo."""
    resultado, in_tok, out_tok = _processar_etapas(item, idx, total)
    return orientacao.restaurar(resultado), in_tok, out_tok


def _processar_etapas(item: dict, idx: str, total: int) -> tuple[dict, int, int]:
    """As etapas do pipeline. A partir da 2b, `item` pode ser a cópia com fotos giradas."""
    titulo = (item.get("titulo") or "")[:50]
    prefix = f"  [{idx}/{total}] {titulo}"
    in_tok = out_tok = 0

    if item.get("erro"):
        _log(f"{prefix} → SKIP (item com erro)")
        return item, 0, 0

    # 1. Prefilter
    pre = parece_short(item)
    if not pre.ok:
        tipo_pre = pre.categoria or "nao_short"
        tag = "TAMANHO" if tipo_pre == "tamanho_invalido" else "NAO-SHORT"
        _log(f"{prefix} → × {tag} [{pre.motivo}]")
        return {**item, "classificacao": {"tipo": tipo_pre, "motivo": pre.motivo, "confianca": 1}}, 0, 0

    # 2. Marca + formato
    try:
        from ..config import IA as _IA
        marca = verificar_sundek(item)
        u = marca.pop("_usage", {})
        in_tok += u.get("prompt_tokens", 0)
        out_tok += u.get("completion_tokens", 0)
        _track("brand", u.get("model") or _IA["model"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))

        # Double-check: mini tem falsos negativos de marca (em detail=low não reconhece
        # o logo do sol sem texto). Re-verifica com gpt-4o (detail=high) quando o mini
        # disse "não-Sundek" e o título tem "sundek" OU ele não identificou outra marca.
        motivo_rc = motivo_recheck(item, marca)
        if motivo_rc:
            marca_4o = verificar_sundek(item, model=_IA["model_detalhes"])
            u = marca_4o.pop("_usage", {})
            in_tok += u.get("prompt_tokens", 0)
            out_tok += u.get("completion_tokens", 0)
            _track("brand_4o_recheck", u.get("model") or _IA["model_detalhes"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
            if aceita_recheck(motivo_rc, marca_4o):
                marca_4o["evidencia"] = "[double-check gpt-4o] " + (marca_4o.get("evidencia") or "")
                marca = marca_4o
    except Exception as e:
        # Falha na checagem de marca (ex: 429) → marca o item como erro para
        # ser reprocessado. NÃO segue em frente — sem saber se é short/Sundek,
        # o resto do pipeline não faz sentido.
        _log(f"{prefix} → ERRO marca: {str(e)[:80]}")
        return {**item, "classificacao": reanalise.erro(reanalise.ETAPA_MARCA, e)}, in_tok, out_tok

    # Checa formato ANTES da marca: o modelo confunde "não é short" com "não é Sundek".
    # Uma camiseta/regata Sundek deve cair em nao_short, não em nao_sundek.
    if marca.get("e_short") == "nao":
        f = marca.get("formato_identificado") or "outro"
        _log(f"{prefix} → × NAO-SHORT-VISUAL [{f}]")
        return {**item, "marca_check": marca, "classificacao": {"tipo": "nao_short", "motivo": f"vision: {f}"}}, in_tok, out_tok

    if marca.get("e_sundek") == "nao":
        m = marca.get("marca_identificada") or "outra marca"
        _log(f"{prefix} → × NAO-SUNDEK [{m}]")
        return {**item, "marca_check": marca, "classificacao": {"tipo": "nao_sundek", "motivo": m}}, in_tok, out_tok

    # Lote (2+ peças, pelo agente de marca): ficha de cada short no agente de lote, no lugar das
    # etapas do short único (09/12/2026, ver classify/lote.py). Só o título dizendo "lote" sem o
    # agente concordar segue o caminho normal.
    eh_lote = marca.get("lote") is True and _inteiro(marca.get("qtd_pecas")) >= 2

    # 2b. Fotos para os agentes daqui em diante (classify/orientacao.py): as de cabeça para
    #     baixo ou deitadas ficam em pé (13/11/2026: listra nas costas saía como "listra na
    #     frente") e, se as costas só aparecem depois da 5ª foto, essa foto entra como 6ª
    #     (14/11/2026). Só roda em quem já passou por short + Sundek.
    # os agentes do Sundek olham até 6 fotos; o de lote, até 8
    item, u = orientacao.para_agentes(item, max_fotos=lote_ag.MAX_FOTOS if eh_lote else 6)
    if u:
        in_tok += u.get("prompt_tokens", 0)
        out_tok += u.get("completion_tokens", 0)
        _track("orientacao", u.get("model") or "", u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
        if orientacao.girou(item):
            prefix += f" [{orientacao.resumo(item)}]"

    if eh_lote:
        return _processar_lote(item, marca, prefix, in_tok, out_tok)

    # 3. Liso/estampado
    try:
        c = classificar_item(item)
        u = c.pop("_usage", {})
        in_tok += u.get("prompt_tokens", 0)
        out_tok += u.get("completion_tokens", 0)
        _track("classify_tipo", u.get("model") or _IA["model"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))

        tipo_original = c.get("tipo")
        # 2º olhar do desbotado (Haiku, 3 votos) — só quando o tipo marcou um LISO como
        # desbotado; se não confirmar, aparencia volta a "ok" (classify/desbotado.py).
        chk = aplicar_desbotado(c, item)
        if chk is not None:
            u = chk.get("_usage", {})
            _track("desbotado_check", u.get("model") or _IA["model_desbotado"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
        # Desbotado rebaixa só o LISO (e o indefinido). Estampado/logo_grande desbotado
        # continua com o tipo real (já é excluído pelo tipo; a aparência fica registrada
        # e o score exclui por "desbotado" de qualquer jeito) — mesma convenção do gabarito.
        if c.get("aparencia") == "desbotado" and tipo_original in ("liso", "indefinido", None):
            c["tipo_original"] = tipo_original
            c["tipo"] = "desbotado"

        tipo = c.get("tipo")
        tag = (
            "✓ LISO" if tipo == "liso"
            else "✗ EST" if tipo == "estampado"
            else "✗ LOGO" if tipo == "logo_grande"
            else "✗ DESB" if tipo == "desbotado"
            else "? IND"
        )
        linha = f"{prefix} → {tag}"

        cor = elastico = etiqueta = None

        if tipo == "liso":
            # 3b. Descarte garantido já pelo tipo/marca (tecido brilhoso, listra na frente,
            #     lote): cor/listra/elástico/bolso não mudariam a decisão.
            m = _pular_resto(c, {**item, "marca_check": marca, "classificacao": c}, "tipo")
            if m:
                _log(f"{linha} | ✗ descarte garantido [{m}] → skip resto")
                return {**item, "marca_check": marca, "classificacao": c, "cor": None, "elastico": None, "etiqueta": None}, in_tok, out_tok

            # 4. Cor PRIMEIRO — se ruim, corta antes de gastar listra/bolso/elástico
            try:
                cor = classificar_cor(item)
                u = cor.pop("_usage", {})
                in_tok += u.get("prompt_tokens", 0)
                out_tok += u.get("completion_tokens", 0)
                _track("color", u.get("model") or _IA["model"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
            except Exception as e:
                return _falha(item, marca, "cor", e, linha, in_tok, out_tok)

            # Short-circuit: cor ruim → pula listra, bolso, elástico, etiqueta
            # (cores ruins são neon/fluo — listras neutras não salvam, ver listra_tier)
            # Exceção: verde-limão ainda pode ser salvo pela listra azul/branca → roda a listra.
            if cor and cor.get("tier") == "ruim" and not limao_salvavel(cor.get("cor_principal", "")):
                combo = avaliar_combo(cor.get("cor_principal", ""), [], cor.get("tier", ""))
                cor["cores_listras"] = []
                cor["listra_tier"] = combo["listra_tier"]
                cor["tier_final"] = combo["tier_final"]
                cor["combo_motivo"] = combo["motivo"]
                linha += f" | cor={cor.get('cor_principal')} [ruim] ✗ skip listra/bolso/elas/etiq"
                _log(linha)
                return {**item, "marca_check": marca, "classificacao": c, "cor": cor, "elastico": None, "etiqueta": None}, in_tok, out_tok

            # 4a-bis. Descarte garantido pela cor (ex.: preço acima do teto até no melhor caso).
            m = _pular_resto(c, {**item, "marca_check": marca, "classificacao": c, "cor": cor}, "cor")
            if m:
                combo = avaliar_combo(cor.get("cor_principal", ""), [], cor.get("tier", ""))
                cor.update(cores_listras=[], listra_tier=combo["listra_tier"],
                           tier_final=combo["tier_final"], combo_motivo=combo["motivo"])
                linha += f" | cor={cor.get('cor_principal')} [{cor.get('tier')}] ✗ descarte garantido [{m}] → skip resto"
                _log(linha)
                return {**item, "marca_check": marca, "classificacao": c, "cor": cor, "elastico": None, "etiqueta": None}, in_tok, out_tok

            # 4b. Listra Sundek (prompt dedicado — distingue listra real de piping)
            try:
                listra = verificar_listra(item)
                u = listra.pop("_usage", {})
                in_tok += u.get("prompt_tokens", 0)
                out_tok += u.get("completion_tokens", 0)
                _track("listra", u.get("model") or _IA["model"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                c["cores_listras"] = listra.get("cores") or []
                c["e_piping"] = listra.get("e_piping", False)
                c["tem_listra_lateral_sundek"] = listra.get("e_listra_sundek", False)
                c["bicolor"] = listra.get("bicolor", False)
                c["listra_evidencia"] = listra.get("evidencia")
                tag_listra = (
                    "listra✓" if listra.get("e_listra_sundek")
                    else "piping" if listra.get("e_piping")
                    else "s/listra"
                )
                linha += f" | {tag_listra}"
            except Exception as e:
                return _falha(item, marca, "listra", e, linha, in_tok, out_tok)

            # Ajusta tier com base na combinação cor+listras
            cores_listras = c.get("cores_listras") or []
            combo = avaliar_combo(cor.get("cor_principal", ""), cores_listras, cor.get("tier", ""))
            cor["cores_listras"] = cores_listras
            cor["listra_tier"] = combo["listra_tier"]
            cor["tier_final"] = combo["tier_final"]
            cor["combo_motivo"] = combo["motivo"]
            linha += f" | cor={cor.get('cor_principal')} [{cor.get('tier')}→{combo['tier_final']}]"

            # Verde-limão que a listra NÃO salvou → continua ruim → mesmo skip do cor ruim.
            if combo["tier_final"] == "ruim" and cor.get("tier") == "ruim":
                linha += " | ✗ cor ruim (listra não salvou) → skip elas/bolso/etiq"
                _log(linha)
                return {**item, "marca_check": marca, "classificacao": c, "cor": cor, "elastico": None, "etiqueta": None}, in_tok, out_tok

            # Short-circuit: sem listra Sundek real (ou piping) → será descartado.
            # Pula elástico, bolso e etiqueta (economiza ~$0.08/item). EXCEÇÃO: anúncio até
            # €10 segue, porque com elástico o preço perdoa a falta de listra (score.py).
            from .score import PRECO_BARATO_ELASTICO, _parse_preco
            _preco_anuncio = _parse_preco(item.get("preco"))
            _barato = bool(_preco_anuncio and _preco_anuncio <= PRECO_BARATO_ELASTICO)
            if (not c.get("tem_listra_lateral_sundek") or c.get("e_piping")) and not _barato:
                linha += " | ✗ sem listra → skip elas/bolso/etiq"
                _log(linha)
                return {**item, "marca_check": marca, "classificacao": c, "cor": cor, "elastico": None, "etiqueta": None}, in_tok, out_tok

            # 4b-bis. Descarte garantido com marca+tipo+cor+listra (bicolor, combinação ruim, preço…).
            m = _pular_resto(c, {**item, "marca_check": marca, "classificacao": c, "cor": cor}, "listra")
            if m:
                linha += f" | ✗ descarte garantido [{m}] → skip elas/bolso/etiq"
                _log(linha)
                return {**item, "marca_check": marca, "classificacao": c, "cor": cor, "elastico": None, "etiqueta": None}, in_tok, out_tok

            # 4c. Elástico (pode excluir por botão/velcro — roda antes do bolso, mais caro)
            try:
                elastico = verificar_elastico(item)
                u = elastico.pop("_usage", {})
                in_tok += u.get("prompt_tokens", 0)
                out_tok += u.get("completion_tokens", 0)
                _track("elastico", u.get("model") or _IA["model_detalhes"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                linha += f" | {'elás✓' if elastico.get('tem_elastico') else '!SEM-ELÁS'}"
            except Exception as e:
                return _falha(item, marca, "elastico", e, linha, in_tok, out_tok)

            # 4c'. Detector dedicado de botão/snap no fly (feedback do cliente: "muitos com
            # BOTÃO passando" — o snap do modelo elástico+snap é pequeno e some em detail=low).
            # Zoom da cintura frontal + foto de frente em high. Só roda se o elástico não
            # já excluiu E o cós tem elástico (os 21 casos "botão" do cliente são TODOS o
            # modelo elástico+snap; boardshort de cós fixo com botão o prompt de elástico já
            # pega) → ~metade do custo. tem_botao=None (sem foto de frente) NÃO exclui.
            if ((elastico or {}).get("tipo_fechamento") not in ("botao", "velcro")
                    and (elastico or {}).get("tem_elastico") is not False):
                try:
                    bt = verificar_botao(item)
                    u = bt.pop("_usage", {})
                    bt.pop("_crop", None)
                    in_tok += u.get("prompt_tokens", 0)
                    out_tok += u.get("completion_tokens", 0)
                    _track("botao_fly", u.get("model") or _IA["model_detalhes"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                    if elastico is not None:
                        elastico["botao_fly"] = {k: bt.get(k) for k in ("tem_botao", "tipo", "o_que_vi_no_centro", "evidencia", "_crop_modo")}
                        if bt.get("tem_botao") is True:
                            elastico["tipo_fechamento_original"] = elastico.get("tipo_fechamento")
                            elastico["tipo_fechamento"] = "velcro" if bt.get("tipo") == "velcro" else "botao"
                            elastico["evidencia"] = f"[botão no fly: {bt.get('evidencia')}] " + (elastico.get("evidencia") or "")
                except Exception as e_bt:
                    return _falha(item, marca, "botao", e_bt, linha, in_tok, out_tok)

            # 4c''. VELCRO nos shorts SEM elástico (boardshort de cós fixo), onde o botao_fly
            # não roda (o gate dele evita os ilhós de boardshort virarem "botão"). Velcro só
            # aparece com a braguilha ABERTA; prompt curto, fotos em low (~US$0,003/item).
            # Gabarito: 9290341091 (velcro → "cordao"). Só roda se a cor é PRETO/BRANCO:
            # sem elástico em outra cor já é excluído pelo score (sem_elastico_cor_fraca)
            # → ~70 itens/mês em vez de ~580.
            from .score import CORES_SEM_ELASTICO
            _cor_sem_el_ok = any(k in ((cor or {}).get("cor_principal") or "").lower() for k in CORES_SEM_ELASTICO)
            if (elastico is not None
                    and elastico.get("tipo_fechamento") not in ("botao", "velcro")
                    and elastico.get("tem_elastico") is False
                    and _cor_sem_el_ok):
                try:
                    vc = verificar_velcro(item)
                    u = vc.pop("_usage", {})
                    in_tok += u.get("prompt_tokens", 0)
                    out_tok += u.get("completion_tokens", 0)
                    _track("velcro_fly", u.get("model") or _IA["model_detalhes"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                    elastico["velcro_fly"] = {k: vc.get(k) for k in ("tem_velcro", "foto_braguilha_aberta", "o_que_vi", "evidencia")}
                    if vc.get("tem_velcro") is True:
                        elastico["tipo_fechamento_original"] = elastico.get("tipo_fechamento")
                        elastico["tipo_fechamento"] = "velcro"
                        elastico["evidencia"] = f"[velcro na braguilha: {vc.get('evidencia')}] " + (elastico.get("evidencia") or "")
                except Exception as e_vc:
                    return _falha(item, marca, "velcro", e_vc, linha, in_tok, out_tok)

            # Short-circuit: botão/velcro → descartado. Pula bolso e etiqueta.
            if (elastico or {}).get("tipo_fechamento") in ("botao", "velcro"):
                linha += f" | ✗ {elastico.get('tipo_fechamento')} → skip bolso/etiq"
                _log(linha)
                return {**item, "marca_check": marca, "classificacao": c, "cor": cor, "elastico": elastico, "etiqueta": None}, in_tok, out_tok

            # 4c-bis. Descarte garantido depois do elástico — o caso grande: SEM elástico em cor
            #         que não é preto/branco (exclusão sem_elastico_cor_fraca) ia pro bolso
            #         (gpt-4o, a etapa mais cara) e pra etiqueta à toa (~55% dos bolsos, out/2026).
            m = _pular_resto(c, {**item, "marca_check": marca, "classificacao": c, "cor": cor,
                                 "elastico": elastico}, "elastico")
            if m:
                linha += f" | ✗ descarte garantido [{m}] → skip bolso/etiq"
                _log(linha)
                return {**item, "marca_check": marca, "classificacao": c, "cor": cor, "elastico": elastico, "etiqueta": None}, in_tok, out_tok

            # 4d. Bolso traseiro (etapa MAIS CARA — só roda no que sobreviveu a tudo)
            try:
                bolso = verificar_bolso(item)
                u = bolso.pop("_usage", {})
                in_tok += u.get("prompt_tokens", 0)
                out_tok += u.get("completion_tokens", 0)
                _track("bolso", u.get("model") or _IA["model_detalhes"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                c["tem_bolso_traseiro"] = bolso.get("tem_bolso")
                c["bolso_traseiro_tem_nome"] = bolso.get("tem_nome")
                c["tem_bolso_frontal"] = bolso.get("bolso_frontal", False)
                c["bolso_evidencia"] = bolso.get("evidencia")
                if bolso.get("bolso_ziper") is True:
                    c["bolso_ziper"] = True  # coleção nova (classify/bolso.py)
                tag_bolso = (
                    "bolso_zíper" if bolso.get("bolso_ziper") is True
                    else "bolso+nome" if bolso.get("tem_nome") is True
                    else "bolso_só_logo" if bolso.get("tem_bolso") is True and bolso.get("tem_nome") is False
                    else "sem_bolso" if bolso.get("tem_bolso") is False
                    else "bolso?"
                )
                linha += f" | {tag_bolso}"
            except Exception as e:
                return _falha(item, marca, "bolso", e, linha, in_tok, out_tok)

            # 6. Etiqueta (barata, só dá bônus — por último). Não roda se o bolso já
            #    garantiu o descarte (sem bolso / bolso só com logo / bolso frontal).
            m = _pular_resto(c, {**item, "marca_check": marca, "classificacao": c, "cor": cor,
                                 "elastico": elastico}, "bolso")
            if m:
                linha += f" | ✗ descarte garantido [{m}] → skip etiq"
                _log(linha)
                return {**item, "marca_check": marca, "classificacao": c, "cor": cor, "elastico": elastico, "etiqueta": None}, in_tok, out_tok
            try:
                etiqueta = verificar_etiqueta(item)
                u = etiqueta.pop("_usage", {})
                in_tok += u.get("prompt_tokens", 0)
                out_tok += u.get("completion_tokens", 0)
                # etiqueta foi migrada pro mini (config conservadora)
                _track("etiqueta", u.get("model") or _IA["model"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                if etiqueta.get("tem_etiqueta") is True:
                    linha += " | etiq✓"
                elif etiqueta.get("tem_etiqueta") is False:
                    linha += " | sem-etiq"
            except Exception as e:
                etiqueta = {"tem_etiqueta": None, "erro": str(e)}

        _log(linha)
        return {**item, "marca_check": marca, "classificacao": c, "cor": cor, "elastico": elastico, "etiqueta": etiqueta}, in_tok, out_tok

    except Exception as e:
        _log(f"{prefix} → ERRO: {str(e)[:80]}")
        return {**item, "marca_check": marca, "classificacao": reanalise.erro("pipeline", e)}, in_tok, out_tok


def _pulo_vencido(it: dict) -> bool:
    """True se o item pulou etapas por "descarte garantido" e, pela regra ATUAL do score,
    o descarte já não é garantido (regra mudou) → precisa reprocessar."""
    dg = (it.get("classificacao") or {}).get("descarte_garantido")
    if not isinstance(dg, dict) or not dg.get("etapa"):
        return False
    try:
        return descarte_garantido(it, dg["etapa"]) is None
    except Exception:
        return True


# Reanálise dos cortados pelo pré-filtro antigo (ver `rever_pf` no main): ativos vistos nos
# últimos N dias, até X por rodada (~US$ 0,02 cada; o Classify tem 15 min).
REVER_PREFILTRO_DIAS = 14
REVER_PREFILTRO_MAX = 10

# Teto de 2ªs olhadas da listra por rodada (gpt-4o high ≈ US$ 0,0095 cada).
LISTRA_CONFIRMA_MAX_POR_RODADA = 80


def _precisa_confirmar_listra(it: dict) -> bool:
    cl = it.get("classificacao") or {}
    return ((it.get("score") or {}).get("decisao") in ("compravel", "medio")
            and (it.get("status") or "ativo") == "ativo"  # vendido/removido: não gasta
            and precisa_confirmar(cl.get("tem_listra_lateral_sundek"), cl.get("cores_listras"),
                                  "listra_confirma" in cl))


# Teto de 2ºs olhares do desbotado em lisos APROVADOS por rodada (Haiku, 3 votos ≈ US$ 0,002).
DESBOTADO_CHECK_MAX_POR_RODADA = 60

# Teto de checagens de "short premiado" por rodada (gpt-6.1-sol ≈ US$ 0,012 cada; normal: 0–2).
PREMIADO_MAX_POR_RODADA = 20

# Teto da 2ª olhada do elástico por rodada (gemini + Haiku ≈ US$ 0,002 cada; normal: 0–2).
ELASTICO_CONFERE_MAX_POR_RODADA = 20


def _conferir_elastico(it: dict, calcular_score) -> None:
    """Aprovado com elástico: recorte ampliado do cós, julgado por outro modelo (classify/elastico_confere.py).
    Se ele não vê elástico, o score põe o aviso "conferir_elastico" (e pode rebaixar para barganha)."""
    chk = conferir_elastico(it)
    if chk is None:  # sem rota/falhou → tenta de novo na próxima rodada
        return
    for u in chk.pop("_usage", []):
        _track("elastico_confere", u.get("model") or "", u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
    it["elastico"] = {**(it.get("elastico") or {}), "confere": chk}
    it["score"] = calcular_score(it)
    if chk.get("tem_elastico") is False:
        _log(f"  elástico a conferir: {it.get('id')} {it.get('preco')} — {chk.get('o_que_vejo', '')[:90]}")


def _checar_premiado(it: dict) -> None:
    """Comprável com elástico e corpo escuro: é um dos 3 favoritos do cliente? (classify/premiado.py)"""
    chk = checar_premiado(orientacao.reaplicar(it))  # fotos em pé, como os outros agentes viram
    if chk is None:  # falhou → tenta de novo na próxima rodada
        return
    u = chk.pop("_usage")
    _track("premiado", u["model"], u["prompt_tokens"], u["completion_tokens"])
    it["premiado"] = chk
    if chk["modelo"]:
        _log(f"  ⭐ PREMIADO modelo {chk['modelo']}: {it.get('id')} {it.get('preco')} "
             f"{it.get('tamanho')} — {chk['motivo'][:80]}")


def _checar_aprovado(it: dict, calcular_score) -> None:
    """Liso que vai aparecer no app sem ter tido o 2º olhar do desbotado (classify/desbotado.py)."""
    # cópia rasa com as fotos em pé: checar_aprovado altera it["classificacao"], que é o mesmo dict
    chk = checar_aprovado(orientacao.reaplicar(it))
    if chk is None:  # sem rota/falhou → tenta de novo na próxima rodada
        return
    u = chk.get("_usage") or {}
    from ..config import IA as _IA
    _track("desbotado_aprovado", u.get("model") or _IA["model_desbotado"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
    if (it["classificacao"].get("tipo")) != "liso":
        it["score"] = calcular_score(it)


def _confirmar_listra(it: dict, calcular_score) -> None:
    """2ª olhada na listra de ≤1 cor; se for faixa de 1 cor na lateral → sem listra + rescore."""
    conf = confirmar_faixa_unica(orientacao.reaplicar(it))
    if conf is None:  # falhou → tenta de novo na próxima rodada
        return
    u = conf.pop("_usage")
    _track("listra_confirma", u["model"], u["prompt_tokens"], u["completion_tokens"])
    cl = it.get("classificacao") or {}
    cl["listra_confirma"] = conf
    if conf["rejeitada"]:
        cl["tem_listra_lateral_sundek"] = False
        cl["faixa_unica_rejeitada"] = True
        cl["listra_evidencia"] = (
            f"faixa de 1 cor só ({', '.join(map(str, conf.get('faixas') or []))}) na "
            f"{conf.get('forma')} — não conta (decisão do cliente). [v3: {cl.get('listra_evidencia')}]")
    it["classificacao"] = cl
    if conf["rejeitada"]:
        it["score"] = calcular_score(it)


def main() -> None:
    inp = DATA / "coleta.json"
    if not inp.exists():
        print("coleta.json não encontrado. Rode `python -m src.scrape` primeiro.")
        sys.exit(1)

    workers = 8
    for i, arg in enumerate(sys.argv[1:]):
        if arg == "--workers" and i + 1 < len(sys.argv[1:]):
            workers = int(sys.argv[i + 2])

    itens = json.loads(inp.read_text())
    total = len(itens)
    print(f"=== Classificação · {total} itens · {workers} workers ===\n")

    t0 = time.time()
    resultados: list[tuple[int, dict]] = []
    input_tokens = output_tokens = 0

    # carregar acervo acumulado (TODOS já vistos, por id) + subset classificado p/ skip
    checkpoint_path = DATA / "coleta-classificada.json"
    acervo_previo: dict[str, dict] = {}
    ja_processados: dict[str, dict] = {}
    if checkpoint_path.exists():
        try:
            for x in json.loads(checkpoint_path.read_text()):
                rid = x.get("id")
                if not rid:
                    continue
                acervo_previo[rid] = x
                if (x.get("classificacao") or {}).get("tipo") not in (None, "erro"):
                    ja_processados[rid] = x
        except Exception:
            pass
    if acervo_previo:
        print(f"  acervo acumulado: {len(acervo_previo)} itens já conhecidos.")

    # Item que deu ERRO na classificação só voltava se reaparecesse entre os 20 mais novos do
    # scrape — na prática, nunca (04/11/2026: chave da OpenAI inválida, ~50 itens do dia
    # perdidos). Os ativos das últimas 48 h entram de novo na rodada, até 60 por vez.
    no_scrape = {x.get("id") for x in itens}
    desde = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    com_erro = [x for rid, x in acervo_previo.items()
                if rid not in no_scrape and x.get("status") == "ativo"
                and (x.get("classificacao") or {}).get("tipo") == "erro"
                and (x.get("primeiro_visto") or "") >= desde
                and not reanalise.em_espera(x)][:60]
    if com_erro:
        print(f"  {len(com_erro)} itens com erro nas últimas 48 h — tentando de novo.")
        # sem o que a tentativa anterior gravou (marca, giro das fotos…): as saídas antecipadas
        # do _processar não regravam tudo, e a contagem de tentativas fica no acervo_previo
        itens = itens + [{k: v for k, v in x.items() if k not in reanalise.CAMPOS_DA_IA}
                         for x in com_erro]
        total = len(itens)

    # Ativos cortados no pré-filtro (sem IA) por uma regra que mudou e que o pré-filtro de
    # HOJE deixa passar: voltam para a IA, poucos por vez. 08/11/2026: número no título com
    # tamanho S–XL no anúncio, "Talla única" com o tamanho no título, "cintura elástica".
    desde_pf = (datetime.now(timezone.utc) - timedelta(days=REVER_PREFILTRO_DIAS)).isoformat()
    rever_pf = [x for rid, x in acervo_previo.items()
                if rid not in no_scrape and x.get("status") == "ativo"
                and (x.get("primeiro_visto") or "") >= desde_pf
                and not x.get("marca_check")
                and (x.get("classificacao") or {}).get("confianca") == 1
                and (x.get("classificacao") or {}).get("tipo") in ("nao_short", "tamanho_invalido", "infantil")
                and parece_short(x).ok][:REVER_PREFILTRO_MAX]
    if rever_pf:
        print(f"  {len(rever_pf)} cortados no pré-filtro por regra antiga — mandando para a IA.")
        for x in rever_pf:
            ja_processados.pop(x.get("id"), None)
        itens = itens + [{k: v for k, v in x.items() if k not in ("score", "classificacao")}
                         for x in rever_pf]
        total = len(itens)

    # Reanálise pedida à mão (data/reanalise_pedida.json): uma vez por anúncio e por carimbo.
    pedidos = reanalise.pendentes("sundek", acervo_previo)
    if pedidos:
        print(f"  {len(pedidos)} anúncio(s) com reanálise pedida — entrando na rodada.")
        for rid in pedidos:
            ja_processados.pop(rid, None)
        itens = reanalise.juntar(itens, pedidos)
        total = len(itens)

    # Pular só se ID já processado E fotos não mudaram (mesma URL list)
    def _mesmas_fotos(item_novo: dict, item_velho: dict) -> bool:
        f_novo = tuple((item_novo.get("fotos") or []))
        f_velho = tuple((item_velho.get("fotos") or []))
        if f_novo == f_velho and f_novo:
            return True
        # Até 14/11/2026 o scrape só guardava as 5 fotos da tela (scrape/fotos_pagina.py).
        # As mesmas 5 agora com mais fotos atrás NÃO são "fotos novas": sem isto, uns 40% da
        # vitrine seriam reanalisados de uma vez na 1ª rodada. Quem já foi coletado com a
        # lista completa ("fotos_fonte") segue a regra normal.
        return (not item_velho.get("fotos_fonte") and len(f_velho) == 5
                and len(f_novo) > 5 and f_novo[:5] == f_velho)

    pendentes = []
    reprocessados = 0
    em_espera = 0
    for i, item in enumerate(itens):
        # Falhou numa etapa do meio há pouco: espera a vez (cada volta paga as etapas de antes).
        if item.get("id") not in pedidos and reanalise.em_espera(acervo_previo.get(item.get("id"))):
            em_espera += 1
            continue
        cached = ja_processados.get(item.get("id"))
        if cached and _mesmas_fotos(item, cached) and not _pulo_vencido(
                {**cached, "preco": item.get("preco"), "preco_total": item.get("preco_total")}):
            continue  # mesmo item, mesmas fotos → skip
        if cached:
            reprocessados += 1  # fotos mudaram, reprocessar
        pendentes.append((i, item))

    pulados = total - len(pendentes) - em_espera
    if pulados:
        print(f"  {pulados} itens já classificados (fotos idênticas) — pulando.")
    if em_espera:
        print(f"  {em_espera} itens com falha de IA há pouco — aguardando a próxima tentativa.")
    if reprocessados:
        print(f"  {reprocessados} itens com fotos modificadas — reprocessando.")
    print(f"  {len(pendentes)} itens para processar.\n")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_processar, item, f"{orig_i+1:03d}", total): (orig_i, item)
            for orig_i, item in pendentes
        }
        concluidos = 0
        for fut in as_completed(futures):
            orig_i, item_orig = futures[fut]
            try:
                resultado, in_t, out_t = fut.result()
            except Exception as e:
                resultado = {**item_orig, "classificacao": {"tipo": "erro", "erro": str(e)}}
                in_t = out_t = 0
            resultado = reanalise.anotar_falha(resultado, acervo_previo.get(resultado.get("id")))
            resultados.append((orig_i, resultado))
            with _counters_lock:
                input_tokens += in_t
                output_tokens += out_t
                concluidos += 1
                # salvar checkpoint a cada 20 itens concluídos
                if concluidos % 20 == 0:
                    _salvar(resultados, itens, acervo_previo, checkpoint_path)

    _salvar(resultados, itens, acervo_previo, checkpoint_path)

    out = json.loads(checkpoint_path.read_text())
    cnt_tipo = lambda t: sum(1 for x in out if (x.get("classificacao") or {}).get("tipo") == t)
    cnt_cor = lambda t: sum(1 for x in out if isinstance(x.get("cor"), dict) and x["cor"].get("tier") == t)

    # Custo real usando o cost_tracker (separa mini vs gpt-4o)
    # ⚠️ não use input_tokens × $0.15 — gpt-4o custa 17x mais que mini
    from ..utils.cost_tracker import _dados as _ct
    from ..utils.cost_tracker import PRECOS  # inclui os modelos das rotas (config.IA_ROTAS)
    total_usd = 0.0
    for etapa_d in _ct.values():
        for modelo, d in etapa_d.items():
            p = PRECOS.get(modelo, {"in": 0, "out": 0})
            total_usd += (d["in"] / 1_000_000) * p["in"] + (d["out"] / 1_000_000) * p["out"]

    print("\n=== Resumo ===")
    print(f"  Não-shorts:      {cnt_tipo('nao_short')}")
    print(f"  Tamanho inválido:{cnt_tipo('tamanho_invalido')}")
    print(f"  Não-Sundek:      {cnt_tipo('nao_sundek')}")
    print(f"  Lisos:           {cnt_tipo('liso')}")
    print(f"    Maravilhoso:   {cnt_cor('maravilhoso')}")
    print(f"    Muito boa:     {cnt_cor('muito_boa')}")
    print(f"    Boa:           {cnt_cor('boa')}")
    print(f"    Ok:            {cnt_cor('ok')}")
    print(f"    Ruim:          {cnt_cor('ruim')}")
    print(f"  Desbotados:      {cnt_tipo('desbotado')}")
    print(f"  Logo grande:     {cnt_tipo('logo_grande')}")
    print(f"  Estampados:      {cnt_tipo('estampado')}")
    print(f"  Indefinidos:     {cnt_tipo('indefinido')}")
    print(f"  Erros:           {cnt_tipo('erro')}")
    print(f"  Tokens IN:       {input_tokens:,}")
    print(f"  Tokens OUT:      {output_tokens:,}")
    print(f"  Custo:           ${total_usd:.5f} (~R$ {total_usd * 5:.3f})")
    print(f"  Duração:         {time.time() - t0:.1f}s")
    print(f"\n  Salvo em data/coleta-classificada.json")

    # Relatório detalhado de custo por etapa
    print(_relatorio(total_itens=len(pendentes) or total))
    # Salva o dump em arquivo pra consulta posterior
    try:
        (DATA / "custo_por_etapa.json").write_text(json.dumps(_dump_cost(), indent=2))
    except Exception:
        pass

    # Recalcula combo (cor+listra) E score em TODOS os itens — inclusive os pulados
    # por checkpoint. Ambos são funções puras sobre o dado já salvo (sem API), então
    # mudanças em listra_tier.py / score.py propagam pros itens antigos a cada run.
    from .score import calcular_score
    from ..utils.listra_tier import avaliar_combo
    from .cor import _normalizar_tier
    final = json.loads(checkpoint_path.read_text())
    n_confirma = 0
    n_desb = 0
    n_prem = 0
    n_conf = 0
    from ..config import CORRECOES_MANUAIS
    for it in final:
        corr = CORRECOES_MANUAIS.get(str(it.get("id")))
        if corr and isinstance(it.get("classificacao"), dict):
            it["classificacao"].update(corr)
        cor = it.get("cor")
        if isinstance(cor, dict) and cor.get("tier"):
            _normalizar_tier(cor)  # regras de cor por nome valem também pros itens antigos
            combo = avaliar_combo(cor.get("cor_principal", "") or "", cor.get("cores_listras") or [], cor.get("tier"))
            cor["listra_tier"] = combo["listra_tier"]
            cor["tier_final"] = combo["tier_final"]
            cor["combo_motivo"] = combo["motivo"]
        if isinstance(it.get("lote"), dict):
            lote_ag.recalcular_pecas(it["lote"])  # tier das peças com as regras de cor de hoje
        if not it.get("manual_exclusao"):
            it["score"] = calcular_score(it)
            # Item que PULOU etapas por "descarte garantido" e que, com a regra de HOJE, não
            # seria mais descartado (o score mudou desde então): não pode passar sem as etapas
            # que faltaram → fica "não classificado" até ser reprocessado (_pulo_vencido).
            if (it["score"].get("decisao") in ("compravel", "medio")
                    and _pulo_vencido(it)):
                it["score"] = {"score": 0, "teto": 0, "decisao": "nao_classificado",
                               "motivo": "pulou etapas por descarte garantido e a regra mudou — reprocessar",
                               "breakdown": {}}
            # Faixa de UMA cor só na lateral não conta (cliente, out/2026; só com
            # LISTRA_FAIXA_UNICA="nao_conta"). A 2ª olhada (gpt-4o) roda SÓ em quem iria
            # PASSAR com listra de ≤1 cor — o resto já é descartado por outro motivo e a
            # resposta não mudaria a decisão. Na 1ª rodada cobre os ativos (backfill).
            if n_confirma < LISTRA_CONFIRMA_MAX_POR_RODADA and _precisa_confirmar_listra(it):
                n_confirma += 1
                _confirmar_listra(it, calcular_score)
            # Liso que vai aparecer no app: Haiku confere desbotado/moletom (uma vez por item).
            if n_desb < DESBOTADO_CHECK_MAX_POR_RODADA and precisa_checar_aprovado(it):
                n_desb += 1
                _checar_aprovado(it, calcular_score)
            # Aprovado com elástico: 2ª olhada no cós ampliado (aviso, nunca descarte).
            if n_conf < ELASTICO_CONFERE_MAX_POR_RODADA and precisa_conferir_elastico(it):
                n_conf += 1
                _conferir_elastico(it, calcular_score)
            # Depois de todas as conferências (o item pode ter deixado de ser comprável).
            if n_prem < PREMIADO_MAX_POR_RODADA and precisa_checar_premiado(it):
                n_prem += 1
                _checar_premiado(it)
    if n_prem:
        print(f"  short premiado: {n_prem} comprável(is) comparado(s) com os 3 modelos do cliente")
    if n_conf:
        print(f"  elástico 2ª olhada: {n_conf} aprovado(s) com o cós conferido de perto")
    if n_confirma:
        print(f"  listra 2ª olhada (faixa de 1 cor): {n_confirma} item(ns) conferidos com gpt-4o")
    if n_desb:
        print(f"  desbotado/moletom 2º olhar em lisos aprovados: {n_desb} item(ns) conferidos")
    salvar_lista(checkpoint_path, final, enxuga=True)

    # Auto-double-check com gpt-4o (reclassify_ambiguos) DESLIGADO (out/2026):
    #  - o prompt de tipo não devolve mais bicolor/cores_listras/tem_bolso_frontal, e o
    #    double-check sobrescrevia esses campos com False/[] (4.947 itens no acervo:
    #    bicolor apagado — ex. 9282863282 "misto, não é somente azul" passou —, cores
    #    das listras apagadas → listra_tier errado);
    #  - gpt-4o marca tecido_brilhoso=true em 15/43 compráveis do gabarito (humano: não)
    #    → 113 lisos com listra descartados SÓ por "brilhoso" depois do double-check.
    # Para reativar, só com a versão corrigida do script e medição no gabarito.
    if os.environ.get("SUNDEK_DOUBLE_CHECK") == "1":
        print("\n=== Double-check automático com gpt-4o ===")
        from .reclassify_ambiguos import main as reclassify_main
        import sys as _sys
        _argv = _sys.argv
        _sys.argv = ["reclassify_ambiguos"]
        try:
            reclassify_main()
        finally:
            _sys.argv = _argv

    # Re-dump do custo por etapa: agora inclui o double-check gpt-4o (o dump acima
    # roda antes da reclassificação, então não capturava esse gasto).
    try:
        (DATA / "custo_por_etapa.json").write_text(json.dumps(_dump_cost(), indent=2))
    except Exception:
        pass


if __name__ == "__main__":
    main()
