"""Filtros de busca e configuração da IA. Derivados do manual de regras."""

# Vilebrequin desligada em 20/10/2026 (foco 100% na Sundek), religada em 05/11/2026 só no app
# (modo sombra) e com o E-MAIL LIGADO em 13/11/2026. Desde 24/11/2026 o e-mail dela sai do próprio
# job ville, logo depois da análise (antes ia no e-mail da rodada seguinte do Sundek, ~6 min depois),
# com registro próprio em data/notificados-ville.json. Com VILLE_EMAIL = False ela volta à sombra:
# fica no app e os candidatos entram no registro de avisados sem envio (por isso ligar não mandou
# o acumulado).
# Para desligar tudo: VILLE_ATIVA = False + `if: false` no job `ville` do workflow.
VILLE_ATIVA = True
VILLE_EMAIL = True
# Short LISO da Ville fora das ofertas (cliente, áudio de 17/11/2026: "tirar esses Viles lisos de
# aparecer como oferta… tô nem comprando esses, tô só focando nos da tartaruga"). O liso para logo
# depois do padrão, sem gastar cor, etiqueta, cordão e fecho, e vai para os Descartados como "liso —
# fora do foco". Não há teste de autenticidade para liso (o bolso não tem estampa para conferir).
# Para voltar a mostrar: VILLE_LISO_OFERTA = True (os já descartados assim precisam de reanálise).
VILLE_LISO_OFERTA = False
# Tartaruga PEQUENA (miúda, em grade ou losango) fora das ofertas também (cliente, aba Decisões em
# 01/12/2026: "Não compro (tirar, igual ao liso)"). Mesmo caminho do liso: para depois do padrão e
# vai para os Descartados como "tartaruga pequena — fora do foco". Para voltar: True (+ reanálise).
VILLE_PEQUENA_OFERTA = False
# No app, só os anúncios da Ville vistos pela 1ª vez depois da volta (o acervo de set–out/2026
# está quase todo vendido e foi classificado com as regras antigas).
VILLE_APP_DESDE = "2026-11-05T00:00:00+00:00"

# ---------- Sundek ----------
SUNDEK = {
    "marca": "Sundek",
    "brand_id_vinted": 36501,
    "preco_min": 1,
    "preco_max": 45,           # €. Acima disso é zona de barganha.
    # Tamanhos aceitos (texto extraído da página). Inclui literais e numéricos.
    "tamanhos_aceitos": ["S", "M", "L", "XL", "29", "30", "31", "32", "33", "34"],
    # Sem filtro de size na URL — filtramos por texto no prefilter após extração.
    # Isso captura tamanhos numéricos (W29, W31...) que o Vinted não expõe por ID simples.
    "size_ids_vinted": {},
    "status_ids_vinted": {
        "nuevo_con_etiquetas": 6,
        "nuevo_sin_etiquetas": 1,
        "muy_bueno": 2,
        "bueno": 3,
    },
}

# ---------- Vilebrequin ----------
VILEBREQUIN = {
    "marca": "Vilebrequin",
    "brand_id_vinted": 99810,
    # Piso era €40 (a "faixa esperada" do manual), mas a regra de compra do cliente diz
    # tartaruga grande < €40 → comprável sempre, e liso/tartaruga pequena ótimo a €25: a
    # busca nunca trazia justamente os mais baratos (08/11/2026).
    "preco_min": 1,
    # Teto da busca: €100 até 01/12/2026; €120 a pedido do cliente (aba Decisões: "Até €120"; no
    # áudio de 23/11 ele comprou um acima de €100 negociando). De €100 a €120 entra como barganha.
    "preco_max": 120,
    "tamanhos_aceitos": ["S", "M", "L", "XL"],
    "size_ids_vinted": {"S": 207, "M": 208, "L": 209, "XL": 210},
    "status_ids_vinted": {
        "nuevo_con_etiquetas": 6,
        "nuevo_sin_etiquetas": 1,
        "muy_bueno": 2,
    },
}

# ---------- Vinted ----------
VINTED = {
    "home_url": "https://www.vinted.pt",
    "es_base_url": "https://www.vinted.es",
    "uk_base_url": "https://www.vinted.co.uk",
    "catalog_id_hombre": 5,
    "catalog_id_banho_hombre": 2050,
}

# ---------- Vinted UK (18/11/2026) ----------
# Além do vinted.es, as duas marcas também são buscadas no vinted.co.uk (Daniel, 18/11/2026). O UK
# é um Vinted à parte: anúncio de lá só se compra com conta e endereço no Reino Unido. Mesmos ids
# de marca, categoria, tamanho e estado do vinted.es (conferido em 18/11/2026). Os preços em libra
# viram euro na coleta (GBP_EUR), para as regras do score valerem iguais; o app e o e-mail mostram
# também o preço em libra. A cada rodada só abre os anúncios do UK ainda não vistos (sources/
# vinted_uk.py), para não alongar a rodada da Espanha. Para desligar: VINTED_UK = False.
VINTED_UK = True
GBP_EUR = 1.20      # BCE em 18/11/2026: 1,2006 (out–nov/2026 entre 1,17 e 1,20). Atualizar à mão.
UK_MAX_LISTA = 20   # anúncios mais novos do catálogo do UK olhados a cada rodada
UK_MAX_NOVOS = 10   # desses, quantos ainda não vistos são abertos por rodada (o resto fica pra próxima)

# Quantos itens a coleta deve trazer por execução (por marca).
# Override pontual via env MAX_ITEMS (ex: testar com 100 sem mexer no padrão).
import os as _os
MAX_ITEMS_POR_RODADA = int(_os.environ.get("MAX_ITEMS", "60"))

# Teto por anúncio na coleta e no verifica_vendidos (24/11/2026, scrape/vigia.py): passou disso,
# o navegador é fechado à força, o anúncio fica para a rodada seguinte e a coleta segue. Um anúncio
# normal leva de 3 a 15 s (o pior caso com os tetos do goto e do networkidle fica perto de 45 s).
TETO_ANUNCIO_S = 60

# Modelo de IA pra classificação visual.
IA = {
    "provider": "openai",
    "model": "gpt-4o-mini",      # padrão: liso/estampado, brand check, cor
    "model_detalhes": "gpt-4o",  # visão fina: elástico e etiqueta
    # 2º olhar do "desbotado" (só nos lisos que o tipo marcou desbotado) — rota sundek:desbotado.
    "model_desbotado": "anthropic/claude-haiku-5.5",
    "desbotado_votos": 3,
}

# Roteamento POR AGENTE (src/utils/llm.py). gpt-4o e gpt-4o-mini saem da API da OpenAI em
# 14/01/2027; estes substitutos empataram com a produção no gabarito (2 datasets, base prod20out,
# bench modelos2 out/2026: acerto por critério + decisão falso descarte/falsa passagem).
# Só entram em vigor com o secret OPENROUTER_API_KEY; sem ele (ou com IA_ROTAS_DESLIGADAS=1)
# tudo segue na OpenAI como antes. Se o OpenRouter falhar, a chamada cai no modelo legado.
# Agente sem rota aqui = OpenAI: cor (todos os substitutos leem o azul claro como médio →
# precisa recalibrar o prompt antes de trocar) e marca_recheck/listra_confirma/velcro (raros,
# ainda não medidos fora do gpt-4o).
# Opções lidas pelos módulos (não vão para a API): "colagem" (marca), "max_fotos" (tipo/cor).
_SEM_RACIOCINIO = {"reasoning": {"enabled": False}, "min_tokens": 2500}
_GEMINI3 = {"reasoning": {"effort": "minimal"}, "min_tokens": 3000}
IA_ROTAS = {
    # marca: idêntico à produção em 2 rodadas (0 itens mudados), US$0,00019/chamada (mini: 0,0018)
    # colagem DESLIGADA nesta rota: no flash-lite cada foto custa ~258 tokens (não 2.833) e a
    # colagem baixou e_sundek de 91/92 para 89/92 no gabarito (21/10).
    "sundek:marca": {"to": "openrouter:google/gemini-2.5-flash-lite", **_SEM_RACIOCINIO, "colagem": False,
                     "reserva": {"to": "openrouter:bytedance-seed/seed-2.0-mini", **_SEM_RACIOCINIO}},
    # tipo: +2/+1/0 em 3 rodadas, corrige 1 falso descarte (9280328167). Fixado no host CoreWeave
    # (bf16): no OpenRouter o gemma-4 só tem hosts de terceiros, e o Google Vertex deu erro 400 em
    # 25/93 itens. US$0,00022 (mini: 0,0019)
    # tipo: DESLIGADO em 21/10 (volta ao gpt-4o-mini). O gemma-4 marca listra_na_frente=true em
    # short com listra só na LATERAL (a própria justificativa diz "listras laterais"): 24 de ~55
    # aprovados do app viraram descarte na reclassificação. O gabarito não pegou. Não religar sem
    # medir listra_na_frente nos aprovados do app.
    # "sundek:tipo": {"to": "openrouter:google/gemma-4-26b-a4b-it", **_SEM_RACIOCINIO,
    #                 "provider": {"order": ["coreweave"], "allow_fallbacks": False},
    #                 "reserva": {"to": "openrouter:google/gemma-4-26b-a4b-it", **_SEM_RACIOCINIO}},
    # 2º olhar do desbotado (só nos lisos marcados desbotado; 3 votos) — Claude Haiku 5.5.
    # Sem a chave → não roda e vale o desbotado do tipo. Medição: reports/tipo_sundek.md.
    "sundek:desbotado": {"to": "openrouter:anthropic/claude-haiku-5.5", "min_tokens": 1500},
    # 2ª olhada do elástico nos aprovados (classify/elastico_confere.py, 19/11/2026): o gemini acha
    # o cós visto de trás, o Haiku julga o recorte ampliado. Sem as chaves → não confere.
    "sundek:elastico_local": {"to": "openrouter:google/gemini-3.5-flash-lite", **_GEMINI3},
    "sundek:elastico_confere": {"to": "openrouter:anthropic/claude-haiku-5.5", "min_tokens": 1500},
    # listra v3: +1 critério nas 2 rodadas, decisão igual; US$0,00065 (mini: 0,0023)
    "sundek:listra": {"to": "openrouter:bytedance-seed/seed-2.0-mini", **_SEM_RACIOCINIO,
                      # reserva +2 no gabarito, mas o Google tira o 3.1-flash-lite em 05/2027
                      "reserva": {"to": "openrouter:google/gemini-3.1-flash-lite", **_GEMINI3}},
    # elástico: DESLIGADO em 22/10 (volta ao gpt-4o, com o prompt v3). O seed-2.0-lite via
    # "franzido de elástico" em boardshort clássico de cós reto (3 de 3 apontados pelo Daniel no
    # app); com o prompt v3: gabarito sim 55/55 nos dois, não 21/23 (seed) × 22/23 (4o), os 3
    # do Daniel 1/3 × 3/3, fechamento 72/78 × 74/78. Achar substituto vigente antes de 14/01/2027.
    # # elástico (prompt sem CoT): critério −2/−1/0 em 3 rodadas; decisão igual exceto 1 falsa passagem
    # # sistemática (9279834011, ver relatório). US$0,0016 (4o: ~0,006 faturado / 0,011 lista)
    # # (sem reserva: o gemini-3.5-flash-lite, −2 com o prompt antigo, desaba no prompt sem CoT:
    # #  −11 e +4 falsas passagens no gabarito, 21/10)
    # "sundek:elastico": {"to": "openrouter:bytedance-seed/seed-2.0-lite", **_SEM_RACIOCINIO},
    # botão (localizador + detector): 19/21 votos "botão" do cliente (4o: 17/21), 0/35 FP;
    # gabarito 2/2, 0/56 FP. US$0,0022/item (4o: ~0,0105)
    "sundek:crop_fly": {"to": "openrouter:google/gemini-3.5-flash-lite", **_GEMINI3,
                        "reserva": {"to": "openrouter:google/gemma-4-31b-it", **_SEM_RACIOCINIO}},
    "sundek:botao": {"to": "openrouter:google/gemini-3.5-flash-lite", **_GEMINI3,
                     "reserva": {"to": "openrouter:google/gemma-4-31b-it", **_SEM_RACIOCINIO}},
    # bolso (localizador do patch + leitura): Δ0, decisão igual; US$0,0026/item (4o: ~0,011)
    "sundek:crop_patch": {"to": "openrouter:google/gemini-3.5-flash-lite", **_GEMINI3},
    "sundek:bolso": {"to": "openrouter:google/gemini-3.5-flash-lite", **_GEMINI3},
    # etiqueta: Δ0, decisão igual; US$0,0001 (mini: 0,0016)
    "sundek:etiqueta": {"to": "openrouter:qwen/qwen3.7-flash", **_SEM_RACIOCINIO},
    # Ville (gabarito ville + compráveis ville, 77 itens com resposta, 30/10/2026; 8 fotos em high):
    # cordão: gpt-4o-mini low/4 fotos 78% (achava 2 de 11 cordões CINZA = coleção antiga) →
    # Gemini 3.5 Flash-Lite 94% nas 2 rodadas (10 de 11 cinzas), US$0,0017/item (mini: 0,0015).
    # Haiku 5.5 deu 91–92% (reserva). gpt-6.1-sol 95% a US$0,0096.
    "ville:cordao": {"to": "openrouter:google/gemini-3.5-flash-lite", **_GEMINI3,
                     "reserva": {"to": "openrouter:anthropic/claude-haiku-5.5", "min_tokens": 1500}},
    # fecho: gpt-4o low/4 fotos 83% (6 cordões e 4 fivelas viravam "indefinido") → Gemini 3.5
    # Flash-Lite 92%, US$0,0015/item (4o: 0,0037). O erro que sobra é fivela↔botão (os dois excluem).
    "ville:fecho": {"to": "openrouter:google/gemini-3.5-flash-lite", **_GEMINI3,
                    "reserva": {"to": "openrouter:anthropic/claude-haiku-5.5", "min_tokens": 1500}},
    # cor de fundo da Ville: o principal fica no gpt-4o-mini (sem rota = OpenAI; com o prompt
    # cor_fundo_ville deu 91% vs 84–89% dos outros). Quando ele diz "branco", o Haiku 5.5 confere
    # (classify/cor_fundo_ville.py): o mini lia azul claríssimo como branco.
    "ville:cor_fundo_branco": {"to": "openrouter:anthropic/claude-haiku-5.5", "min_tokens": 1500},
    # Os agentes do Sundek que eram da OpenAI, agora pelo OpenRouter com o MESMO modelo e o mesmo
    # preço (05/11/2026): a chave da OpenAI foi invalidada em 04/11 (401 em toda chamada, nada
    # classificado desde 07:00 BRT). Daniel: "jogar as mesmas chaves que usamos na openai, só que
    # na openrouter". elástico/premiado repetem o IA_OPENAI (fotos em high, raciocínio médio).
    "sundek:tipo": "openrouter:openai/gpt-4o-mini",
    "sundek:cor": "openrouter:openai/gpt-4o-mini",
    "sundek:marca_recheck": "openrouter:openai/gpt-4o",
    "sundek:listra_confirma": "openrouter:openai/gpt-4o",
    "sundek:velcro": "openrouter:openai/gpt-4o",
    "sundek:elastico": {"to": "openrouter:openai/gpt-6.1-sol", "detail": "high",
                        "reasoning": {"effort": "medium"}, "min_tokens": 8000},
    "sundek:premiado": {"to": "openrouter:openai/gpt-6.1-sol", "detail": "high",
                        "reasoning": {"effort": "medium"}, "min_tokens": 8000},
    # lote (09/12/2026, classify/lote.py): ficha de cada short de um anúncio com várias peças.
    # Mesmo modelo/ajuste do elástico (contar e separar peças em foto de lote pede o modelo
    # forte); poucos por dia (137 lotes no acervo em ~2 meses). Sem reserva: falhou → "erro" e
    # volta na rodada seguinte (a OpenAI direta está sem chave).
    "sundek:lote": {"to": "openrouter:openai/gpt-6.1-sol", "detail": "high",
                    "reasoning": {"effort": "medium"}, "min_tokens": 8000},
    # Mesma troca na Ville (05/11/2026, antes de religar): padrão/tartaruga e marca (gpt-4o),
    # cor de fundo (gpt-4o-mini) e autenticidade (gpt-6.1-sol, como no IA_OPENAI).
    "ville:tartaruga": "openrouter:openai/gpt-4o",
    "ville:marca": "openrouter:openai/gpt-4o",
    "ville:cor_fundo": "openrouter:openai/gpt-4o-mini",
    # 12/11/2026: raciocínio médio (era baixo) — em baixo não via tartaruga cortada no contorno
    # do bolso ou inventava corte em original; ver prompts/autenticidade_ville_v2.py.
    "ville:autenticidade": {"to": "openrouter:openai/gpt-6.1-sol", "detail": "high",
                            "reasoning": {"effort": "medium"}, "min_tokens": 8000},
    # 2ª olhada do bolso nos aprovados "original" (classify/bolso_confere.py, 20/11/2026): acha o
    # bolso e a aba; depois 3 leituras dos recortes por borda. Sem as chaves → não confere.
    "ville:bolso_local": {"to": "openrouter:openai/gpt-6.1-sol", "reasoning": {"effort": "low"}, "min_tokens": 2000},
    "ville:bolso_confere": {"to": "openrouter:openai/gpt-6.1-sol", "reasoning": {"effort": "medium"}, "min_tokens": 8000},
    # Estado da Ville (desbotado + mancha → aviso), só nos candidatos: Haiku 3 votos + Gemini.
    # Bancada 05/11/2026 em classify/estado_ville.py.
    "ville:estado": {"to": "openrouter:anthropic/claude-haiku-5.5", "detail": "high", "min_tokens": 1500},
    "ville:estado_forte": {"to": "openrouter:google/gemini-3.5-flash-lite", "detail": "high", **_GEMINI3},
    # 2ª olhada do padrão (16/12/2026), só em tartaruga grande: letras, flores e mosaico em resolução
    # alta (classify/padrao_confere_ville.py). Bancada nos 40 "tartaruga grande" de 01–15/12, 3
    # leituras: o gpt-6.1-sol pegou os 4 fora do estilo e não tirou nenhum clássico nem as exceções
    # (estrela-do-mar, hibiscos turquesa); o Haiku 5.5 tirou 1 clássico (casco "vitral" lido como
    # mosaico), então fica só de reserva. ~US$ 0,004 por short, 1 a 6 shorts por dia.
    "ville:padrao_confere": {"to": "openrouter:openai/gpt-6.1-sol", "detail": "high", "reasoning": {"effort": "low"},
                             "min_tokens": 4000,
                             "reserva": {"to": "openrouter:anthropic/claude-haiku-5.5", "detail": "high", "min_tokens": 800}},
    # Fotos para os agentes (classify/orientacao.py, 13–14/11/2026), Sundek e Ville, depois da
    # marca. Chamada do LADO: de que lado está o cós, para pôr em pé a foto de cabeça para baixo
    # ou deitada (122 fotos de 31 anúncios reais: 16 giradas, as 16 certas). Chamada da VISTA, só
    # em anúncio com mais de 5 fotos: acha a foto das costas quando ela vem no fim do anúncio
    # (14 anúncios reais conferidos no olho, 2 precisavam e os 2 saíram certos). O
    # gemini-2.5-flash-lite (4x mais barato) errou o lado em várias fotos deitadas.
    # ~US$ 0,001 por anúncio de até 5 fotos; ~US$ 0,003 nos de mais de 5. Sem esta rota, as
    # fotos vão como vieram.
    "orientacao": {"to": "openrouter:google/gemini-3.5-flash-lite", **_GEMINI3},
}

# Modelo da OpenAI por agente, para agente SEM rota no OpenRouter (src/utils/llm.py).
# Na família gpt-5/6 o llm.py ajusta os parâmetros; effort = reasoning_effort; detail força o
# detail das fotos. Agente fora daqui usa o `model` que o módulo passa (gpt-4o / gpt-4o-mini).
IA_OPENAI = {
    # elástico (27/10/2026): gpt-6.1-sol em high + raciocínio médio. No gabarito empata com o
    # gpt-4o (com elástico 55/55, sem 25/26), mas acerta boardshorts clássicos que o 4o ainda
    # lia "com elástico" no app (Daniel: 10533955620 branco, 9680308686 azul). Não sai da API em
    # 14/01/2027. ~US$ 0,016/item (gpt-4o ~0,006). Em low ou com raciocínio baixo perde 6 "com".
    "sundek:elastico": {"model": "gpt-6.1-sol", "detail": "high", "effort": "medium"},
    # short premiado (28/10/2026): compara as fotos com os 3 modelos favoritos do cliente. Só
    # roda em comprável com elástico e corpo escuro (poucos por dia). ~US$ 0,012/item (medido).
    "sundek:premiado": {"model": "gpt-6.1-sol", "detail": "high", "effort": "medium"},
    # autenticidade da Ville v2 (02/11/2026): critério do comprador (bolso "completa"?, estampado sem
    # bolso, etiquetinha clonada) com as fotos inteiras. Bancada 79 itens: 5/7 falsos, 0/53
    # originais acusados (gpt-4o: 7/7 mas acusa 14/53; Gemini 4/7; Haiku 0/7). ~US$0,008/item.
    # 12/11/2026: critério do contorno do bolso + raciocínio médio. Gabarito + 1 falso novo, 60
    # peças: 6/6 falsos, 54/54 originais (antes 4/6 e 52/54). ~US$0,009/item (medido).
    "ville:autenticidade": {"model": "gpt-6.1-sol", "detail": "high", "effort": "medium"},
}

# Short premiado (classify/premiado.py): preço do ANÚNCIO (sem a taxa) até este valor →
# "🚨 COMPRA URGENTE" no e-mail e no app; acima → "⭐ short premiado disponível".
# Cliente (27/10/2026): "15 ou 20 euros" — €20 porque o teto desses shorts fica perto de €40 e
# o premiado de €20 de 27/10 vendeu em minutos.
PREMIADO_URGENTE_ATE = 20.0

# App (items.json) e e-mail só com anúncios RECENTES (Daniel, 26/10/2026): os 12 do e-mail de
# 21/10/2026 15:50 BRT + o que apareceu pela 1ª vez depois dele. O acervo antigo continua
# classificado (e no /history), só não aparece no app nem é avisado de novo — o ledger de
# notificados esquece depois de 30 dias e reenviava anúncio de julho/setembro como "novo".
APP_DESDE = "2026-10-21T18:50:00+00:00"
APP_TAMBEM_IDS = {
    "10434663113", "10429799119", "10435012306", "10472979058", "10438420408", "10434556060",
    "10468818456", "10467275521", "10381859411", "10433650344", "10454531920", "10441774590",
}

# Listra Sundek — faixa de UMA cor só conta como listra?
#   "conta"     = regra de jun/2026 (o prompt v3 sozinho).
#   "nao_conta" = decisão do CLIENTE (out/2026): faixa de UMA cor só na COSTURA LATERAL
#                 (ou viés na borda da perna) NÃO é listra. Quando o v3 diz "listra" com
#                 ≤1 cor, uma 2ª olhada (gpt-4o, detail high, prompts/listra_confirma.py)
#                 conta as cores e diz onde a faixa está; 1 cor + lateral/borda → sem listra.
#                 Arco nas costas de 1 cor continua contando (fora da decisão do cliente).
#                 Em produção (run.py) a 2ª olhada só roda em item ATIVO que iria PASSAR
#                 (≈ US$ 0,0095 cada; 1ª rodada ≈ 34 itens ≈ US$ 0,32; depois < US$ 1/mês).
#   Env LISTRA_FAIXA_UNICA sobrepõe (medição; o harness do gabarito confere todo disparado).
LISTRA_FAIXA_UNICA = "nao_conta"  # decidido pelo cliente em 20/10/2026

# Correções manuais da classificação, por anúncio: a IA errou um campo e o certo foi conferido
# por uma pessoa. classify/run.py aplica antes de recalcular o score em toda rodada.
CORRECOES_MANUAIS = {
    # 03/11/2026 (Daniel): meia-lua PRETA com o sol em traço neon e etiqueta "Made in the
    # U.S.A." = coleção antiga, sem o nome SUNDEK. A IA leu o desenho neon como "patch fluo".
    "10649425793": {"bolso_traseiro_tem_nome": False,
                    "bolso_evidencia": "Patch preto com o sol em traço neon, sem o nome SUNDEK "
                                       "(coleção antiga) — corrigido à mão em 03/11/2026"},
}

# ---------- Ralph Lauren (10/12/2026) ----------
# 3ª marca do radar, proposta "Radar Ralph Lauren com autenticação" assinada em 08/12/2026. Semana 1
# (esta parte): só a COLETA — busca no Vinted, filtro pelos cartões da busca e abertura dos anúncios
# que passam, gravando em data/ralph/. Ainda sem IA, sem app e sem e-mail: a análise de estado e
# autenticidade (6 fotos pedidas pelo cliente) vem nas semanas 2–3.
# Para desligar: RALPH_ATIVA = False (o job `ralph` do workflow sai sem fazer nada).
RALPH_ATIVA = True
RALPH = {
    "marca": "Ralph Lauren",
    # Ids de marca do Vinted (conferidos nos anúncios em 10/12/2026): 88 = "Ralph Lauren",
    # 4273 = "Polo Ralph Lauren". Fora: 430791 "Lauren Ralph Lauren" (linha feminina) e Chaps.
    "brand_ids_vinted": [88, 4273],
    # Cliente (10/12/2026): XS, S, M e G (= L), foco em S e M; XL fora. Ids de tamanho de homem do
    # Vinted: XS 206, S 207, M 208, L 209 (206 conferido nos cartões em 10/12/2026).
    "tamanhos_aceitos": ["XS", "S", "M", "L"],
    "size_ids_vinted": {"XS": 206, "S": 207, "M": 208, "L": 209},
    # Novo com etiqueta, novo sem etiqueta, muito bom, bom ("boas condições"; o estado fino é da IA).
    "status_ids_vinted": [6, 1, 2, 3],
    # Duas buscas por site. Categorias de homem do Vinted (árvore lida em 10/12/2026):
    #   77 = T-shirts; 267 = Hoodies & sweaters; 1812 = Zip-through hoodies & sweaters;
    #   1811 = Jumpers; 268 = Other jumpers; 1813 = Crew neck; 265 = Turtleneck (o quarter zip
    #   aparece espalhado nessas quatro, por isso entram e o título/IA separa).
    # Tetos do cliente (03/12/2026, já com a taxa do Vinted, sem frete; são direção, não corte):
    #   t-shirt £12 / €15; casaco de zíper e moletom £34 / €38,5 (mesmo teto, confirmado em 15/12);
    #   quarter zip £40 / €48 (cliente, 15/12/2026: "deixa em 40 por enquanto").
    # Como o teto já inclui a taxa, a análise compara com o preço TOTAL do anúncio (preço + taxa de
    # proteção do comprador), não com o preço sem taxa.
    # `preco_max_eur` da busca fica ~30% acima do teto para sobrar a zona de barganha.
    "buscas": {
        "tshirt": {"catalog_ids": [77], "preco_max_eur": 20},
        "malha": {"catalog_ids": [267, 1812, 1811, 268, 1813, 265], "preco_max_eur": 50},
    },
    "tetos_eur": {"tshirt": 15, "zip": 38.5, "hoodie": 38.5, "quarter_zip": 48},
    # Cores da t-shirt (cliente, 10/12/2026): preto, azul-marinho e branco.
    "cores_tshirt": ["preto", "azul-marinho", "branco"],
    # Cores do casaco de zíper e do moletom (cliente, 15/12/2026): as mesmas três.
    "cores_zip_hoodie": ["preto", "azul-marinho", "branco"],
    # Quarter zip (03/12/2026): melhores bege, marinho, preto; boas branco, cinza, chumbo, azul-bebê.
    # Fora dessas listas: só nota menor por enquanto (cliente, 15/12/2026).
    "cores_quarter_zip_top": ["bege", "azul-marinho", "preto"],
    "cores_quarter_zip_boas": ["branco", "cinza", "chumbo", "azul-bebê"],
    # Fotos que o cliente exige para autenticar (10/12/2026). Usadas na análise (semana 2–3).
    "fotos_autenticacao": ["etiqueta superior", "etiqueta QR code", "etiqueta de lavagem",
                           "peça inteira", "logo bordado", "costura interna do logo bordado"],
    # Sites: Espanha e UK, como as outras marcas. Portugal: aguardando o cliente.
    "sites": ["es", "uk"],
}
# Coleta: anúncios abertos por rodada (o resto fica para a próxima, os mais novos primeiro) e pausa
# entre aberturas. Em 10/12/2026 duas sessões abrindo anúncios sem pausa levaram "You are rate
# limited" do Vinted depois de ~15 páginas.
RALPH_MAX_ABRIR = int(_os.environ.get("RALPH_MAX_ABRIR", "16"))
RALPH_PAUSA_S = 1.5

# Análise com IA (semana 2, 11/12/2026) — classify/ralph_run.py, roda no job `ralph` depois da coleta.
# Três filtros em cascata para gastar pouco: (1) grátis — preço, tamanho e cor declarada; (2) FICHA
# barata (gemini-2.5-flash-lite, ~US$0,0003) — peça, cor, estado e quais das 6 fotos existem;
# (3) AUTENTICIDADE (Claude Haiku 5.5, ~US$0,0015) só em quem passou.
# Resultado em item["status"]: descartado | aprovado (vai ao cliente) | autenticador (confiança média,
# humano no Telegram) | pedir_fotos (faltam fotos do cliente; pedido ao vendedor ainda manual).
# Para desligar só a análise: RALPH_ANALISE = False (a coleta segue).
RALPH_ANALISE = _os.environ.get("RALPH_ANALISE", "1") != "0"
RALPH_ANALISE_POR_RODADA = int(_os.environ.get("RALPH_ANALISE_POR_RODADA", "40"))
RALPH_ANALISE_MAX_HORAS = 12      # aguardando há mais que isso sem análise → "expirado" (não gasta IA)
RALPH_ANALISE_TEMPO_S = 240       # orçamento de tempo da etapa por rodada
# Teto do cliente é DIREÇÃO, não corte: até +15% ainda analisa (score menor); acima, descarta.
RALPH_FOLGA_TETO = 1.15
RALPH_TETO_MAX_EUR: dict[str, float] = {}   # o quarter zip já tem teto de £40 (15/12/2026)
# Defeito (mancha, furo, bolinha, desbotado) só tira nota por enquanto (cliente, 15/12/2026); antes
# descartava.
RALPH_PENALIDADE_DEFEITO = 20
# Cores declaradas pelo vendedor (es/en) que tiram, antes da IA, a t-shirt, o casaco de zíper e o
# moletom (cliente: só preto, marinho e branco nas três). "Azul"/"Blue" e vazias seguem para a IA.
RALPH_CORES_DECLARADAS_FORA = {
    "gris", "grey", "gray", "rojo", "red", "verde", "green", "amarillo", "yellow", "naranja", "orange",
    "rosa", "pink", "morado", "purple", "lila", "lilac", "burdeos", "burgundy", "marron", "marrón",
    "brown", "beige", "caqui", "khaki", "crema", "cream", "azul claro", "light blue", "turquesa",
    "turquoise", "coral", "multicolor", "plateado", "silver", "dorado", "gold", "mostaza", "mustard",
    "verde oscuro", "dark green", "menta", "mint", "albaricoque", "apricot", "cuero", "tan",
}
# Fotos que o cliente exige para "aprovado" (10/12/2026: as 6; confirmado em 15/12: a maioria das
# peças é recente e tem QR, e o avesso do bordado, que quase nenhum anúncio mostra, é pedido ao vendedor).
RALPH_FOTOS_OBRIGATORIAS = ["etiqueta_superior", "etiqueta_qr", "etiqueta_lavagem", "peca_inteira",
                            "logo_bordado", "costura_interna_logo"]
# A autenticidade (etapa cara) só roda direto em nota ≥ RALPH_AUT_SCORE_MIN ou com as 6 fotos; o resto
# vai a "pedir_fotos" com a autenticidade pendente.
RALPH_AUT_SCORE_MIN = int(_os.environ.get("RALPH_AUT_SCORE_MIN", "70"))
# Pedido de fotos, fase 1 "um toque" (13/12/2026, classify/ralph_pedidos.py): cartão no Telegram com
# link do chat do Vinted + texto pronto; um humano envia. Secrets TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_RALPH
# (sem eles o passo não roda). Teto baixo por dia: o Vinted proíbe mensagens em massa (Termos, out/2026).
RALPH_PEDIDOS_TELEGRAM = _os.environ.get("RALPH_PEDIDOS_TELEGRAM", "1") != "0"
RALPH_PEDIDOS_DIA = int(_os.environ.get("RALPH_PEDIDOS_DIA", "15"))        # cartões por dia (Madri)
RALPH_PEDIDOS_POR_RODADA = 3
RALPH_PEDIDO_SCORE_MIN = int(_os.environ.get("RALPH_PEDIDO_SCORE_MIN", "70"))
RALPH_PEDIDO_MAX_HORAS = float(_os.environ.get("RALPH_PEDIDO_MAX_HORAS", "6"))  # anúncio mais velho que isso não vira cartão; cartão sem "Pedi" expira
RALPH_PEDIDO_PRAZO_H = 48         # pedido feito e sem fotos nesse prazo → "sem_resposta"
IA_ROTAS.update({
    "ralph:ficha": {"to": "openrouter:google/gemini-2.5-flash-lite", **_SEM_RACIOCINIO,
                    "reserva": {"to": "openrouter:bytedance-seed/seed-2.0-mini", **_SEM_RACIOCINIO}},
    "ralph:autenticidade": {"to": "openrouter:anthropic/claude-haiku-5.5", "min_tokens": 2000},
})

# Claude direto pela API da Anthropic (30/12/2026, crédito Claude do Daniel; provedor "anthropic:"
# em utils/llm_anthropic.py). Só as etapas que EMPATARAM ou MELHORARAM no gabarito (Sundek 50+43,
# Ville 50+38, 29–30/12, bancada em ~/Downloads/didi-claude-bench); o resto segue como acima.
# A reserva é a rota antiga: sem o secret ANTHROPIC_API_KEY, sem crédito ou numa recusa do Claude,
# o agente roda exatamente como antes. Custo simulado com os 81 anúncios de 29/12: Claude US$ 0,74/dia
# + OpenRouter US$ 0,78/dia (antes: OpenRouter US$ 1,28/dia).
def _claude(modelo: str, effort: str, antes, **extra) -> dict:
    return {"to": f"anthropic:{modelo}", "effort": effort, **extra, "reserva": antes}


_H, _S = "claude-haiku-5-5", "claude-sonnet-5-6"
IA_ROTAS.update({
    # Haiku: marca da Ville empata com o gpt-4o-mini e custa ~1/5
    # ville:tartaruga FICA no gpt-4o (30/12): na sombra de 50 Villes aprovados o Haiku mudou o tipo de 12
    # (tartaruga de fundo arabesco virou "outro") e o Sonnet de 9, a US$ 0,036 por anúncio (3x o gpt-4o).
    "ville:marca": _claude(_H, "low", IA_ROTAS["ville:marca"]),
    # tipo 91% × 87% (sundek) e 100% × 100% (compráveis); brilho 91% × 96% no sundek
    "sundek:tipo": _claude(_H, "low", IA_ROTAS["sundek:tipo"]),
    # Sonnet: elástico 96% × 93% (sombra: 1 de 40 aprovados muda); patch do bolso 92% × 84%;
    # fecho da Ville 98/100% × 98/97%
    "sundek:elastico": _claude(_S, "low", IA_ROTAS["sundek:elastico"]),
    # sundek:listra FICA (30/12): na sombra de 40 Sundeks aprovados o Sonnet tirou a listra de 4.
    "sundek:crop_patch": _claude(_S, "low", IA_ROTAS["sundek:crop_patch"]),
    "sundek:bolso": _claude(_S, "low", IA_ROTAS["sundek:bolso"]),
    "sundek:velcro": _claude(_S, "low", IA_ROTAS["sundek:velcro"]),
    "ville:fecho": _claude(_S, "low", IA_ROTAS["ville:fecho"]),
    # já eram Haiku 5.5 pelo OpenRouter: mesmo modelo, agora direto (raciocínio no padrão, médio)
    "sundek:desbotado": _claude(_H, "medium", IA_ROTAS["sundek:desbotado"], min_tokens=1500),
    "sundek:elastico_confere": _claude(_H, "medium", IA_ROTAS["sundek:elastico_confere"], min_tokens=1500),
    "ville:cor_fundo_branco": _claude(_H, "medium", IA_ROTAS["ville:cor_fundo_branco"], min_tokens=1500),
    "ville:estado": _claude(_H, "medium", IA_ROTAS["ville:estado"], min_tokens=1500),
})
