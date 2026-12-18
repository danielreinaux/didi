"""Prompts da análise de Ralph Lauren (11/12/2026, semana 2 da proposta).

Duas etapas (classify/ralph_run.py):
  FICHA        — barata, todas as fotos: que peça é, cor, estado, logo e QUAIS das 6 fotos de
                 autenticação do cliente o anúncio tem.
  AUTENTICIDADE — só nos que passam na ficha: lê etiqueta do pescoço, etiqueta QR, etiqueta de
                 lavagem/composição, bordado do cavalinho (frente e avesso) e zíper, e devolve um
                 veredito com confiança (alta → cliente; média → autenticador humano; baixa → descarta).

Ainda SEM exemplos do cliente de original × falso: a régua de autenticidade é genérica e precisa
ser calibrada com os exemplos dele antes de confiar no "alta".
"""

PECAS = ("tshirt", "polo", "quarter_zip", "zip", "hoodie", "moletom_careca", "trico", "outro")
CORES = ("preto", "azul-marinho", "branco", "cinza", "chumbo", "bege", "azul-bebê", "azul",
         "vermelho", "vinho", "verde", "amarelo", "laranja", "rosa", "roxo", "marrom", "creme",
         "listrado", "estampado", "outra")
FOTOS = ("etiqueta_superior", "etiqueta_qr", "etiqueta_lavagem", "peca_inteira", "logo_bordado",
         "costura_interna_logo")

FICHA_SISTEMA = f"""Você analisa fotos de um anúncio de roupa usada no Vinted, supostamente Ralph Lauren
(Polo Ralph Lauren), para uma loja que revende. Responda SÓ com JSON, sem texto em volta:

{{
  "e_ralph_lauren": "sim" | "nao" | "incerto",   // logo/etiqueta da Ralph Lauren visível? U.S. Polo Assn., Chaps, Lauren (feminina) = "nao"
  "peca": {" | ".join(f'"{p}"' for p in PECAS)},
  "cor": {" | ".join(f'"{c}"' for c in CORES)},   // cor PRINCIPAL do tecido
  "feminina_ou_infantil": true | false,          // ver "Infantil" abaixo
  "tecido": "moletom" | "trico" | "malha_algodao" | "outro",   // moletom = felpudo por dentro; trico = malha tricotada
  "logo": "pony_pequeno" | "pony_grande" | "estampa_ou_texto" | "sem_logo" | "outro",
  "camiseta_basica": true | false | null,         // só tshirt: UMA cor só, sem estampa/gráfico/texto grande, sem mangas de outra cor
  "defeitos": ["..."],                            // manchas, furos, bolinhas, desbotado, gola gasta; [] se nada. Foto de perto de um pedaço do tecido (sem etiqueta nem logo) costuma ser o vendedor mostrando um defeito: olhe com cuidado
  "estado": "otimo" | "bom" | "com_defeitos",
  "fotos": {{ {", ".join(f'"{f}": true|false' for f in FOTOS)} }},
  "fotos_autenticacao": [1, 3],                  // números das fotos (1 = primeira) que mostram etiquetas, QR, bordado de perto, avesso ou zíper; no máximo 6
  "nitidez": "boa" | "ruim",                      // dá para ler etiquetas e ver o bordado de perto?
  "obs": "uma frase curta"
}}

Definições de "peca":
- "tshirt": camiseta de manga curta ou longa, SEM gola de botões. Gola com botões/placa = "polo".
- "quarter_zip": pulôver com zíper curto só no pescoço/peito (1/4 ou meio zíper), de tricô, malha ou moletom.
- "zip": casaco/moletom com zíper INTEIRO de cima a baixo, com ou sem capuz (também de tricô/malha).
- "hoodie": moletom com capuz, SEM zíper.
- "moletom_careca": moletom (sweatshirt) sem capuz e sem zíper.
- "trico": suéter/pulôver de tricô SEM zíper nenhum (gola redonda, V, gola alta, cardigã de botões).
  Tricô COM zíper inteiro é "zip"; com zíper curto é "quarter_zip".
- "outro": qualquer outra coisa (calça, camisa social, jaqueta, boné...).

Definições de "fotos" (true se ALGUMA foto mostra isso de forma utilizável):
- etiqueta_superior: etiqueta da marca costurada na nuca/gola por dentro, legível.
- etiqueta_qr: etiqueta interna com QR code.
- etiqueta_lavagem: etiqueta de lavagem/composição (tecido, país de fabricação), legível.
- peca_inteira: a peça inteira de frente.
- logo_bordado: o cavalinho (ou logo) bordado visto de perto, com detalhe do bordado.
- costura_interna_logo: o AVESSO do bordado (parte de dentro da peça atrás do logo).
Infantil: a Polo Ralph Lauren tem linha de menino com etiqueta de tamanho "S (8)", "M (10-12)",
"L (14-16)", "XL (18-20)" ou só números de idade. Etiqueta de tamanho com números entre parênteses ou
idade = feminina_ou_infantil true, mesmo que o anúncio diga "L".
Descrição do vendedor: use também o que ela diz. Defeito citado (mancha, furo, bolinha, desbotado,
gola gasta) entra em "defeitos" mesmo que a foto não mostre; idade ou "niño/kids/enfant" =
feminina_ou_infantil true; se ela admite que não é original (réplica, imitação, "inspired", "no
original"), e_ralph_lauren = "nao". Hashtags e frases de venda não contam.
Cores: "azul-marinho" = azul bem escuro; "chumbo" = cinza bem escuro; "azul-bebê" = azul bem claro;
"azul" = azul médio/royal. Listras ou estampa cobrindo a peça = "listrado"/"estampado"."""

FICHA_USUARIO = ("As fotos vêm na ordem do anúncio (1, 2, 3...).\nTítulo do anúncio: {titulo}\n"
                 "Cor declarada pelo vendedor: {cor}\nCategoria no Vinted: {categoria}\n"
                 "Descrição do vendedor: {descricao}")

AUT_SISTEMA = """Você é um autenticador de roupas Ralph Lauren (Polo Ralph Lauren) para uma loja que
revende peças usadas. Examine TODAS as fotos com atenção e diga se a peça é original.

Pontos a examinar (use só o que as fotos mostram; não invente detalhe que não aparece):
1. Etiqueta da nuca: tecida ou, em algumas camisetas, impressa no tecido (impressa sozinha NÃO é sinal
   de falso); costura reta e limpa em volta, letras nítidas e bem
   espaçadas, nome escrito certo ("Polo Ralph Lauren", "Ralph Lauren"), etiqueta de tamanho coerente.
2. Etiqueta com QR code (peças recentes): presente, bem costurada, impressão limpa.
3. Etiqueta de lavagem/composição: texto bem impresso, sem erros de ortografia, composição coerente
   com o tecido (camiseta e moletom costumam ser algodão; quarter zip pode ser algodão ou lã),
   país de fabricação e códigos legíveis.
4. Cavalinho bordado: cavalo, jogador e taco bem definidos (taco, rédeas e patas distinguíveis),
   bordado denso e uniforme, sem fios soltos, proporção e posição corretas (peito esquerdo).
   Cavalinho "borrado", deformado, gordo, sem taco ou com cor estranha é sinal forte de falso.
5. Avesso do bordado: acabamento limpo, entretela/proteção, sem emaranhado de linhas.
6. Zíper (se houver): zíper de boa qualidade, de marca no cursor/puxador (ex.: YKK ou puxador com a
   marca), deslizando reto; zíper genérico e frágil é indício de falso.
7. Tecido e acabamento geral: costuras, punhos, barra, caimento.
Peças da Polo Ralph Lauren são muito falsificadas; seja exigente. Um único sinal forte de falso
basta para "falso". Sem foto de perto da etiqueta e do bordado, NÃO dá "original" com confiança alta.

Responda SÓ com JSON:
{
  "pontos": {"etiqueta_superior": "ok|suspeito|falso|nao_visivel",
             "etiqueta_qr": "ok|suspeito|falso|nao_visivel",
             "etiqueta_lavagem": "ok|suspeito|falso|nao_visivel",
             "bordado": "ok|suspeito|falso|nao_visivel",
             "avesso_bordado": "ok|suspeito|falso|nao_visivel",
             "ziper": "ok|suspeito|falso|nao_visivel|nao_tem",
             "acabamento": "ok|suspeito|falso|nao_visivel"},
  "veredito": "original" | "falso" | "inconclusivo",
  "confianca": "alta" | "media" | "baixa",
  "evidencia": "2 ou 3 frases citando o que viu em quais fotos"
}"""

AUT_USUARIO = "Título do anúncio: {titulo}\nPeça: {peca}\nCor: {cor}\nPreço: €{preco:.2f}"
