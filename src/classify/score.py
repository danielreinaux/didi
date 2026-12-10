"""Score 0-100 por item. Combina qualidade dos atributos + eficiência de preço.

Score = atributos (0~70) + eficiência de preço (0~30)
Resultado:
  >= 70 → comprável
  45~69 → médio (tenta barganha)
  < 45  → descartado
"""
import math
import re

# Tetos base por tier_final (€)
TETO_BASE = {
    "maravilhoso": 40,
    "muito_boa":   32,
    "boa":         25,
    "ok":          18,
    "ruim":         0,
}

# Modificadores de teto (€)
MOD_TAMANHO = {"M": +5, "L": 0, "XL": -3, "S": -5}
MOD_ELASTICO = {True: 0, False: -8}
MOD_ETIQUETA = {True: +4, False: 0}

# Pontos de atributo (máx 100)
PTS_TIER = {
    "maravilhoso": 30,
    "muito_boa":   22,
    "boa":         15,
    "ok":           8,
    "ruim":         0,
}
PTS_TAMANHO = {"M": 20, "L": 16, "XL": 8, "S": 4}
PTS_ELASTICO = 30    # com elástico — atributo forte (doc 1.2: padrão preferido)
PTS_SEM_ELASTICO = -15  # sem elástico — perde muita pontuação (doc 1.2)
PTS_ETIQUETA = 10    # hang-tag de papel visível na foto
PTS_LISTRA_SALVA = 5 # bônus quando listra salva a cor
# Elástico + anúncio até €10 quase sempre é comprado (cliente, 21/10/2026): o preço
# perdoa estes motivos de descarte (cor ruim e os graves continuam descartando).
# Sem listra Sundek, vivo (piping) e bicolor NÃO são mais perdoados (Daniel, 21/10/2026, revendo
# o app: short de vivo verde/laranja e o bicolor azul/branco "não entram, pelas listras laterais").
# Coleção antiga (patch só com o ícone) também não (Daniel, 03/11/2026: "coleção antiga não
# passa mesmo" — 10651161693, €9, tinha passado por aqui).
PRECO_BARATO_ELASTICO = 10.0
PERDOA_BARATO_ELASTICO = {"tecido_brilhoso"}

# Cores em que um short SEM elástico ainda é aceito (cliente, out/2026: só preto e branco).
CORES_SEM_ELASTICO = ("preto", "negro", "branco", "blanco")

# Exclusões automáticas (além de ruim/estampado/desbotado):
# bicolor, botao/velcro, tecido_brilhoso → descarte direto no bloco de exclusoes
# sem elástico + tamanho numérico fora de 31-34 → exclusão (doc 1.2)


def _parse_preco(preco_str: str | None) -> float | None:
    """'4,90 €' → 4.90"""
    if not preco_str:
        return None
    nums = re.findall(r"[\d,\.]+", preco_str)
    if not nums:
        return None
    try:
        return float(nums[0].replace(",", "."))
    except ValueError:
        return None


def _oferta_redonda(base: float) -> int:
    """Preço de oferta 'psicológico': maior múltiplo de 5 abaixo do preço base,
    com piso de 80% do base (não ofender em itens baratos).
    Ex: base 35 → 30 · 34 → 30 · 20 → 16 · 9 → 7."""
    alvo5 = math.floor((base - 0.01) / 5) * 5
    piso = round(base * 0.80)
    return max(int(alvo5), int(piso), 1)


def _eur(v: float) -> str:
    """13.0 → "13" · 9.99 → "9,99" (vírgula, como o Vinted mostra)."""
    return f"{v:.0f}" if abs(v - round(v)) < 0.005 else f"{v:.2f}".replace(".", ",")


def _negociacao(base: float | None, teto: float, ratio: float | None) -> dict:
    """Sugestão de como abordar o vendedor (oferta no Vinted é sobre o preço BASE).
    - preço já dentro do teto (ratio ≤ 1) → FECHAR: oferta concreta redonda.
    - preço acima do teto (ratio > 1, distante) → NEGOCIAR: pedir 'best price', alvo = teto.
    """
    if not base:
        return {}
    pedem = _eur(base)
    if ratio is not None and ratio <= 1.0:
        oferta = _oferta_redonda(base)
        return {
            "modo": "fechar",
            "oferta": oferta,
            "msg": f"💰 Ofereça €{oferta} (pedem €{pedem}). Se recusar, ainda vale pagar €{pedem}.",
        }
    # O teto vale pro preço COM a taxa do Vinted (5% + €0,70); a oferta é sobre o preço base.
    # Ex.: pedem €12 (€13,30 com taxa), teto €13 → ofereça €11 (€12,25 com taxa).
    alvo = int(math.floor((teto - 0.70) / 1.05)) if teto and teto > 1.75 else None
    if alvo is not None and alvo >= base:
        alvo = max(1, math.ceil(base) - 1)
    return {
        "modo": "negociar",
        "oferta": alvo,
        "msg": (f"🗨️ Pedem €{pedem} — só vale até €{alvo} (com a taxa, ≈ €{_eur(alvo * 1.05 + 0.70)}). "
                f"Ofereça €{alvo} ou pergunte: \"¿Me lo dejas en {alvo} €?\""
                if alvo else f"🗨️ Pedem €{pedem}. Peça desconto: \"¿Cuál es tu mejor precio?\""),
    }


def _preco_efetivo(item: dict) -> float | None:
    """Preço que o comprador REALMENTE paga = item + proteção ao comprador
    (campo 'preco_total' do Vinted, ex: 20,00 → 21,70). NÃO inclui frete.
    Trava de sanidade: o total só vale se ficar entre o base e ~base×1.4+€2
    (proteção é ~5% + €0.70); fora disso (ex: capturou frete) cai pro base."""
    base = _parse_preco(item.get("preco"))
    total = _parse_preco(item.get("preco_total"))
    if total is not None and base is not None:
        if base <= total <= base * 1.4 + 2:
            return total
        return base  # total suspeito (provável frete) → usa base
    return total if base is None else base


def _tamanho_key(tamanho: str | None) -> str:
    if not tamanho:
        return "L"
    t = (tamanho or "").strip().upper()
    if re.search(r"\b[2-9]\s*XL\b", t):  # 2XL/3XL/4XL... = XXL ou maior ("4XL" caía em XL)
        return "XXL"
    for key in ("XXL", "XL", "M", "L", "S"):  # XXL antes de XL
        if key in t:
            return key
    # Numeric (31, 32, 33, 34 → L equivalent)
    if re.search(r"\b(29|30|31|32|33|34)\b", t):
        return "L"
    return "L"


# Tamanho em letra solto no texto: "Short M", "(S)", "taglia XL", "tg. L". Não pega
# "L'été" nem "M502" (exige separador dos dois lados).
_LETRA_TAMANHO_RE = re.compile(r"(?:^|[\s(/,:.-])(XXL|XL|XS|S|M|L)(?=$|[\s)/,.;-])", re.I)


def _e_tamanho_letra(tamanho: str | None) -> bool:
    """Campo tamanho do Vinted é S/M/L/XL (o vendedor escolheu a letra)."""
    return bool(re.fullmatch(r"S|M|L|XL", (tamanho or "").strip().upper()))


def _tamanho_efetivo(tamanho: str | None, titulo: str | None) -> str:
    """Tamanho a usar no score. "Talla única" no campo, com a letra no título ("Short de
    bain Sundek taille S"), vale a letra do título (08/11/2026: ~17 em 60 dias cortados
    como infantil com tamanho adulto escrito no título)."""
    t = (tamanho or "").strip()
    if re.search(r"talla\s*[úu]nica", t, re.I):
        m = _LETRA_TAMANHO_RE.search(titulo or "")
        if m:
            return m.group(1).upper()
    return t


def _tamanho_numerico(tamanho: str | None, titulo: str | None = None,
                      letra_manda: bool = True) -> int | None:
    """Retorna tamanho numérico se houver (campo tamanho OU título do anúncio).
    Com `letra_manda`, campo em letra (S–XL) manda e número no título não conta (08/11/2026:
    "Costume Sundek taglia S (30)" e "sundek 38 xl" eram cortados pelo número com o tamanho
    do anúncio aceito — 228 em 60 dias). O score passa letra_manda=False no SEM elástico:
    o manual pede cintura 31–34 justamente nele."""
    if letra_manda and _e_tamanho_letra(tamanho):
        return None
    for txt in (tamanho, titulo):
        if not txt:
            continue
        m = re.search(r"\b(2[5-9]|3[0-9])\b", txt)
        if m:
            return int(m.group())
    return None


def calcular_teto(tier_final: str, tamanho: str, tem_elastico: bool, tem_etiqueta: bool) -> float:
    base = TETO_BASE.get(tier_final, 0)
    tam_key = _tamanho_key(tamanho)
    base += MOD_TAMANHO.get(tam_key, 0)
    base += MOD_ELASTICO.get(bool(tem_elastico), 0)
    base += MOD_ETIQUETA.get(bool(tem_etiqueta), 0)
    return max(base, 0)


# ── LOTE (várias peças num anúncio), 09/12/2026 ────────────────────────────────────────────
# Pedido do Daniel (09/12/2026), sobre 11083049731 ("Lot de 4 maillots de bain Sundek taille M",
# €45, descartado por listra_na_frente — a foto mostra 4 shorts clássicos com o bolso e a listra
# nas costas): "se reconhecer que é lote, ver quantos tem, faz a média de preço, se os modelos
# fazem sentido... pelo menos 3/4 dos modelos fazerem sentido". O agente de lote
# (classify/lote.py) faz a ficha de cada short; aqui, uma peça "faz sentido" quando não seria
# excluída como short único pelo que dá para ver no lote: listra Sundek, sem listra na frente,
# liso, não desbotada, cor que não é ruim (o verde-limão com listra azul/branca vale, pelo
# avaliar_combo) e bolso que não é da coleção antiga. Lote nunca é comprável direto (cliente,
# 21/10/2026): passou → barganha.
# Elástico peça por peça (10/12/2026, áudio do cliente sobre os lotes de boardshort antigo que
# viraram barganha): a mesma lógica do short único — cós reto (sem elástico) só conta em preto ou
# branco e com o teto sem elástico; botão/velcro no fly e tecido brilhoso não contam. Cós que não
# aparece conta como elástico, mas o lote ganha o aviso "conferir_elastico_lote". Ficha antiga, sem o
# campo "cos", segue como antes (elástico presumido) até ser reanalisada. Lote feminino (título)
# sai direto.
LOTE_FRACAO_MIN = 0.75   # "pelo menos 3/4 dos modelos"
LOTE_FOLGA_PRECO = 1.25  # mesma folga do short único (preço até o teto × 1,25)
_TIERS_ACEITOS = ("ok", "boa", "muito_boa", "maravilhoso")
LOTE_FEMININO = re.compile(r"\b(donna|donne|femme|femmes|mujer|mujeres|woman|women|womens|ladies|"
                           r"damen|dames|femminile|femenino|f[ée]minin|feminino)\b", re.IGNORECASE)


def _sem_elastico_ok(cor_principal: str | None) -> bool:
    """Short sem elástico só vale em preto ou branco (CORES_SEM_ELASTICO, cliente out/2026)."""
    c = (cor_principal or "").lower()
    return any(k in c for k in CORES_SEM_ELASTICO)


def _inteiro(v) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def peca_faz_sentido(p: dict) -> tuple[bool, str]:
    """(faz sentido?, por que não) de uma peça do lote (ficha de classify/lote.py)."""
    if p.get("tipo_peca") not in (None, "short_de_banho"):
        return False, "não é short de banho"
    if p.get("e_sundek") == "nao":
        return False, "outra marca"
    if p.get("estampado_ou_logo_grande") is True:
        return False, "estampado ou logo grande"
    if p.get("desbotado_ou_gasto") is True:
        return False, "desbotado"
    if p.get("tem_listra_sundek") is not True:  # "nao_visivel": não dá para conferir → não conta
        return False, "listra não aparece" if p.get("tem_listra_sundek") == "nao_visivel" else "sem a listra Sundek"
    if p.get("listra_na_frente") is True:
        return False, "listra na frente"
    if p.get("bolso_traseiro") == "patch_so_icone":
        return False, "bolso só com o logo (coleção antiga)"
    if p.get("tecido_brilhoso") is True:
        return False, "tecido brilhoso"
    if p.get("fechamento_fly") in ("botao", "velcro"):
        return False, f"{p['fechamento_fly']} no fly"
    if p.get("cos") == "reto" and not _sem_elastico_ok(p.get("cor_principal")):
        return False, "sem elástico"
    tier = p.get("tier_final") or p.get("tier") or p.get("tier_cor")
    if tier not in _TIERS_ACEITOS:
        return False, "cor ruim" if tier == "ruim" else "cor sem avaliação"
    return True, ""


def _score_lote(item: dict, lote: dict) -> dict:
    """Decisão do lote: barganha se pelo menos 3/4 das peças fazem sentido e o preço por peça
    (com a taxa) cabe no teto médio delas × 1,25; senão descartado, com o motivo."""
    pecas = [p for p in lote.get("pecas") or [] if isinstance(p, dict)]
    juizo = [peca_faz_sentido(p) for p in pecas]
    boas = [p for p, (ok, _) in zip(pecas, juizo) if ok]
    n = max(len(pecas), _inteiro(lote.get("qtd_pecas_total")),
            _inteiro((item.get("marca_check") or {}).get("qtd_pecas")), 1)
    fora: dict[str, int] = {}
    for ok, porque in juizo:
        if not ok:
            fora[porque] = fora.get(porque, 0) + 1
    nao_vistas = n - len(pecas)
    if nao_vistas > 0:
        fora["fora das fotos"] = nao_vistas
    tamanho = _tamanho_efetivo(item.get("tamanho"), item.get("titulo"))
    tam_key = _tamanho_key(tamanho)
    preco = _preco_efetivo(item)
    tetos = [calcular_teto(p.get("tier_final") or p.get("tier") or p.get("tier_cor"), tamanho,
                           p.get("cos") != "reto", False)
             for p in boas]
    cos_oculto = sum(1 for p in boas if p.get("cos") == "nao_visivel")
    teto_medio = sum(tetos) / len(tetos) if tetos else 0.0
    preco_peca = preco / n if preco else None
    resumo = {
        "n": n,
        "vistas": len(pecas),
        "fazem_sentido": len(boas),
        "preco_peca": round(preco_peca, 2) if preco_peca else None,
        "teto_medio": round(teto_medio, 2),
        **({"fora": fora} if fora else {}),
    }
    base = {"breakdown": {}, "lote": resumo}

    exclusoes = []
    if tam_key == "S" and tamanho.strip().upper().startswith("XS"):
        exclusoes.append("tamanho_XS")
    if tam_key == "XXL":
        exclusoes.append("tamanho_XXL")
    num = _tamanho_numerico(tamanho, item.get("titulo"))
    if num is not None and not (31 <= num <= 34):
        exclusoes.append(f"tamanho_numerico_{num}")
    if LOTE_FEMININO.search(item.get("titulo") or ""):
        exclusoes.append("lote_feminino")
    if exclusoes:
        return {"score": 0, "teto": 0, "decisao": "descartado", "motivo_exclusao": ", ".join(exclusoes), **base}

    if len(boas) < LOTE_FRACAO_MIN * n:
        detalhe = ", ".join(f"{q} {m}" for m, q in sorted(fora.items(), key=lambda mq: -mq[1]))
        return {"score": 0, "teto": 0, "decisao": "descartado", "motivo_exclusao": "lote_poucos_modelos",
                "motivo": f"lote: só {len(boas)} de {n} fazem sentido" + (f" ({detalhe})" if detalhe else ""),
                **base}

    teto_total = teto_medio * n
    ratio = preco / teto_total if preco and teto_total > 0 else None
    if ratio is not None and ratio > LOTE_FOLGA_PRECO:
        return {"score": 0, "teto": round(teto_total, 2), "preco_num": round(preco, 2), "decisao": "descartado",
                "motivo": (f"lote: €{_eur(preco_peca)} por peça acima do teto médio €{_eur(teto_medio)} "
                           f"× {LOTE_FOLGA_PRECO:g}"),
                **base}
    # Barganha (45–69): mais alto quanto mais peças fazem sentido e mais barato por peça.
    score = 45 + round(24 * (len(boas) / n) * max(0.0, 1 - (ratio if ratio is not None else 1) / LOTE_FOLGA_PRECO))
    return {
        "score": min(69, score),
        # Teto do LOTE (teto médio × peças): o card mostra "vale até" ao lado do preço do anúncio.
        "teto": round(teto_total, 2),
        "preco_num": round(preco, 2) if preco else None,
        "decisao": "medio",
        "motivo": (f"lote de {n}: {len(boas)} de {n} fazem sentido"
                   + (f" · €{_eur(preco_peca)} por peça (teto médio €{_eur(teto_medio)})" if preco_peca else "")
                   + (f" · o cós de {cos_oculto} não aparece: confira o elástico" if cos_oculto else "")),
        **({"flags": ["conferir_elastico_lote"]} if cos_oculto else {}),
        # A oferta é pelo lote inteiro (o vendedor recebe uma oferta pelo anúncio).
        "negociacao": _negociacao(_parse_preco(item.get("preco")), teto_total, ratio),
        **base,
    }


def calcular_score(item: dict) -> dict:
    """Retorna dict com score, teto, decisao e breakdown."""
    # Lote com a ficha de cada peça (classify/lote.py, 09/12/2026). Lote antigo, sem a ficha,
    # segue a regra de antes (passa pelo short único e, se passar, vira barganha lá embaixo).
    lote = item.get("lote")
    if (isinstance(lote, dict) and isinstance(lote.get("pecas"), list)
            and (item.get("classificacao") or {}).get("tipo") == "lote"):
        return _score_lote(item, lote)
    # Item que pulou etapas por "descarte garantido": os campos delas estão vazios
    # (elastico=None etc.) e o score cru lia isso como "sem elástico" — o app mostrava
    # "sem elástico" num short COM elástico descartado pelo PREÇO (05/11/2026,
    # 10675123283). O score passa a ser o do melhor caso, que dá o motivo de verdade.
    dg = (item.get("classificacao") or {}).get("descarte_garantido")
    if isinstance(dg, dict) and dg.get("etapa") in ETAPAS_IA:
        s = _score_melhor_caso(item, dg["etapa"])
        if s is not None:
            return {**s, "descarte_garantido": dg["etapa"]}
        # None = a regra mudou e o descarte deixou de ser garantido: score cru, e o
        # run.py manda reprocessar (_pulo_vencido).
    cl = item.get("classificacao") or {}
    cor_raw = item.get("cor")
    cor = cor_raw if isinstance(cor_raw, dict) else {}
    elastico = item.get("elastico") or {}
    etiqueta = item.get("etiqueta") or {}

    tipo = cl.get("tipo")
    # cor só é avaliada nos 'liso'; nos demais (estampado/desbotado/tamanho/marca)
    # vem vazia. Distinguir os dois evita o carimbo fantasma de 'cor_ruim'.
    cor_avaliada = bool(cor.get("tier") or cor.get("tier_final"))
    tier_final = cor.get("tier_final") or cor.get("tier") or "ruim"
    tamanho = _tamanho_efetivo(item.get("tamanho"), item.get("titulo"))
    tam_key = _tamanho_key(tamanho)
    tem_elastico = elastico.get("tem_elastico") is True
    tipo_fechamento = elastico.get("tipo_fechamento") or ("elastico" if tem_elastico else "sem")
    # Ganha o bônus de etiqueta se a foto mostra a hang-tag OU o anúncio é
    # "Novo com etiqueta" (manual 1.7). Binário — sem escala de condição.
    _estado = (item.get("estado") or "").lower()
    _declarado_com_etiqueta = ("etiqueta" in _estado or "etichett" in _estado or "tag" in _estado) and \
        not ("sin " in _estado or "sem " in _estado or "without" in _estado or "senza" in _estado)
    tem_etiqueta = etiqueta.get("tem_etiqueta") is True or _declarado_com_etiqueta
    listra_salva = cor.get("listra_tier") == "salva"
    bicolor = cl.get("bicolor", False)
    tecido_brilhoso = cl.get("tecido_brilhoso", False)
    tem_bolso_frontal = cl.get("tem_bolso_frontal", False)
    listra_na_frente = cl.get("listra_na_frente", False)
    tem_bolso_traseiro = cl.get("tem_bolso_traseiro")  # None = indefinido (não exclui)

    # Item que FALHOU na classificação (ex: cota 429, rede) não é "descartado"
    # (não foi julgado) — é "não classificado": precisa reprocessar.
    if tipo == "erro":
        return {
            "score": 0,
            "teto": 0,
            "decisao": "nao_classificado",
            "motivo": "erro na classificação (cota/rede) — será reprocessado",
            "breakdown": {},
        }

    # Filtros de exclusão → score 0
    exclusoes = []
    if tipo in ("estampado", "logo_grande", "nao_sundek", "nao_short", "tamanho_invalido", "infantil"):
        exclusoes.append(tipo)
    if cl.get("aparencia") == "desbotado" or tipo == "desbotado":
        exclusoes.append("desbotado")
    if tier_final == "ruim" and cor_avaliada:
        # Distingue "a cor já é ruim" de "a cor era ok mas a COMBINAÇÃO com a
        # listra ficou ruim" (ex: listra rara/destoante derruba uma cor ok).
        _tier_raw = cor.get("tier")
        _motivo_combo = cor.get("combo_motivo") or ""
        if _tier_raw == "ruim" or "independente das listras" in _motivo_combo:
            exclusoes.append("cor_ruim")
        else:
            exclusoes.append("combinacao_listra_cor_ruim")
    # LOTE (várias peças num anúncio): não exclui — vira barganha lá embaixo (cliente, 21/10/2026).
    from .prefilter import EXCLUSAO_LOTE
    lote = (item.get("marca_check") or {}).get("lote") is True or any(
        r.search(item.get("titulo") or "") for r, _ in EXCLUSAO_LOTE)
    if tecido_brilhoso:
        exclusoes.append("tecido_brilhoso")
    if bicolor:
        exclusoes.append("bicolor")
    if tipo_fechamento in ("botao", "velcro"):
        exclusoes.append(f"fechamento_{tipo_fechamento}")
    if tem_bolso_frontal:
        exclusoes.append("bolso_frontal")
    if listra_na_frente:
        exclusoes.append("listra_na_frente")
    if tem_bolso_traseiro is False:
        exclusoes.append("sem_bolso_traseiro")
    # Bolso só com logo (SEM o nome SUNDEK escrito) = coleção antiga → exclusão.
    if tem_bolso_traseiro is True and cl.get("bolso_traseiro_tem_nome") is False:
        exclusoes.append("bolso_so_logo_colecao_antiga")
    if tipo == "liso" and cl.get("tem_listra_lateral_sundek") is False:
        exclusoes.append("sem_listra_sundek")
    # SEM elástico só vale em PRETO / BRANCO (feedback do cliente, out/2026: "reduzir
    # os sem elástico — limitar a preto e branco"; antes aceitava azul marinho).
    # Fora dessas cores → EXCLUSÃO sempre (etiqueta não salva).
    if not tem_elastico:
        _cn = (cor.get("cor_principal") or "").lower()
        _cor_elite = any(k in _cn for k in CORES_SEM_ELASTICO)
        if not _cor_elite:
            exclusoes.append("sem_elastico_cor_fraca")
    # Piping: prompt dedicado detecta acabamento de costura disfarçado de listra
    if tipo == "liso" and cl.get("e_piping") is True:
        exclusoes.append("piping_nao_e_listra_sundek")
    if tam_key == "S" and tamanho.strip().upper().startswith("XS"):
        exclusoes.append("tamanho_XS")
    if tam_key == "XXL":
        exclusoes.append("tamanho_XXL")
    # Tamanho numérico fora de 31-34 = exclusão sempre (checa campo E título)
    num = _tamanho_numerico(tamanho, item.get("titulo"), letra_manda=tem_elastico)
    if num is not None and not (31 <= num <= 34):
        exclusoes.append(f"tamanho_numerico_{num}")

    # Elástico + anúncio até €10: o preço perdoa os motivos leves (lista acima).
    preco_anuncio = _parse_preco(item.get("preco"))
    barato_elastico = bool(tem_elastico and preco_anuncio and preco_anuncio <= PRECO_BARATO_ELASTICO)
    perdoadas = []
    if exclusoes and barato_elastico and set(exclusoes) <= PERDOA_BARATO_ELASTICO:
        perdoadas, exclusoes = exclusoes, []

    if exclusoes:
        return {
            "score": 0,
            "teto": 0,
            "decisao": "descartado",
            "motivo_exclusao": ", ".join(exclusoes),
            "breakdown": {},
        }

    # Parte 1 — Atributos
    pts_tier = PTS_TIER.get(tier_final, 0)
    pts_tam = PTS_TAMANHO.get(tam_key, 5)
    pts_el = PTS_ELASTICO if tem_elastico else PTS_SEM_ELASTICO
    pts_et = PTS_ETIQUETA if tem_etiqueta else 0
    pts_listra = PTS_LISTRA_SALVA if listra_salva else 0
    pts_atributos = max(0, pts_tier + pts_tam + pts_el + pts_et + pts_listra)

    # Parte 2 — Eficiência de preço (0~30)
    teto = calcular_teto(tier_final, tamanho, tem_elastico, tem_etiqueta)
    # Preço efetivo = item + proteção ao comprador (o que o comprador paga de fato).
    preco = _preco_efetivo(item)

    pts_preco = 0
    ratio = None
    if preco and teto > 0:
        ratio = preco / teto
        if ratio <= 0.50:
            pts_preco = 30
        elif ratio <= 0.70:
            pts_preco = 20
        elif ratio <= 0.90:
            pts_preco = 10
        elif ratio <= 1.00:
            pts_preco = 5
        else:
            pts_preco = 0

    score = min(100, pts_atributos + pts_preco)

    # Decisão
    if preco and teto > 0 and preco > teto * 1.25:
        decisao = "descartado"
        motivo = f"preço €{preco:.2f} acima do teto €{teto:.2f} × 1.25"
    elif score >= 70:
        decisao = "compravel"
        motivo = ""
    elif score >= 45:
        decisao = "medio"
        motivo = "tentar barganha"
    else:
        decisao = "descartado"
        motivo = "score baixo"

    # Override preço para elásticos: barato com elástico sempre vale olhar
    if tem_elastico and preco and tier_final != "ruim":
        if preco <= 9 and tier_final in ("boa", "muito_boa", "maravilhoso"):
            decisao = "compravel"
            motivo = "elástico + preço ≤ €9 + cor boa"
        elif preco <= 14 and decisao == "descartado":
            decisao = "medio"
            motivo = "elástico + preço ≤ €14"
    if barato_elastico and tier_final != "ruim":
        decisao = "compravel"
        motivo = f"elástico + anúncio ≤ €{PRECO_BARATO_ELASTICO:g}" + (
            f" (perdoa: {', '.join(perdoadas)})" if perdoadas else "")

    # Override SEM elástico (decisão do dono + feedback de votação):
    #   só vale se a cor for preto / branco (navy saiu em out/2026, pedido do cliente).
    #   preto → até €15 · branco → até €10.
    #   fora dessas cores → descarta. EXCEÇÃO: etiqueta visível → não descarta (revisar).
    if not tem_elastico and preco:
        cor_nome = (cor.get("cor_principal") or "").lower()
        is_preto = "preto" in cor_nome or "negro" in cor_nome
        is_branco = "branco" in cor_nome or "blanco" in cor_nome
        cor_elite = is_preto or is_branco
        cap = 15 if is_preto else (10 if is_branco else 0)

        # (cor não-elite já foi EXCLUÍDA no bloco de exclusões — aqui só chega cor elite)
        if cor_elite and preco <= cap:
            decisao = "compravel"
            motivo = f"sem elástico, {cor.get('cor_principal')} ≤ €{cap}"
        elif cor_elite:  # cor elite mas acima do cap (preto>15 / branco-navy>10)
            decisao = "descartado"
            motivo = f"sem elástico, {cor.get('cor_principal')} acima de €{cap}"

    # Lote: aparece como barganha (cliente, 21/10/2026), nunca como comprável direto.
    if lote and (decisao == "compravel" or (decisao == "descartado" and motivo == "score baixo")):
        decisao = "medio"
        motivo = "lote (várias peças) — barganha"

    # 2ª olhada do elástico (classify/elastico_confere.py, 19/11/2026): quando o recorte ampliado
    # do cós não mostra elástico, o anúncio não é descartado — ganha o aviso "conferir_elastico" e,
    # se a aprovação dependia do elástico, desce de comprável para barganha.
    flags = []
    confere = elastico.get("confere") if isinstance(elastico.get("confere"), dict) else {}
    if tem_elastico and confere.get("tem_elastico") is False and decisao in ("compravel", "medio"):
        flags.append("conferir_elastico")
        if decisao == "compravel":
            sem = calcular_score({**item, "elastico": {**elastico, "tem_elastico": False, "confere": None}})
            if sem.get("decisao") != "compravel":
                decisao = "medio"
                motivo = "a 2ª olhada no cós não viu elástico — confira antes de comprar"

    # Sugestão de negociação (preço a oferecer) — só pra candidatos.
    negociacao = {}
    if decisao in ("compravel", "medio"):
        negociacao = _negociacao(_parse_preco(item.get("preco")), teto, ratio)

    return {
        "score": score,
        "teto": round(teto, 2),
        "preco_num": round(preco, 2) if preco else None,
        "decisao": decisao,
        "motivo": motivo,
        **({"flags": flags} if flags else {}),
        "negociacao": negociacao,
        "breakdown": {
            "tier": pts_tier,
            "tamanho": pts_tam,
            "elastico": pts_el,
            "etiqueta": pts_et,
            "listra_bonus": pts_listra,
            "preco": pts_preco,
            "ratio_preco_teto": round(ratio, 2) if ratio else None,
        },
    }


# ── Descarte garantido (early-exit do pipeline, out/2026) ──────────────────────
# Etapas de IA na ordem do classify/run.py. Depois de cada uma, se o score dá
# DESCARTADO em QUALQUER resposta possível das etapas que faltam, elas só gastariam
# IA sem mudar a decisão → o run.py pula. Ex.: sem elástico + cor que não é
# preto/branco (= exclusão "sem_elastico_cor_fraca") ia pro bolso (gpt-4o, a etapa
# mais cara) e pra etiqueta à toa — 55% dos bolsos de out/2026.
ETAPAS_IA = ("marca", "tipo", "cor", "listra", "elastico", "bolso")
_RANK_TIER = {"ruim": 0, "ok": 1, "boa": 2, "muito_boa": 3, "maravilhoso": 4}


def _melhor_caso(item: dict, etapa: str, tem_elastico: bool | None) -> dict:
    """Cópia do item com as etapas DEPOIS de `etapa` no MELHOR caso possível (o que
    mais ajuda a passar no score). Só copia os dicts que altera (fotos ficam por ref)."""
    from ..utils.listra_tier import avaliar_combo
    k = ETAPAS_IA.index(etapa)
    x = dict(item)
    cl = dict(x.get("classificacao") or {})
    cl.pop("descarte_garantido", None)  # o melhor caso é o score normal (sem recursão)
    cor = dict(x["cor"]) if isinstance(x.get("cor"), dict) else {}
    if k < 1:  # tipo ainda não rodou
        cl.update(tipo="liso", aparencia="ok", tecido_brilhoso=False, listra_na_frente=False)
    if k < 2:  # cor ainda não rodou: melhor tier + preto (única cor aceita também sem elástico)
        cor = {"tier": "maravilhoso", "tier_final": "maravilhoso", "listra_tier": "salva",
               "cor_principal": "preto"}
    elif k < 3:  # cor conhecida, listra não: melhor combinação que uma listra poderia dar
        tier = cor.get("tier")
        finais = [avaliar_combo(cor.get("cor_principal") or "", ls, tier)["tier_final"]
                  for ls in (["azul"], ["branco"], ["azul", "branco"])]
        cor["tier_final"] = max(finais + [tier], key=lambda t: _RANK_TIER.get(t, -1))
        cor["listra_tier"] = "salva"
    if k < 3:  # listra ainda não rodou
        cl.update(tem_listra_lateral_sundek=True, e_piping=False, bicolor=False)
    if k < 4:  # elástico ainda não rodou (botão/velcro só excluem → melhor caso = sem)
        x["elastico"] = {"tem_elastico": tem_elastico, "tipo_fechamento": None}
    if k < 5:  # bolso ainda não rodou
        cl.update(tem_bolso_traseiro=True, bolso_traseiro_tem_nome=True, tem_bolso_frontal=False)
    x["etiqueta"] = {"tem_etiqueta": True}  # etiqueta é sempre a última
    x["classificacao"] = cl
    x["cor"] = cor
    return x


def descarte_garantido(item: dict, etapa: str) -> str | None:
    """Depois de `etapa` (uma de ETAPAS_IA), o item é DESCARTADO qualquer que seja a
    resposta das etapas seguintes? Devolve o motivo (str) se sim; None se ainda pode
    passar. Função pura sobre o score atual → muda junto quando a regra mudar."""
    s = _score_melhor_caso(item, etapa)
    if s is None:
        return None
    return s.get("motivo_exclusao") or s.get("motivo") or "descartado"


def _score_melhor_caso(item: dict, etapa: str) -> dict | None:
    """Score do item com as etapas depois de `etapa` no melhor caso, se ele é DESCARTADO
    em todos os casos (com e sem elástico quando o elástico ainda não rodou); None se
    algum caso passa. Devolve o score do caso mais favorável (com elástico)."""
    casos = (True, False) if ETAPAS_IA.index(etapa) < 4 else (None,)
    primeiro = None
    for tem_el in casos:
        s = calcular_score(_melhor_caso(item, etapa, tem_el))
        if s["decisao"] != "descartado":
            return None
        primeiro = primeiro or s
    return primeiro
