"""Filtro dos cartões da busca de Ralph Lauren (10/12/2026), antes de abrir o anúncio e sem IA.

O cartão da grade traz marca, tamanho, estado e preço; o título sai do slug da URL (minúsculo, sem
acento). Aqui só cai o óbvio: o que sobra é aberto e vai para a análise (semanas 2–3), que decide
tipo de peça, cor, estado e autenticidade pelas fotos.
"""
import re
import unicodedata

from ..config import GBP_EUR, RALPH

# --- exclusões pelo título (slug) ---
_USPA = re.compile(r"\bu ?s ?polo\b|\buspa\b|\bassn\b")          # U.S. Polo Assn., outra marca
_LAUREN = re.compile(r"\blauren ralph lauren\b|\blrl\b")          # linha feminina
_CHAPS = re.compile(r"\bchaps\b")                                 # linha licenciada, fora
# A busca já é de homem e de tamanho adulto; aqui só palavra forte ("baby"/"bebe" ficam de fora:
# "baby blue" / "bleu bebe" é o azul-bebê do quarter zip).
_INFANTIL = re.compile(r"\b(kids?|enfants?|ninos?|ninas?|bambin[oi]|bambina|boys?|girls?|junior|garcon|"
                       r"fille)\b|\b\d{1,2} ?(ans|anos|anys|anni|jahre|jaar|years?|yrs|meses|mois|months)\b")
_FEMININO = re.compile(r"\b(femme|femmes|mujer|mujeres|women|womens|woman|ladies|donna|damen|dames|"
                       r"feminin[oa]?|chica)\b")
_FALSO = re.compile(r"\b(replica|fake|imitacion|imitation|copia|no original|non original|pas original)\b")
# Malha fora das 4 peças (tricô de gola redonda/V, trança, lã, cardigã, colete, gola alta) — só
# quando o título não fala em zíper nem capuz (um "half zip en laine" segue).
# "pull", "jumper", "jersey", "sweater" sozinhos NÃO entram: podem ser quarter zip ou moletom sem
# a palavra no título (a análise separa pela foto).
_TRICO = re.compile(r"\b(col rond|ras d[eu] cou|round ?neck|crew ?neck|cuello redondo|girocollo|col v|"
                    r"v ?neck|cuello (de )?pico|knit|knitted|maille|tricot|punto|"
                    r"scollo v|torsade[e]?|cable ?knit|trenzad[oa]|laine|wool|lana|cachemire|cashmere|"
                    r"cachemir|merino|merinos|cardigan|gilet|chaleco|sleeveless|sans manches|sin mangas|"
                    r"dolcevita|col roule|turtleneck|cuello alto|mock ?neck)\b")
# --- tipo de peça provável pelo título (a IA confirma pelas fotos) ---
_QZ = re.compile(r"\b(quarter ?zip|1 ?4 ?zip|14 zip|half ?zip|halfzip|demi ?zip|zip ?neck|col zippe|"
                 r"media cremallera|mezza zip|meia zip|meio ziper|1 2 zip|cuello cremallera|"
                 r"col camionneur|camionneur|troyer)\b")
_ZIP = re.compile(r"\b(zip|zipped|zippe|zipper|cremallera|fermeture|full ?zip|ziper)\b")
_HOOD = re.compile(r"\b(hood|hoodie|hooded|capuche|capucha|sudadera|sweat|sweatshirt|moletom|felpa|"
                   r"kapuze|fleece)\b")
_TEE = re.compile(r"\b(t ?shirt|tshirt|tee|camiseta|maglietta)\b")


def _norm(txt: str) -> str:
    t = unicodedata.normalize("NFKD", txt or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _preco_eur(txt: str | None, site: str) -> float | None:
    s = str(txt or "").replace("\xa0", " ")
    if site == "uk":
        m = re.search(r"(\d[\d,]*(?:\.\d{1,2})?)", s)
        return round(float(m.group(1).replace(",", "")) * GBP_EUR, 2) if m else None
    m = re.search(r"(\d[\d.]*,\d{2}|\d+)", s)
    return float(m.group(1).replace(".", "").replace(",", ".")) if m else None


def tamanho_base(tam: str | None) -> str:
    """"M / UK 12-14" → "M"; "S" → "S"."""
    return (tam or "").split("/")[0].strip().upper()


def peca_provavel(titulo: str, busca: str) -> str:
    """tshirt | quarter_zip | zip | hoodie | indefinido, só pelo título."""
    t = _norm(titulo)
    if busca == "tshirt":
        return "tshirt"
    if _QZ.search(t):
        return "quarter_zip"
    if _ZIP.search(t):
        return "zip"
    if _HOOD.search(t):
        return "hoodie"
    return "indefinido"


def filtrar_cartao(card: dict, busca: str, site: str) -> tuple[bool, str]:
    """(passa, motivo). Motivo vazio quando passa."""
    t = _norm(card.get("titulo_slug"))
    marca = _norm(card.get("marca"))
    if "ralph lauren" not in marca or marca.startswith("lauren ralph"):
        return False, f"marca {card.get('marca')!r}"
    for rx, motivo in ((_USPA, "U.S. Polo Assn."), (_LAUREN, "Lauren Ralph Lauren (feminina)"),
                       (_CHAPS, "Chaps"), (_INFANTIL, "infantil"), (_FEMININO, "feminino"),
                       (_FALSO, "título diz réplica")):
        if rx.search(t):
            return False, motivo
    tam = tamanho_base(card.get("tamanho"))
    if tam not in RALPH["tamanhos_aceitos"]:
        return False, f"tamanho {card.get('tamanho')!r}"
    preco = _preco_eur(card.get("preco_txt"), site)
    teto_busca = RALPH["buscas"][busca]["preco_max_eur"]
    if preco is not None and preco > teto_busca + 0.5:   # +0,5: arredondamento da libra
        return False, f"preço €{preco:.2f} acima de €{teto_busca}"
    if busca == "malha" and _TRICO.search(t) and not (_QZ.search(t) or _ZIP.search(t) or _HOOD.search(t)):
        return False, "tricô fora das 4 peças"
    return True, ""
