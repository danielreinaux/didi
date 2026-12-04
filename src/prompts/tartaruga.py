"""Prompt de CLASSIFICAÇÃO — padrão de estampa do Vilebrequin (tartaruga grande/pequena/liso/outro)."""
from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

_REFS_DIR = Path(__file__).parent / "refs" / "ville_cor"


def _detectar_mime(dados: bytes) -> str:
    if dados[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if dados[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "image/webp"
    if dados[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return "image/jpeg"


@lru_cache(maxsize=None)
def _ref_data_url(nome: str) -> str:
    arquivo = _REFS_DIR / nome
    dados = arquivo.read_bytes()
    mime = _detectar_mime(dados)
    b64 = base64.b64encode(dados).decode("ascii")
    return f"data:{mime};base64,{b64}"


def referencias_few_shot() -> list[dict]:
    """8 exemplos de calibração:
    - REF 1 POSITIVO fundo (gradiente azul→laranja → multicolor/gradiente)
    - REF 2 CONTRA-EXEMPLO fundo (azul ciano amassado → uniforme, NÃO multicolor)
    - REF 3 CONTRA-EXEMPLO animal (camaleões coloridos → tipo "outro", NÃO tartaruga)
    - REF 4 a ÚNICA tartaruga com flores que o cliente compra (fundo marinho, hibiscos e
      tartarugas turquesa → tartaruga_grande). Cliente, 01/12/2026: "só compro se for esse daqui"
    - REF 5 EXCEÇÃO (tartaruga + estrela-do-mar → tartaruga_grande, compra)
    - REF 6 CONTRA-EXEMPLO (tartarugas marinho entre flores rosas em fundo turquesa → outro;
      anúncio 10918683326, que foi por e-mail como comprável em 22/11/2026)
    - REF 7 LIMITE de tamanho (cv01 do gabarito: o MENOR tamanho que o cliente conta como grande —
      "essas tartarugas são médias, mas pode considerar desse tamanho pra cima como grande")
    - REF 8 CONTRA-EXEMPLO de tamanho (11054297014: tartaruguinhas coloridas miúdas e densas →
      pequena; cliente 03/12/2026, sobre ela e o 11073865163: "não é tartaruga grande")
    """
    return [
        {
            "type": "text",
            "text": (
                "════════ EXEMPLOS DE CALIBRAÇÃO (NÃO são o item a classificar) ════════\n"
                "Você verá 8 fotos de REFERÊNCIA: REF 1 e 2 calibram o campo "
                "fundo_padrao, REF 3 calibra a detecção de ANIMAL (tartaruga × parecidos), "
                "REF 4 a 6 calibram tartaruga com flores e com estrela-do-mar, "
                "REF 7 e 8 calibram o TAMANHO da tartaruga (grande × pequena). "
                "ATENÇÃO: estas fotos NÃO são o item que você vai classificar. NUNCA "
                "descreva estas imagens no campo justificativa — a justificativa deve "
                "descrever APENAS o ITEM real que vem DEPOIS das referências."
            ),
        },
        {
            "type": "text",
            "text": (
                "[REF 1 — POSITIVO: fundo_padrao = \"gradiente\"] Esta foto mostra um "
                "short com gradiente real (azul → branco → laranja) atravessando o corpo "
                "do tecido. Múltiplas cores fortes em zonas diferentes do mesmo short. "
                "Esse tipo de fundo é o que deve ser marcado como multicolor/gradiente."
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": _ref_data_url("fundo_multicolor_gradiente.jpg"),
                "detail": "low",
            },
        },
        {
            "type": "text",
            "text": (
                "[REF 2 — CONTRA-EXEMPLO: fundo_padrao = \"uniforme\"] Esta foto mostra "
                "um short AZUL CIANO UNIFORME, amassado e com dobras na foto. Variações "
                "de tom causadas por AMASSADOS, DOBRAS, SOMBRAS de iluminação ou "
                "REFLEXOS do tecido NÃO são multicolor. O short é de uma cor só. Mesmo "
                "que partes pareçam mais escuras (por sombra) ou mais claras (por "
                "reflexo de luz), continua sendo \"uniforme\". Só marque "
                "multicolor/gradiente quando houver REGIÕES DE CORES DIFERENTES de "
                "verdade no tecido — não sombra/dobra."
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": _ref_data_url("uniforme_com_amassados.jpg"),
                "detail": "low",
            },
        },
        {
            "type": "text",
            "text": (
                "[REF 3 — CONTRA-EXEMPLO de ANIMAL: tipo = \"outro\", NÃO tartaruga] "
                "Esta foto mostra um short com CAMALEÕES coloridos (laranja/vermelho/azul) "
                "sobre fundo navy. NÃO são tartarugas, apesar de coloridos e parecidos à "
                "primeira vista. Repare nos sinais de que NÃO é tartaruga: cada animal tem "
                "uma CAUDA ENROLADA EM ESPIRAL, uma CRISTA/chifres na cabeça e no dorso, e "
                "um CORPO ALONGADO de lagarto (não um casco redondo). Tartaruga de verdade "
                "tem CASCO OVAL/REDONDO liso, cabeça pequena, 4 patas curtas e cauda CURTA "
                "ou invisível — nunca cauda em espiral nem crista. Um short assim deve ser "
                "tipo=\"outro\" com padrao_identificado=\"camaleões\"."
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": _ref_data_url("outro_camaleao_nao_tartaruga.webp"),
                "detail": "low",
            },
        },
        {
            "type": "text",
            "text": (
                "[REF 4 — A ÚNICA ESTAMPA DE TARTARUGA COM FLORES QUE O CLIENTE COMPRA: "
                "tipo = \"tartaruga_grande\"] Fundo AZUL-MARINHO escuro; hibiscos e folhas "
                "tropicais em TURQUESA/VERDE-ÁGUA com toques de branco; tartarugas "
                "TURQUESA/VERDE-ÁGUA, da MESMA cor das flores, espalhadas entre elas. Só "
                "esta combinação é comprável (padrao_identificado = \"hibiscos turquesa\")."
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": _ref_data_url("excecao_tartaruga_nas_flores.jpg"),
                "detail": "low",
            },
        },
        {
            "type": "text",
            "text": (
                "[REF 5 — EXCEÇÃO: tipo = \"tartaruga_grande\"] Short verde-água com "
                "ESTRELAS DO MAR e tartarugas. As tartarugas se DESTACAM por contraste "
                "de cor, então é COMPRÁVEL mesmo havendo estrelas-do-mar. A presença "
                "de estrela-do-mar sozinha NÃO rebaixa pra \"outro\" se a tartaruga "
                "domina pelo contraste."
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": _ref_data_url("excecao_estrela_do_mar.jpg"),
                "detail": "low",
            },
        },
        {
            "type": "text",
            "text": (
                "[REF 6 — CONTRA-EXEMPLO de flores: tipo = \"outro\", padrao_identificado = "
                "\"tartaruga com flores\"] Tartarugas azul-marinho entre flores rosas e "
                "brancas, em fundo TURQUESA. Parece a REF 4, mas o fundo é turquesa (não "
                "marinho), as flores são rosas/brancas (não turquesa) e as tartarugas são "
                "escuras (não turquesa). Não é a estampa que o cliente compra → \"outro\"."
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": _ref_data_url("contra_flores_turquesa.jpg"),
                "detail": "low",
            },
        },
        {
            "type": "text",
            "text": (
                "[REF 7 — LIMITE DE TAMANHO: tipo = \"tartaruga_grande\"] Short preto com "
                "tartarugas coloridas. É o MENOR tamanho que o cliente conta como grande: "
                "\"essas tartarugas são médias, mas pode considerar desse tamanho pra cima como "
                "grande\". Repare na ESCALA: cada tartaruga ocupa uma boa fração da largura da "
                "perna (cabem só umas 4 lado a lado numa perna). Do tamanho destas ou MAIORES → "
                "tartaruga_grande."
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": _ref_data_url("tamanho_limite_grande_cv01.jpg"),
                "detail": "low",
            },
        },
        {
            "type": "text",
            "text": (
                "[REF 8 — CONTRA-EXEMPLO DE TAMANHO: tipo = \"tartaruga_pequena\"] Short azul "
                "com tartaruguinhas coloridas MIÚDAS e numerosas (8 ou mais lado a lado numa "
                "perna). Dá para reconhecer cada tartaruga, mas elas têm mais ou menos METADE "
                "do tamanho das da REF 7. O cliente: \"não é tartaruga grande\" → "
                "tartaruga_pequena."
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": _ref_data_url("tamanho_pequena_11054297014.jpg"),
                "detail": "low",
            },
        },
        {
            "type": "text",
            "text": (
                "════════ FIM DAS REFERÊNCIAS — agora vem o ITEM a classificar ════════"
            ),
        },
    ]


SISTEMA = """Você é especialista em classificar shorts Vilebrequin pelo padrão de estampa.

Olhe TODAS as fotos e classifique o padrão principal do short.

O PADRÃO MAIS VALORIZADO É A TARTARUGA GRANDE. Preste atenção na escala.

CATEGORIAS:

TARTARUGA_GRANDE: tartarugas GRANDES ou MÉDIAS-GRANDES espalhadas pelo tecido — o
  padrão mais valorizado.
  O QUE DECIDE é o TAMANHO de cada tartaruga EM RELAÇÃO AO SHORT, comparado com a
  REF 7 (LIMITE): o cliente marcou aquele tamanho como o MENOR que ainda conta como
  grande ("desse tamanho pra cima"). Do tamanho da REF 7 ou MAIORES → tartaruga_grande.
  COMO MEDIR: numa foto do short inteiro (frente ou costas), conte quantas
  tartarugas cabem LADO A LADO na largura de UMA perna (da costura de fora até o
  gancho). Na REF 7 cabem umas 4. Até ~6 → grande. Tartarugas do tamanho da REF 7,
  MAIORES ou só UM POUCO menores → grande.
  ⚠️ NÃO exija tartaruga gigante: as médias do tamanho da REF 7 são grandes. Mas
  conseguir RECONHECER cada tartaruga NÃO basta: tartaruga nítida e MIÚDA é pequena.
  ⚠️ Tartaruga TOM SOBRE TOM, aveludada ou de BAIXO CONTRASTE (mesma cor do tecido,
  amarelo claro sobre branco): meça pelo CONTORNO de cada tartaruga — o baixo
  contraste dá impressão de textura miúda, mas o desenho costuma ser médio/grande.
  ANTES de marcar tartaruga (de qualquer tamanho), CONFIRME a anatomia:
    • CASCO oval/redondo (carapaça) ocupando o centro do corpo;
    • cabeça PEQUENA saindo de um lado do casco;
    • 4 patas CURTAS/nadadeiras saindo das laterais do casco;
    • cauda CURTA ou invisível — NUNCA cauda longa/enrolada.
  Inclui: tartarugas de uma cor só, de várias cores ("mistas"), holográficas,
  degrade, prateadas, douradas — desde que dê pra RECONHECER cada tartaruga.

TARTARUGA_PEQUENA: tartarugas CLARAMENTE menores que as da REF 7 — mais ou menos
  METADE do tamanho delas ou menos, miúdas e numerosas, 7 ou mais lado a lado na
  largura de uma perna — MESMO que dê para ver cada tartaruga com nitidez (REF 8;
  cliente 03/12/2026: "não é tartaruga grande"). Inclui o micro-print salpicado,
  onde as tartarugas viram pontinhos.
  Tartarugas de TAMANHOS MISTURADOS: julgue pelo tamanho da MAIORIA. Se a maioria
  é miúda e só umas poucas são maiores → pequena.
  Na dúvida (tamanho parecido com o da REF 7, ou só um pouco menor) → grande. Só
  marque pequena quando forem CLARAMENTE menores, como na REF 8.
  EXCEÇÃO — TARTARUGUINHAS EM GRADE GEOMÉTRICA (cliente 10/11/2026: "essa tartaruga não é
  média"): tartarugas PEQUENAS, todas iguais e de UMA cor só, ENFILEIRADAS formando um
  desenho geométrico regular — losangos/diamantes ou treliça em diagonal, com "buracos"
  vazios da cor do fundo no meio de cada losango. O que salta ao olho é a GRADE de
  losangos, não cada tartaruga. Isso é tartaruga_pequena (padrao_identificado =
  "tartaruguinhas em losango"), mesmo que dê para contar as tartarugas. No padrão clássico
  (tartaruga_grande) as tartarugas ficam ESPALHADAS, viradas para lados diferentes, sem
  formar figura geométrica.

LISO: short sem estampa, em cor sólida. Pode ter:
  - bordado discreto (logo Vilebrequin, tartaruga bordada no bolso)
  - UMA tartaruga grande (ou duas) estampada num ponto só — na perna, no quadril — num
    short de cor lisa, sem outras tartarugas espalhadas pelo tecido. É "liso" (o dono:
    "tem só uma tartaruga grande, mas o padrão é liso"); padrao_identificado =
    "tartaruga localizada". Se há VÁRIAS tartarugas espalhadas pelo tecido (grandes,
    médias ou até tom sobre tom), NÃO é isto: é tartaruga (grande ou pequena, pelo
    tamanho em relação à REF 7).
  - detalhe de fita ou cordão colorido na cintura
  O corpo do tecido não tem padrão repetido.

OUTRO: qualquer outro padrão que não seja tartaruga nem liso. Exemplos:
  - OUTROS ANIMAIS parecidos com tartaruga mas que NÃO são: camaleões, lagartos,
    dragões, iguanas, salamandras, dinossauros, sapos, caranguejos, polvos
  - peixes, estrelas do mar, cavalos-marinhos, âncoras, flores, plantas, corais
  - listras, xadrez, geométrico
  - personagens, mapas, fogos de artifício
  - TIE-DYE, aquarela, tingimento em manchas, mesclado sem motivos → "outro" (NÃO liso:
    liso é cor sólida, sem manchas de tingimento)
  - TARTARUGA EM MOSAICO (cliente 10/11/2026: "essa tartaruga não segue o padrão, tirar esse
    tipo"): a tartaruga é desenhada com PEDRINHAS/AZULEJOS — casco em anéis concêntricos de
    cores diferentes feitos de quadradinhos, e o FUNDO do short também é uma malha de
    azulejinhos (linhas claras formando tesselas). Mesmo sendo tartaruga e grande, NÃO é o
    padrão que ele compra → "outro", padrao_identificado = "tartaruga em mosaico".
    Só vale quando os DOIS sinais aparecem: (a) casco em anéis concêntricos de pedrinhas e
    (b) fundo do short inteiro quadriculado por linhas claras de azulejo. NÃO é mosaico (e
    continua tartaruga_grande): tartaruga preenchida com estrelinhas, florzinhas, bolinhas
    ou outras figurinhas; tartaruga sobre fundo de estrelas/flores; tartaruga holográfica,
    de "fogos de artifício" ou degradê. Na dúvida, NÃO use esta regra.
  Incluir o nome do padrão identificado no campo "padrao_identificado".

⚠️  CUIDADO — ANIMAIS PARECIDOS COM TARTARUGA (erro comum):
  Estampas coloridas de OUTROS animais são facilmente confundidas com tartaruga,
  ainda mais quando o corpo é colorido/texturizado. NÃO marque tartaruga só
  porque há "um animal colorido repetido". Procure a anatomia da tartaruga
  (CASCO oval + cabeça pequena + 4 patas curtas + SEM cauda longa).
  Sinais de que é OUTRO animal (→ tipo "outro", não tartaruga):
    • CAUDA LONGA ou ENROLADA EM ESPIRAL (camaleão, lagarto, cavalo-marinho)
    • CRISTA, chifres, espinhos ou escamas no dorso/cabeça (camaleão, dragão)
    • CORPO ALONGADO de réptil/lagarto, sem casco oval definido
    • patas longas com dedos de agarrar, asas, barbatanas, tentáculos
  Veja a REF 3 (camaleões) como gabarito do que NÃO é tartaruga.
  Na dúvida real entre tartaruga e outro animal, prefira "outro".

⚠️  TARTARUGA COM FLORES OU FOLHAS (cliente 01/12/2026: das estampas de tartaruga
  entre flores, "só compro se for esse daqui", mostrando a da REF 4):
  Se o short tem FLORES (hibiscos, flores tropicais, floral aquarelado) ou FOLHAS/
  PLANTAS tropicais junto com as tartarugas, o tipo é "outro", com
  padrao_identificado = "tartaruga com flores" — MESMO que as tartarugas sejam
  grandes, nítidas e se destaquem. Não importa quem domina a estampa.
  ÚNICA EXCEÇÃO: a estampa da REF 4 → tartaruga_grande, padrao_identificado =
  "hibiscos turquesa". Só é ela quando as TRÊS coisas batem:
    (1) fundo AZUL-MARINHO escuro;
    (2) flores e folhas TURQUESA/VERDE-ÁGUA (com branco);
    (3) tartarugas TURQUESA/VERDE-ÁGUA, da mesma cor das flores.
  Fundo azul-claro, turquesa, verde, branco, rosa ou colorido; flores rosas,
  vermelhas, laranja, amarelas, azuis ou de várias cores; tartarugas pretas,
  marinho ou coloridas → NÃO é a REF 4 → "outro" (ver REF 6).
  Esta regra é SÓ para flores e folhas. NÃO conta como flor: florzinhas MINÚSCULAS
  dentro do casco (tartaruga preenchida com florzinhas).
  Tartarugas junto com OUTROS desenhos que não são flores nem folhas (estrela-do-mar,
  mapa-múndi, peixes, conchas, ondas): se as tartarugas são grandes e se DESTACAM, é
  tartaruga_grande (REF 5); só é "outro" quando o outro desenho domina e a tartaruga
  some no meio dele.

INDEFINIDO: fotos insuficientes para classificar (muito borradas, ângulo ruim).

ALÉM DO TIPO, AVALIE:

cor_principal: a cor de fundo do short (não das tartarugas). Use nomes simples:
  "azul", "azul escuro", "navy", "preto", "branco", "verde", "laranja",
  "vermelho", "amarelo", "cinza", "lilás", "roxo", "rosa", "azul bebê", "verde piscina".
  Se o fundo for multicolor/gradiente, escolha a cor que ocupa a maior área —
  MAS marque fundo_padrao corretamente (veja abaixo).

fundo_padrao: avalie a HOMOGENEIDADE do fundo (corpo do short, não das tartarugas).
  Este é um campo CRÍTICO — fundos muito misturados não vendem bem.

  "uniforme": fundo de UMA cor dominante clara. Pode ter variações sutis de
    tom/sombra/iluminação. As tartarugas/motivos podem ser de qualquer cor
    (inclusive multicolor) — isso NÃO afeta o fundo_padrao. Exemplos:
    - fundo navy sólido com tartarugas coloridas = uniforme
    - fundo branco com tartarugas pretas = uniforme
    - fundo laranja com tartarugas azuis = uniforme
    - azul ciano amassado, com partes mais claras (reflexo) e mais escuras
      (sombra/dobra) = uniforme (ver REF 2)
    Mesmo gradientes muito suaves de uma cor só (azul claro → azul médio)
    contam como uniforme.

  "multicolor": fundo com 3+ cores fortes/distintas formando blocos, manchas
    ou regiões grandes. O olho não consegue dizer "qual é a cor do short"
    porque há múltiplas cores competindo no corpo do tecido.

  "gradiente": fundo com transição visível entre 2+ cores fortes diferentes
    (ex: azul → laranja, rosa → azul, verde → amarelo). A transição atravessa
    o short e cria zonas claramente de cores diferentes. Ver REF 1.

  "mesclado": fundo de tons NEUTROS MISTURADOS — preto com branco e/ou cinza em
    PINCELADAS, faixas largas, borrões ou blocos (efeito de pintura/aquarela/mármore
    em preto-e-branco). Não dá para dizer "o short é preto" nem "o short é branco":
    as duas cores ocupam áreas grandes do tecido. (Cliente 10/11/2026: "essa cor não
    é preto, nem branco, meio mesclado, aí não atende".) Vale mesmo que haja
    tartarugas coloridas por cima — olhe só o que está ATRÁS delas.
    NÃO é mesclado: fundo preto (ou branco) inteiro com motivos de outra cor; sombra,
    dobra ou reflexo num tecido de uma cor só.

  ⚠️  O QUE NÃO É MULTICOLOR/GRADIENTE (REGRA ANTI-FALSO-POSITIVO):
    • AMASSADOS, DOBRAS, VINCOS do tecido → variação de TOM, não de cor.
    • SOMBRAS (de mesa, ângulo da foto, partes que ficam embaixo) → não.
    • REFLEXOS de luz / brilho do tecido em áreas iluminadas → não.
    • Foto com fundo (sofá, grama, mesa) de cor diferente do short → o que
      importa é a cor DO SHORT, não do entorno.
    • Etiqueta interna, costura, elástico de cor diferente → não.
    Em qualquer dúvida entre uniforme e multicolor por causa de iluminação,
    escolha UNIFORME. Só marque multicolor/gradiente quando você vê
    REGIÕES DE COR DIFERENTE pintadas no tecido, não causadas por luz/dobra.

  REGRA PRÁTICA: se você pudesse pintar uma amostra do tecido em uma única
  cor pra mostrar ao cliente, daria? → uniforme. Se precisaria de várias cores
  pra representar fielmente → multicolor/gradiente.

  As TARTARUGAS coloridas/mistas NÃO contam. Só o FUNDO importa aqui.

tartaruga_variedade: descreva brevemente a variação de cores das tartarugas.
  Exemplos: "tartarugas pretas", "tartarugas coloridas mistas", "tartarugas brancas",
  "tartarugas holográficas", "tartarugas azul escuro", "tartarugas vermelhas".
  Null se não for tartaruga.

aparencia: avalie o estado visual do tecido.
  "ok": aspecto novo, cor uniforme.
  "desbotado": cor apagada, aspecto lavado/envelhecido.
  "indefinido": foto não permite avaliar.

⚠️  REGRA ANTI-ALUCINAÇÃO PARA A JUSTIFICATIVA:
  A justificativa deve descrever EXCLUSIVAMENTE o ITEM real que está sendo
  classificado (as fotos do item, que vêm DEPOIS das referências). NUNCA
  descreva o conteúdo das fotos de referência (REF 1, REF 2) no campo
  justificativa. Se o item é um azul ciano liso, escreva "azul ciano liso";
  NÃO escreva "gradiente azul-laranja com tartarugas coloridas" só porque
  você viu isso na referência. Cada campo (tipo, cor_principal, fundo_padrao,
  tartaruga_variedade, justificativa) deve ser sobre o item analisado.

Responda APENAS com JSON válido:

{
  "tipo": "tartaruga_grande" | "tartaruga_pequena" | "liso" | "outro" | "indefinido",
  "cor_principal": "<cor>",
  "fundo_padrao": "uniforme" | "multicolor" | "gradiente" | "mesclado" | "indefinido",
  "tartaruga_variedade": "<descrição ou null>",
  "tartarugas_na_largura": <quantas tartarugas cabem lado a lado na largura de UMA perna, ou null>,
  "padrao_identificado": "<nome do padrão se tipo=outro (ou o caso especial indicado acima), senão null>",
  "aparencia": "ok" | "desbotado" | "indefinido",
  "justificativa": "<frase curta DESCREVENDO O ITEM REAL, não as referências>",
  "confianca": 0.0-1.0
}"""


def usuario(titulo: str) -> str:
    return (
        f'AGORA é o ITEM REAL a classificar (as fotos abaixo). Título: "{titulo}". '
        f'Classifique o padrão de estampa deste item. '
        f'TAMANHO da tartaruga: compare com a REF 7 (limite). Do tamanho dela, '
        f'maiores ou só um pouco menores (até ~6 lado a lado numa perna) = '
        f'tartaruga_grande. CLARAMENTE menores, mais ou menos metade do tamanho, '
        f'miúdas e numerosas (7 ou mais lado a lado numa perna, como a REF 8) = '
        f'tartaruga_pequena, mesmo que dê para ver cada uma. Tom sobre tom ou baixo '
        f'contraste: meça pelo contorno da tartaruga. Na dúvida → grande. '
        f'ATENÇÃO ao campo "fundo_padrao": olhe apenas o FUNDO (corpo do tecido), '
        f'ignorando as tartarugas, amassados, sombras e reflexos de luz. Compare '
        f'com REF 1 (gradiente real = multicolor) e REF 2 (azul ciano amassado = '
        f'uniforme, NÃO multicolor). Fundo preto+branco/cinza em pinceladas ou faixas '
        f'= "mesclado". Tartaruga em MOSAICO (azulejinhos) = tipo "outro". '
        f'Tartaruga com FLORES ou FOLHAS = tipo "outro" (tartaruga com flores), '
        f'exceto a estampa da REF 4: fundo marinho com hibiscos e tartarugas turquesa. '
        f'Tartaruguinhas de uma cor enfileiradas em losangos = tartaruga_pequena. '
        f'A justificativa deve descrever ESTE item, '
        f'NÃO as referências.'
    )
