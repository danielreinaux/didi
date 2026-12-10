import type { AtributosVille, Conservacao } from "@/lib/marca";

export type Decisao = "compravel" | "medio";

export interface Item {
  id: string;
  marca: string; // "sundek" | "vilebrequin"
  url: string;
  titulo: string;
  tamanho: string;
  estado: string;
  preco: string;
  preco_total: string;
  fotos: string[];
  cor_ia: string;
  tier_ia: string;
  decisao: Decisao;
  score: number;
  teto?: number;
  destaques: string[];
  flags?: string[]; // avisos (ex: verificar_autenticidade, rever_fotos, mancha) — Ville; rótulos em lib/marca.ts
  ville?: AtributosVille; // ficha da Ville (padrão, cor e faixa, cordão, fecho, autenticidade, etiqueta da marca)
  conservacao?: Conservacao; // Ville: onde está a mancha (completa o aviso "mancha")
  por_que?: string;
  evidencias?: { listra?: string; bolso?: string; elastico?: string };
  negociacao?: { modo?: "fechar" | "negociar"; oferta?: number; msg?: string };
  // Preço em partes: o card mostra o base (a oferta é sobre ele) + taxa + frete.
  preco_base?: number | null;
  taxa?: number | null;
  frete?: number | null;
  // Quando entrou na lista (selo NOVO) e quando foi publicado no Vinted ("no ar há X").
  primeiro_visto?: string | null;
  publicado_em?: string | null;
  // Um dos 3 shorts favoritos do cliente (urgente = anúncio até €20). Ver src/classify/premiado.py.
  premiado?: Premiado | null;
  // Anúncio do vinted.co.uk (src/sources/vinted_uk.py): preços acima em euro, convertidos; o do
  // anúncio, em libra, vem em preco_original. Ausente = vinted.es.
  site?: string;
  preco_original?: string | null;
  cambio?: number;
}

export interface Premiado {
  modelo: 1 | 2 | 3;
  nome: string | null;
  urgente: boolean;
}

// votacao/public/descartados.json — o que a IA cortou nos últimos dias (aba Descartados).
export interface Descartado {
  id: string;
  marca?: string; // "sundek" | "vilebrequin" (ausente nos arquivos antigos = Sundek)
  url: string;
  titulo: string;
  tamanho: string;
  estado: string;
  preco_base: number | null;
  taxa: number | null;
  frete: number | null;
  fotos: string[];
  primeiro_visto: string | null;
  publicado_em: string | null;
  status: string;
  score: number;
  grupo: GrupoDescarte;
  obvio: boolean;
  motivos: string[];
  cor: string;
  listras: string[];
  elastico: boolean | null;
  padrao?: string; // Ville: tartaruga_grande, liso…
}

export type GrupoDescarte =
  | "nao_e_short"
  | "tamanho"
  | "autenticidade"
  | "estampa"
  | "cor"
  | "detalhe"
  | "elastico"
  | "preco"
  | "outro";

export interface ListaDescartados {
  gerado_em: string;
  horas: number;
  marcas?: string[]; // marcas que entraram nesta montagem (sem a Ville = ela ainda não rodou)
  itens: Descartado[];
}

// votacao/public/perdidas.json — ofertas que estavam na lista e foram vendidas no Vinted (aba
// Perdidas; src/build/perdidas.py). Vem sem filtro: o app tira as arquivadas, as com voto
// "não gostei"/"discordo", as marcadas com "Já comprei" e as que o cliente mandou em
// Decisões › Comprei.
export interface Perdida {
  id: string;
  marca: string; // "sundek" | "vilebrequin"
  url: string;
  titulo: string;
  tamanho?: string;
  foto?: string;
  decisao: Decisao; // a de quando estava na lista
  score?: number;
  preco_base?: number | null; // em euro (no Vinted UK, convertido; o do anúncio vem em preco_original)
  teto?: number | null;
  site?: string; // "uk" = vinted.co.uk
  preco_original?: string | null;
  premiado?: boolean;
  publicado_em?: string; // quando foi publicada no Vinted (pelo "há X min" da página; aproximada)
  visto_em?: string; // quando o radar viu o anúncio pela 1ª vez
  entrou_em: string; // quando entrou na lista do app
  email_em?: string; // quando saiu o e-mail do aviso (o 1º, se houve reaviso); sem = não saiu
  vendido_em: string; // quando o robô viu o anúncio vendido
  minutos: number; // da entrada no app à venda
}

export interface ListaPerdidas {
  gerado_em: string;
  desde: Record<string, string>; // por marca ("sundek" | "vilebrequin"): de quando a conta começa
  email_desde?: Record<string, string>; // por marca: desde quando há e-mail (antes, perdida sem e-mail é normal)
  itens: Perdida[];
}

// votacao/public/status.json — escrito a cada montagem da lista.
export interface StatusLista {
  gerado_em: string;
  total: number;
  compraveis: number;
  barganhas: number;
  marcas?: string[]; // marcas que entraram no items.json desta montagem
}

export type Reaction = "gostei" | "nao_gostei" | "discordo";

import type { LucideIcon } from "lucide-react";
import { ThumbsUp, ThumbsDown, TriangleAlert } from "lucide-react";

// Ícones vetoriais (lucide) no lugar dos emojis — escaláveis, temáveis e consistentes.
export const REACTIONS: {
  key: Reaction;
  label: string;
  icon: LucideIcon;
  base: string;
  selected: string;
}[] = [
  {
    key: "gostei",
    label: "Gostei",
    icon: ThumbsUp,
    base: "bg-surface text-ink-2 border border-line hover:border-buy hover:text-buy",
    selected: "bg-buy text-white border border-buy",
  },
  {
    key: "nao_gostei",
    label: "Não gostei",
    icon: ThumbsDown,
    base: "bg-surface text-ink-2 border border-line hover:border-deal hover:text-deal",
    selected: "bg-deal text-white border border-deal",
  },
  {
    key: "discordo",
    label: "Discordo",
    icon: TriangleAlert,
    base: "bg-surface text-ink-2 border border-line hover:border-ink hover:text-ink",
    selected: "bg-ink text-white border border-ink",
  },
];

export const REACTION_LABELS: Record<Reaction, string> = {
  gostei: "Gostei",
  nao_gostei: "Não gostei",
  discordo: "Discordo",
};
