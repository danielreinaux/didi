"use client";

// Aba "Perdidas": ofertas que estavam na lista e foram vendidas no Vinted antes de o cliente
// arquivar ou comprar (pedido do Daniel, 08/12/2026). Dados: votacao/public/perdidas.json
// (src/build/perdidas.py, montado a cada deploy junto com o items.json). O que o cliente já
// resolveu sai aqui, no navegador, pela mesma API da tela Ofertas: arquivadas (/api/archive),
// voto "não gostei"/"discordo" (/api/reactions), o que ele marcou com "Já comprei" no card
// (/api/compradas, 09/12/2026) e o que ele mandou em Decisões › Comprei (/api/exemplos, pelo
// número do anúncio no link).
// Hora do e-mail em cada card (09/12/2026, "bom que a gente até pega as divergências"): em
// laranja quando o aviso saiu mais de FOLGA_EMAIL_MIN antes ou depois de a oferta entrar no app,
// depois da venda, ou não saiu; o filtro "Só divergência no e-mail" mostra só essas.
// Hora de publicação no Vinted (09/12/2026, "pra vermos as diferenças"): primeira linha do card, e
// cada passo seguinte mostra quanto tempo depois dela aconteceu (+X).
// Marca: seletor da página (As duas | Sundek | Ville), como em Ofertas.
// Só desde o ajuste do radar (09/12/2026, Daniel: "tire as mais antigonas" e depois "coloca desde que
// ajustamos… a partir do dia 08"): as que ENTRARAM no app a partir de DESDE_AJUSTE, o dia da
// repaginada da pipeline (3fe5934: rodada a cada ~1,7 min, começo às 05:30). Pela entrada, não pela
// venda: cortando pela venda aparecia uma que entrou em 07/12 e vendeu em 08/12 (Daniel: "pq 07/12
// rolou?"). O resumo, o filtro e o "fora da conta" valem para o mesmo período; o perdidas.json
// continua com o histórico inteiro.
// Filtros de data e de nota (10/12/2026, Daniel: "coloque filtro de nota e de data"): o período é
// pela entrada no app (de/até, no fuso do Brasil; o padrão continua DESDE_AJUSTE) e a nota é a
// mínima do card. Valem para tudo: contagem das marcas, resumo, divergência e "fora da conta".
import { type ReactNode, useEffect, useState } from "react";
import Image from "next/image";
import { Check, ExternalLink } from "lucide-react";
import { ListaPerdidas, Perdida } from "@/lib/types";
import { dia, diaHora, duracao, eur } from "@/lib/tempo";
import { LOJAS, LOJA_META, Loja, lojaDaMarca } from "@/lib/marca";
import { SEGMENTED_ACTIVE, SEGMENTED_INACTIVE } from "@/lib/theme";

type MarcaFiltro = "todas" | Loja;
type Motivo = "comprada" | "arquivada" | "voto";

// Como em Ofertas: a marca escolhida vale enquanto o app está aberto; ao abrir de novo, as duas.
let marcaAberta: MarcaFiltro = "todas";
function lembrarMarca(m: MarcaFiltro) {
  marcaAberta = m;
}

// Os filtros de data e nota também valem enquanto o app está aberto; ao abrir de novo, o padrão.
interface Filtros {
  de: string; // "AAAA-MM-DD" (entrada no app a partir deste dia) ou "" (desde o começo)
  ate: string; // "AAAA-MM-DD" (até este dia, inclusive) ou "" (até hoje)
  notaMin: number; // 0 = qualquer nota
}

const POR_PAGINA = 30;
// Padrão do filtro de data: o dia da repaginada da pipeline (3fe5934).
const DESDE_AJUSTE = "2026-12-08";
const PADRAO: Filtros = { de: DESDE_AJUSTE, ate: "", notaMin: 0 };
const NOTAS = [0, 50, 60, 70, 80, 90];
const FUSO_BR = "-03:00"; // Brasil, sem horário de verão desde 2019
let filtrosAbertos: Filtros = PADRAO;
function lembrarFiltros(f: Filtros) {
  filtrosAbertos = f;
}
/** "2026-12-08" → "08/12" */
const diaCurto = (d: string) => `${d.slice(8, 10)}/${d.slice(5, 7)}`;
/** Dia (no Brasil) de um horário ISO, no formato do campo de data: "2026-10-21". */
const diaBR = (iso: string) => new Date(iso).toLocaleDateString("en-CA", { timeZone: "America/Sao_Paulo" });
// Diferença entre o e-mail e a entrada no app que já é divergência. O normal: no Sundek o e-mail
// sai ~2 min antes (o job sundek avisa e o deploy publica depois); na Ville, até ~5 min antes ou
// depois (ela entra no app no deploy seguinte ao job dela).
const FOLGA_EMAIL_MIN = 10;
// O radar viu o anúncio e a oferta só entrou no app mais de tantos minutos depois (reanálise, regra
// nova, IA sem saldo): o card mostra também a hora em que o radar viu.
const ENTRADA_TARDE_MIN = 20;

interface Exemplo {
  tipo?: string;
  link?: string;
}

interface Resolvidas {
  motivos: Map<string, Motivo>; // arquivadas, votos e Decisões › Comprei (só leitura aqui)
  compradas: Set<string>; // "Já comprei" (o card marca e desfaz)
  conferiu: boolean; // arquivadas e compradas carregaram
}

/** O que o cliente já resolveu, com o motivo (o primeiro que vale, nesta ordem). */
async function lerResolvidas(): Promise<Resolvidas> {
  const ler = (url: string) =>
    fetch(url, { cache: "no-store" }).then((r) => {
      if (!r.ok) throw new Error("falha");
      return r.json();
    });
  const [arq, reac, ex, comp] = await Promise.allSettled([
    ler("/api/archive"),
    ler("/api/reactions"),
    ler("/api/exemplos"),
    ler("/api/compradas"),
  ]);
  const motivos = new Map<string, Motivo>();
  const marcar = (id: string, m: Motivo) => {
    if (!motivos.has(id)) motivos.set(id, m);
  };
  // Decisões › Comprei: o link do Vinted traz o número do anúncio (/items/123…).
  if (ex.status === "fulfilled" && Array.isArray(ex.value)) {
    for (const e of ex.value as Exemplo[]) {
      if (e?.tipo !== "comprei") continue;
      for (const m of String(e.link ?? "").matchAll(/\/items\/(\d+)/g)) marcar(m[1], "comprada");
    }
  }
  if (arq.status === "fulfilled" && Array.isArray(arq.value)) {
    for (const id of arq.value as unknown[]) marcar(String(id), "arquivada");
  }
  if (reac.status === "fulfilled" && reac.value && typeof reac.value === "object") {
    for (const [id, v] of Object.entries(reac.value as Record<string, { reaction?: string } | null>)) {
      if (v?.reaction === "nao_gostei" || v?.reaction === "discordo") marcar(id, "voto");
    }
  }
  const compradas = new Set<string>(
    comp.status === "fulfilled" && Array.isArray(comp.value) ? (comp.value as unknown[]).map(String) : []
  );
  return { motivos, compradas, conferiu: arq.status === "fulfilled" && comp.status === "fulfilled" };
}

/** A linha "E-mail" do card. */
interface InfoEmail {
  em: string | null; // hora do e-mail (null = não saiu)
  nota: string | null;
  divergente: boolean;
}

function infoEmail(p: Perdida, emailDesde: Record<string, string> | undefined): InfoEmail {
  const entrou = Date.parse(p.entrou_em);
  if (!p.email_em) {
    // Antes de a marca ter e-mail (a Ville só teve a partir de 13/11/2026), não sair é o normal.
    const desde = emailDesde?.[p.marca];
    if (desde && entrou < Date.parse(desde)) {
      return { em: null, nota: `${LOJA_META[lojaDaMarca(p.marca)].nome} sem e-mail até ${dia(desde)}`, divergente: false };
    }
    return { em: null, nota: null, divergente: true };
  }
  const email = Date.parse(p.email_em);
  if (email > Date.parse(p.vendido_em)) return { em: p.email_em, nota: "depois da venda", divergente: true };
  const min = (email - entrou) / 60000;
  if (min < -FOLGA_EMAIL_MIN) return { em: p.email_em, nota: `${duracao(-min)} antes de entrar no app`, divergente: true };
  if (min > FOLGA_EMAIL_MIN) return { em: p.email_em, nota: `${duracao(min)} depois de entrar no app`, divergente: true };
  return { em: p.email_em, nota: null, divergente: false };
}

function mediana(xs: number[]): number {
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

const euros = (v: number) => `€${Math.round(v).toLocaleString("pt-BR")}`;

export default function Perdidas() {
  const [lista, setLista] = useState<ListaPerdidas | null>(null);
  const [erro, setErro] = useState(false);
  const [resolvidas, setResolvidas] = useState<Resolvidas | null>(null);
  // "Já comprei": começa com o que veio da API e muda com os cliques desta visita.
  const [compradas, setCompradas] = useState<Set<string>>(() => new Set());
  // Marcadas nesta visita continuam na tela (com "Desfazer") até a página ser aberta de novo.
  const [fixas, setFixas] = useState<Set<string>>(() => new Set());
  const [marca, setMarca] = useState<MarcaFiltro>(() => marcaAberta);
  const [soDivergentes, setSoDivergentes] = useState(false);
  const [limite, setLimite] = useState(POR_PAGINA);
  const [filtros, setFiltros] = useState<Filtros>(() => filtrosAbertos);

  useEffect(() => {
    fetch(`/perdidas.json?t=${Date.now()}`, { cache: "no-store" })
      .then((r) => {
        if (!r.ok) throw new Error("falha");
        return r.json();
      })
      .then((d: ListaPerdidas) => setLista(d))
      .catch(() => setErro(true));
    lerResolvidas().then((r) => {
      setResolvidas(r);
      setCompradas(r.compradas);
    });
  }, []);

  function mudarMarca(m: MarcaFiltro) {
    lembrarMarca(m);
    setMarca(m);
    setLimite(POR_PAGINA);
  }

  function mudarFiltros(mudou: Partial<Filtros>) {
    const f = { ...filtros, ...mudou };
    lembrarFiltros(f);
    setFiltros(f);
    setLimite(POR_PAGINA);
  }

  /** "Já comprei" (comprada = true) ou "Desfazer" (false). Só muda a tela se o servidor gravou. */
  async function marcarComprada(id: string, comprada: boolean): Promise<boolean> {
    try {
      const r = await fetch("/api/compradas", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, comprada }),
      });
      if (!r.ok) return false;
    } catch {
      return false;
    }
    setCompradas((s) => {
      const n = new Set(s);
      if (comprada) n.add(id);
      else n.delete(id);
      return n;
    });
    setFixas((s) => new Set(s).add(id));
    return true;
  }

  const carregando = !erro && (!lista || !resolvidas);
  const motivos = resolvidas?.motivos ?? new Map<string, Motivo>();
  const motivoDe = (id: string): Motivo | undefined => (compradas.has(id) ? "comprada" : motivos.get(id));
  // Período (entrada no app, de/até no fuso do Brasil) e nota mínima.
  const { de, ate, notaMin } = filtros;
  const inicio = de ? Date.parse(`${de}T00:00:00${FUSO_BR}`) : -Infinity;
  const fim = ate ? Date.parse(`${ate}T23:59:59.999${FUSO_BR}`) : Infinity;
  const noFiltro = (p: Perdida) => {
    const t = Date.parse(p.entrou_em);
    return t >= inicio && t <= fim && (notaMin === 0 || (p.score ?? -1) >= notaMin);
  };
  const filtrado = de !== PADRAO.de || ate !== PADRAO.ate || notaMin !== PADRAO.notaMin;
  const todas = (lista?.itens ?? []).filter(noFiltro);
  const emailDe = new Map(todas.map((p) => [p.id, infoEmail(p, lista?.email_desde)]));
  const daMarca = (p: Perdida) => marca === "todas" || lojaDaMarca(p.marca) === marca;
  const divergente = (p: Perdida) => !!emailDe.get(p.id)?.divergente;

  // Perdidas = vendidas enquanto estavam na lista, menos o que o cliente já tinha resolvido.
  const perdidas = todas.filter((p) => !motivoDe(p.id));
  const nPorMarca: Record<MarcaFiltro, number> = { todas: perdidas.length, sundek: 0, ville: 0 };
  for (const p of perdidas) nPorMarca[lojaDaMarca(p.marca)]++;
  const daVez = perdidas.filter(daMarca);
  const nDivergentes = daVez.filter(divergente).length;
  // Na tela: as perdidas da marca (só as com divergência no e-mail, se o filtro estiver ligado) e as
  // marcadas nesta visita, que ficam com "Desfazer".
  const grade = todas
    .filter((p) => daMarca(p) && (!motivoDe(p.id) || fixas.has(p.id)) && (!soDivergentes || divergente(p)))
    .sort((a, b) => b.vendido_em.localeCompare(a.vendido_em));

  // Fora da conta, na marca escolhida (transparência: o cliente vê por que não está tudo aqui).
  const fora: Record<Motivo, number> = { comprada: 0, arquivada: 0, voto: 0 };
  for (const p of todas) {
    const m = motivoDe(p.id);
    if (m && daMarca(p)) fora[m]++;
  }

  // Período do resumo: "desde 08/12", "entre 01/11 e 30/11", "em 05/12", "até 30/11"; sem data
  // nenhuma, desde a primeira perdida do arquivo.
  const primeira = (lista?.itens ?? []).reduce<string | null>((m, p) => (!m || p.entrou_em < m ? p.entrou_em : m), null);
  const primeiroDia = primeira ? diaBR(primeira) : undefined;
  const periodo =
    de && ate
      ? de === ate
        ? `em ${diaCurto(de)}`
        : `entre ${diaCurto(de)} e ${diaCurto(ate)}`
      : de
        ? `desde ${diaCurto(de)}`
        : ate
          ? `até ${diaCurto(ate)}`
          : `desde ${primeiroDia ? diaCurto(primeiroDia) : "o começo"}`;
  const comNota = notaMin > 0 ? ` com nota ${notaMin} ou mais` : "";

  const n = daVez.length;
  const total = daVez.reduce((s, p) => s + (p.preco_base ?? 0), 0);
  const metade = n ? mediana(daVez.map((p) => p.minutos)) : 0;
  const rapidas = daVez.filter((p) => p.minutos <= 30).length;
  const nomeMarca = marca === "todas" ? null : LOJA_META[marca].nome;
  // "com nota 70 ou mais que entraram na sua lista desde 08/12" / "da Ville que entrou no app desde 08/12"
  const deQuem = (uma: boolean) =>
    `${nomeMarca ? `da ${nomeMarca}` : ""}${comNota} que ${uma ? "entrou" : "entraram"} ${
      nomeMarca ? "no app" : "na sua lista"
    } ${periodo}`.trim();

  const resumo = carregando || erro
    ? "Ofertas da sua lista que foram vendidas no Vinted antes de você arquivar ou comprar."
    : n === 0
      ? `Nenhuma oferta ${deQuem(true)} foi vendida antes de você arquivar ou comprar.`
      : `${n} ${n === 1 ? "oferta" : "ofertas"} ${deQuem(n === 1)} ${
          n === 1 ? "foi vendida" : "foram vendidas"
        } no Vinted antes de você arquivar ou comprar.`;

  const partesFora = [
    fora.arquivada ? `${fora.arquivada} que você arquivou` : null,
    fora.comprada ? `${fora.comprada} que você comprou` : null,
    fora.voto ? `${fora.voto} com seu voto “não gostei” ou “discordo”` : null,
  ].filter(Boolean) as string[];
  const textoFora = partesFora.length
    ? `Fora da conta: ${partesFora.length > 1 ? `${partesFora.slice(0, -1).join(", ")} e ${partesFora.at(-1)}` : partesFora[0]}.`
    : null;

  return (
    <div className="h-full overflow-y-auto">
      <div className="app-wrap pt-6 lg:pt-10 pb-12">
        <div className="max-w-[1180px]">
          <h1 className="text-[32px] lg:text-[40px] font-bold leading-none text-ink">Perdidas</h1>
          <p className="mt-2 text-[15px] text-ink-2 max-w-[64ch]">{resumo}</p>

          <div className="mt-4 flex flex-wrap items-center gap-3">
            {/* Marca: as duas (padrão) ou só uma, como em Ofertas. */}
            <div role="group" aria-label="Marca das ofertas perdidas" className="flex w-fit p-1 rounded-lg bg-sunken">
              {(["todas", ...LOJAS] as MarcaFiltro[]).map((m) => {
                const on = marca === m;
                return (
                  <button
                    key={m}
                    type="button"
                    onClick={() => mudarMarca(m)}
                    aria-pressed={on}
                    translate="no"
                    className={`h-8 px-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium transition-colors ${
                      on ? SEGMENTED_ACTIVE : SEGMENTED_INACTIVE
                    }`}
                  >
                    {m === "todas" ? "As duas" : LOJA_META[m].nome}
                    {!carregando && !erro && <span className="num text-xs text-ink-3">{nPorMarca[m]}</span>}
                  </button>
                );
              })}
            </div>

            {/* Período pela entrada no app (padrão: desde o ajuste do radar, 08/12) e nota mínima. */}
            {/* No celular: o rótulo numa linha e as duas datas lado a lado, dividindo a largura. */}
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5 w-full sm:w-auto text-sm text-ink-2">
              <span className="w-full sm:w-auto">Entrou no app</span>
              <div className="flex items-center gap-2 w-full sm:w-auto">
                <input
                  type="date"
                  aria-label="Entrou no app a partir de"
                  value={de}
                  min={primeiroDia}
                  max={ate || undefined}
                  onChange={(e) => mudarFiltros({ de: e.target.value })}
                  className="h-9 px-2 flex-1 min-w-0 sm:flex-none rounded-lg bg-surface border border-line text-sm text-ink num"
                />
                <span>até</span>
                <input
                  type="date"
                  aria-label="Entrou no app até"
                  value={ate}
                  min={de || primeiroDia}
                  onChange={(e) => mudarFiltros({ ate: e.target.value })}
                  className="h-9 px-2 flex-1 min-w-0 sm:flex-none rounded-lg bg-surface border border-line text-sm text-ink num"
                />
              </div>
            </div>
            <label className="flex items-center gap-2 text-sm text-ink-2">
              Nota
              <select
                value={notaMin}
                onChange={(e) => mudarFiltros({ notaMin: Number(e.target.value) })}
                className="h-9 pl-3 pr-8 rounded-lg bg-surface border border-line text-sm text-ink appearance-none bg-[url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2212%22 height=%2212%22 viewBox=%220 0 24 24%22 fill=%22none%22 stroke=%22%234b5462%22 stroke-width=%222.5%22><path d=%22m6 9 6 6 6-6%22/></svg>')] bg-no-repeat bg-[right_0.7rem_center]"
              >
                {NOTAS.map((v) => (
                  <option key={v} value={v}>
                    {v === 0 ? "Qualquer nota" : `${v} ou mais`}
                  </option>
                ))}
              </select>
            </label>
            {filtrado && (
              <button
                type="button"
                onClick={() => mudarFiltros(PADRAO)}
                className="h-9 px-2 text-sm text-ink-2 hover:text-ink underline underline-offset-2"
              >
                Limpar filtros
              </button>
            )}

            {/* Só as com o e-mail fora do normal (pedido do Daniel: "pega as divergências"). */}
            {!carregando && !erro && (nDivergentes > 0 || soDivergentes) && (
              <button
                type="button"
                onClick={() => {
                  setSoDivergentes((v) => !v);
                  setLimite(POR_PAGINA);
                }}
                aria-pressed={soDivergentes}
                className={`h-10 px-3 inline-flex items-center gap-2 rounded-lg border text-sm font-medium transition-colors ${
                  soDivergentes
                    ? "bg-deal-soft border-deal text-[#7a4600]"
                    : "bg-surface border-line text-ink-2 hover:text-ink hover:border-line-strong"
                }`}
              >
                Só divergência no e-mail
                <span className="num text-xs">{nDivergentes}</span>
              </button>
            )}
          </div>

          <main className="mt-5">
            {erro ? (
              <div className="py-24 text-center" role="alert">
                <p className="text-ink font-medium">A lista de ofertas perdidas não carregou.</p>
                <p className="mt-1 text-sm text-ink-3">Confira a conexão e recarregue a página.</p>
              </div>
            ) : carregando ? (
              <div className="flex flex-col items-center gap-3 py-24 text-sm text-ink-3" role="status">
                <span className="w-6 h-6 rounded-full border-2 border-line border-t-ink animate-spin" aria-hidden />
                Carregando ofertas perdidas…
              </div>
            ) : (
              <>
                {!resolvidas?.conferiu && (
                  <p className="mb-4 text-sm rounded-lg px-4 py-3 bg-deal-soft text-[#7a4600]" role="status">
                    Não deu para conferir agora o que você arquivou ou marcou como comprado: a lista pode trazer
                    ofertas que você já resolveu.
                  </p>
                )}

                {n > 0 && (
                  <dl className="grid grid-cols-2 md:grid-cols-4 bg-surface border border-line rounded-xl overflow-hidden">
                    <Resumo v={String(n)} l="Ofertas perdidas" />
                    <Resumo v={euros(total)} l="Preço somado" />
                    <Resumo v={duracao(metade)} l="Metade vendida em até" />
                    <Resumo v={`${rapidas} (${Math.round((100 * rapidas) / n)}%)`} l="Vendidas em até 30 min" />
                  </dl>
                )}

                <p className="mt-3 text-[13px] leading-relaxed text-ink-3 max-w-[80ch]">
                  A hora de publicação no Vinted vem do “há X min” que a página mostrava quando o robô abriu o anúncio (com
                  “há 2 horas”, pode errar até 1 h), e o “+” de cada passo conta a partir dela. O horário de venda é quando o
                  robô viu o anúncio vendido: a venda pode ter sido antes, inclusive à noite, quando ele não roda. O e-mail fica
                  em laranja quando saiu mais de {FOLGA_EMAIL_MIN} min antes ou depois de a
                  oferta entrar no app, saiu depois da venda ou não saiu. {textoFora ? `${textoFora} ` : ""}Comprou alguma
                  destas? Toque em “Já comprei” no card e ela sai da conta.
                </p>

                {grade.length === 0 ? (
                  <div className="py-20 text-center">
                    {soDivergentes ? (
                      <p className="text-ink font-medium">
                        Nenhuma oferta perdida{nomeMarca ? ` da ${nomeMarca}` : ""} com divergência no e-mail.
                      </p>
                    ) : filtrado ? (
                      <>
                        <p className="text-ink font-medium">
                          Nenhuma oferta perdida{nomeMarca ? ` da ${nomeMarca}` : ""} com esses filtros.
                        </p>
                        <p className="mt-1 text-sm text-ink-3">Mude o período ou a nota acima.</p>
                      </>
                    ) : (
                      <>
                        <p className="text-ink font-medium">Nenhuma oferta perdida{nomeMarca ? ` da ${nomeMarca}` : ""}.</p>
                        <p className="mt-1 text-sm text-ink-3">
                          Quando uma oferta da lista for vendida no Vinted antes de você arquivar, ela aparece aqui.
                        </p>
                      </>
                    )}
                  </div>
                ) : (
                  <>
                    <div className="mt-5 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                      {grade.slice(0, limite).map((p) => (
                        <CardPerdida
                          key={p.id}
                          p={p}
                          email={emailDe.get(p.id) ?? infoEmail(p, lista?.email_desde)}
                          comprada={compradas.has(p.id)}
                          onMarcar={(v) => marcarComprada(p.id, v)}
                        />
                      ))}
                    </div>
                    {grade.length > limite && (
                      <div className="flex justify-center mt-8">
                        <button
                          onClick={() => setLimite((l) => l + POR_PAGINA)}
                          className="h-10 px-5 rounded-lg text-sm bg-surface border border-line text-ink-2 hover:text-ink hover:border-line-strong transition-colors"
                        >
                          Mostrar mais <span className="num text-ink-3">({grade.length - limite})</span>
                        </button>
                      </div>
                    )}
                  </>
                )}
              </>
            )}
          </main>
        </div>
      </div>
    </div>
  );
}

// Uma célula da faixa de resumo (mesmo desenho do resumo do Histórico).
function Resumo({ v, l }: { v: string; l: string }) {
  return (
    <div className="px-4 py-3.5 -ml-px -mt-px border-l border-t border-line">
      <dt className="text-xs text-ink-3">{l}</dt>
      <dd className="mt-0.5 font-display num text-xl font-semibold text-ink">{v}</dd>
    </div>
  );
}

/** Uma linha da linha do tempo do card: rótulo à esquerda, valor à direita. */
function Passo({ rotulo, titulo, children }: { rotulo: string; titulo?: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5">
      <dt className="text-ink-3 shrink-0" title={titulo}>
        {rotulo}
      </dt>
      <dd className="text-right">{children}</dd>
    </div>
  );
}

/** "+25 min": quanto tempo depois da publicação no Vinted (nada se falta uma das horas). */
function Depois({ de, ate }: { de?: string | null; ate?: string | null }) {
  if (!de || !ate) return null;
  const min = (Date.parse(ate) - Date.parse(de)) / 60000;
  if (Number.isNaN(min) || min < 0) return null;
  return (
    <span className="mr-2 text-xs text-ink-3 num whitespace-nowrap" title="Depois da publicação no Vinted">
      +{min < 0.5 ? "0 min" : duracao(min)}
    </span>
  );
}

function CardPerdida({
  p,
  email,
  comprada,
  onMarcar,
}: {
  p: Perdida;
  email: InfoEmail;
  comprada: boolean;
  onMarcar: (comprada: boolean) => Promise<boolean>;
}) {
  // Os links de foto do Vinted expiram com o tempo: foto quebrada vira o aviso, não um ícone feio.
  const [semFoto, setSemFoto] = useState(!p.foto);
  const [salvando, setSalvando] = useState(false);
  const [falhou, setFalhou] = useState(false);
  const loja = lojaDaMarca(p.marca);
  const compravel = p.decisao === "compravel";
  const entrouTarde =
    !!p.visto_em && Date.parse(p.entrou_em) - Date.parse(p.visto_em) > ENTRADA_TARDE_MIN * 60000;

  async function marcar(v: boolean) {
    setSalvando(true);
    setFalhou(false);
    const ok = await onMarcar(v);
    setSalvando(false);
    if (!ok) setFalhou(true);
  }

  return (
    <article
      aria-label={`Perdida: ${p.titulo || "sem título"}`}
      className="bg-surface rounded-xl border border-line overflow-hidden flex flex-col"
    >
      <div className="relative w-full aspect-[4/3] bg-sunken select-none">
        {!semFoto && p.foto ? (
          <Image
            src={p.foto}
            alt={p.titulo}
            fill
            sizes="(max-width: 768px) 100vw, (max-width: 1280px) 50vw, 33vw"
            className="object-cover"
            unoptimized
            onError={() => setSemFoto(true)}
          />
        ) : (
          <div className="flex items-center justify-center h-full text-ink-3 text-sm">Foto indisponível</div>
        )}
        {/* O veredito de quando estava na lista, pendurado como nas Ofertas */}
        <div className="absolute top-3 left-0 pointer-events-none">
          <span className={`tag ${compravel ? "tag-buy" : "tag-deal"} text-sm shadow-[0_2px_6px_rgba(27,36,51,0.18)]`}>
            {compravel ? "Comprável" : "Barganha"}
            {p.score != null && <span className="font-display num text-base leading-none">{p.score}</span>}
          </span>
        </div>
        <span
          className={`absolute bottom-3 left-3 text-xs font-medium px-2 py-0.5 rounded-full text-white ${
            comprada ? "bg-buy" : "bg-ink/80"
          }`}
        >
          {comprada ? "Você comprou" : "Vendida"}
        </span>
      </div>

      <div className="p-4 flex flex-col gap-3 flex-1 min-w-0">
        <div className="flex flex-col gap-1.5">
          <div className="flex items-center gap-2 text-xs text-ink-3 flex-wrap">
            <span className="px-1.5 py-0.5 rounded bg-sunken text-ink-2 font-medium" translate="no">
              {LOJA_META[loja].nomeCompleto}
            </span>
            {p.site === "uk" && (
              <span className="px-1.5 py-0.5 rounded border border-line text-ink-2 font-medium" translate="no">
                Vinted UK
              </span>
            )}
            {p.premiado && <span className="px-1.5 py-0.5 rounded bg-gold-soft text-gold font-medium">Premiado</span>}
            {p.tamanho && <span>Tamanho {p.tamanho}</span>}
          </div>
          <a
            href={p.url}
            target="_blank"
            rel="noreferrer"
            className="text-[15px] font-medium text-ink leading-snug line-clamp-2 hover:underline underline-offset-2"
          >
            {p.titulo || "(sem título)"}
          </a>
        </div>

        <div className="flex items-end gap-x-3 gap-y-1 flex-wrap">
          <p className="font-display num text-[28px] font-bold leading-none text-ink">
            {p.preco_base != null ? `€${eur(p.preco_base)}` : "?"}
          </p>
          {p.teto ? (
            <p className="text-xs text-ink-3 num pb-0.5" title="Até quanto valia pagar, pelas suas regras">
              Valia até €{eur(p.teto)}
            </p>
          ) : null}
          {p.site === "uk" && p.preco_original ? (
            <p className="w-full text-xs text-ink-3 num">No Vinted UK: {p.preco_original}</p>
          ) : null}
        </div>

        {/* Linha do tempo em linhas (rótulo à esquerda, valor à direita): em colunas, data e hora
            quebravam nos cards estreitos. O "+X" de cada passo conta da publicação no Vinted. */}
        <dl className="mt-auto rounded-lg bg-canvas px-3 py-0.5 text-sm divide-y divide-line">
          <Passo rotulo="Publicada no Vinted" titulo="Pelo “há X min” que o Vinted mostrava quando o robô abriu o anúncio">
            <span className={`num whitespace-nowrap ${p.publicado_em ? "text-ink" : "text-ink-3"}`}>
              {diaHora(p.publicado_em) ?? "—"}
            </span>
          </Passo>
          {entrouTarde && (
            <Passo rotulo="Radar viu" titulo="Quando o radar viu o anúncio pela primeira vez">
              <Depois de={p.publicado_em} ate={p.visto_em} />
              <span className="text-ink num whitespace-nowrap">{diaHora(p.visto_em)}</span>
            </Passo>
          )}
          <Passo rotulo="Entrou no app">
            <Depois de={p.publicado_em} ate={p.entrou_em} />
            <span className="text-ink num whitespace-nowrap">{diaHora(p.entrou_em) ?? "—"}</span>
          </Passo>
          <Passo rotulo="E-mail" titulo="Quando saiu o e-mail com o aviso desta oferta">
            {email.em && <Depois de={p.publicado_em} ate={email.em} />}
            <span
                className={`num whitespace-nowrap ${
                  email.divergente ? "text-[#7a4600] font-medium" : email.em ? "text-ink" : "text-ink-3"
                }`}
              >
                {email.em ? diaHora(email.em) ?? "—" : "não enviado"}
              </span>
              {email.nota && (
                <span className={`block text-xs ${email.divergente ? "text-[#7a4600]" : "text-ink-3"}`}>{email.nota}</span>
              )}
          </Passo>
          <Passo rotulo="Vendida" titulo="Quando o robô viu o anúncio vendido">
            <Depois de={p.publicado_em} ate={p.vendido_em} />
            <span className="text-ink num whitespace-nowrap">{diaHora(p.vendido_em) ?? "—"}</span>
          </Passo>
          <Passo rotulo="Ficou no app" titulo="Da entrada no app à venda">
            <span className="font-semibold text-ink num whitespace-nowrap">{duracao(p.minutos)}</span>
          </Passo>
        </dl>

        <div className="flex items-center justify-between gap-x-3 gap-y-2 flex-wrap">
          <a
            href={p.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 text-sm text-ink-2 hover:text-ink"
          >
            Ver o anúncio no Vinted
            <ExternalLink size={14} strokeWidth={1.75} aria-hidden />
          </a>
          {comprada ? (
            <span className="inline-flex items-center gap-1 text-sm">
              <span role="status" className="inline-flex items-center gap-1 font-medium text-buy">
                <Check size={15} strokeWidth={2.25} aria-hidden />
                Marcada como sua
              </span>
              <button
                type="button"
                onClick={() => marcar(false)}
                disabled={salvando}
                className="h-9 px-2 text-ink-2 underline underline-offset-2 hover:text-ink disabled:opacity-60"
              >
                {salvando ? "Desfazendo…" : "Desfazer"}
              </button>
            </span>
          ) : (
            <button
              type="button"
              onClick={() => marcar(true)}
              disabled={salvando}
              className="h-9 px-3 rounded-lg border border-line bg-surface text-sm font-medium text-ink-2 hover:text-ink hover:border-line-strong disabled:opacity-60 transition-colors"
            >
              {salvando ? "Salvando…" : "Já comprei"}
            </button>
          )}
        </div>
        {falhou && (
          <p role="alert" className="-mt-1 text-xs text-[#7a4600]">
            Não salvou. Confira a conexão e tente de novo.
          </p>
        )}
      </div>
    </article>
  );
}
