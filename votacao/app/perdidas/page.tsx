"use client";

// Aba "Perdidas": ofertas que estavam na lista e foram vendidas no Vinted antes de o cliente
// arquivar ou comprar (pedido do Daniel, 08/12/2026). Dados: votacao/public/perdidas.json
// (src/build/perdidas.py, montado a cada deploy junto com o items.json). O que o cliente já
// resolveu sai aqui, no navegador, pela mesma API da tela Ofertas e só com leitura: arquivadas
// (/api/archive), voto "não gostei"/"discordo" (/api/reactions) e o que ele mandou em
// Decisões › Comprei (/api/exemplos, pelo número do anúncio no link).
// Marca: seletor da página (As duas | Sundek | Ville), como em Ofertas.
import { useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { ExternalLink } from "lucide-react";
import { ListaPerdidas, Perdida } from "@/lib/types";
import { dia, diaHora, duracao, eur } from "@/lib/tempo";
import { LOJAS, LOJA_META, Loja, escolherLoja, lojaDaMarca } from "@/lib/marca";
import { SEGMENTED_ACTIVE, SEGMENTED_INACTIVE } from "@/lib/theme";

type MarcaFiltro = "todas" | Loja;
type Motivo = "comprada" | "arquivada" | "voto";

// Como em Ofertas: a marca escolhida vale enquanto o app está aberto; ao abrir de novo, as duas.
let marcaAberta: MarcaFiltro = "todas";
function lembrarMarca(m: MarcaFiltro) {
  marcaAberta = m;
}

const POR_PAGINA = 30;

interface Exemplo {
  tipo?: string;
  link?: string;
}

/** Ids que o cliente já resolveu, com o motivo (o primeiro que vale, nesta ordem). */
async function lerResolvidas(): Promise<{ motivos: Map<string, Motivo>; arquivadasOk: boolean }> {
  const ler = (url: string) =>
    fetch(url, { cache: "no-store" }).then((r) => {
      if (!r.ok) throw new Error("falha");
      return r.json();
    });
  const [arq, reac, ex] = await Promise.allSettled([ler("/api/archive"), ler("/api/reactions"), ler("/api/exemplos")]);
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
  return { motivos, arquivadasOk: arq.status === "fulfilled" };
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
  const [resolvidas, setResolvidas] = useState<{ motivos: Map<string, Motivo>; arquivadasOk: boolean } | null>(null);
  const [marca, setMarca] = useState<MarcaFiltro>(() => marcaAberta);
  const [limite, setLimite] = useState(POR_PAGINA);

  useEffect(() => {
    fetch(`/perdidas.json?t=${Date.now()}`, { cache: "no-store" })
      .then((r) => {
        if (!r.ok) throw new Error("falha");
        return r.json();
      })
      .then((d: ListaPerdidas) => setLista(d))
      .catch(() => setErro(true));
    lerResolvidas().then(setResolvidas);
  }, []);

  function mudarMarca(m: MarcaFiltro) {
    lembrarMarca(m);
    setMarca(m);
    setLimite(POR_PAGINA);
  }

  const carregando = !erro && (!lista || !resolvidas);
  const motivos = resolvidas?.motivos ?? new Map<string, Motivo>();
  const todas = lista?.itens ?? [];
  const daMarca = (p: Perdida) => marca === "todas" || lojaDaMarca(p.marca) === marca;

  // Perdidas = vendidas enquanto estavam na lista, menos o que o cliente já tinha resolvido.
  const perdidas = todas.filter((p) => !motivos.has(p.id));
  const nPorMarca: Record<MarcaFiltro, number> = { todas: perdidas.length, sundek: 0, ville: 0 };
  for (const p of perdidas) nPorMarca[lojaDaMarca(p.marca)]++;
  const visiveis = perdidas.filter(daMarca).sort((a, b) => b.vendido_em.localeCompare(a.vendido_em));

  // Fora da conta, na marca escolhida (transparência: o cliente vê por que não está tudo aqui).
  const fora: Record<Motivo, number> = { comprada: 0, arquivada: 0, voto: 0 };
  for (const p of todas) {
    const m = motivos.get(p.id);
    if (m && daMarca(p)) fora[m]++;
  }

  // Início da conta: o da marca escolhida (Sundek 21/10, Ville 05/11); com as duas, o mais antigo.
  // As datas vêm do config em UTC (a da Ville é meia-noite UTC, que no Brasil ainda é dia 04).
  const inicios = (marca === "todas" ? LOJAS : [marca])
    .map((l) => lista?.desde?.[LOJA_META[l].marca])
    .filter((d): d is string => !!d)
    .sort();
  const desde = dia(inicios[0], "UTC");

  const n = visiveis.length;
  const total = visiveis.reduce((s, p) => s + (p.preco_base ?? 0), 0);
  const metade = n ? mediana(visiveis.map((p) => p.minutos)) : 0;
  const rapidas = visiveis.filter((p) => p.minutos <= 30).length;
  const nomeMarca = marca === "todas" ? null : LOJA_META[marca].nome;

  const resumo = carregando || erro
    ? "Ofertas da sua lista que foram vendidas no Vinted antes de você arquivar ou comprar."
    : n === 0
      ? `Nenhuma oferta ${nomeMarca ? `da ${nomeMarca}` : "da lista"} foi vendida antes de você arquivar ou comprar${desde ? `, desde ${desde}` : ""}.`
      : `${n} ${n === 1 ? "oferta" : "ofertas"} ${nomeMarca ? `da ${nomeMarca}` : "da sua lista"} ${
          n === 1 ? "foi vendida" : "foram vendidas"
        } no Vinted antes de você arquivar ou comprar${desde ? `, desde ${desde}` : ""}.`;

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

          {/* Marca: as duas (padrão) ou só uma, como em Ofertas. */}
          <div role="group" aria-label="Marca das ofertas perdidas" className="mt-4 flex w-fit p-1 rounded-lg bg-sunken">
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
                {!resolvidas?.arquivadasOk && (
                  <p className="mb-4 text-sm rounded-lg px-4 py-3 bg-deal-soft text-[#7a4600]" role="status">
                    Não deu para conferir suas arquivadas agora: a lista pode trazer ofertas que você arquivou.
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
                  O horário de venda é quando o robô viu o anúncio vendido: a venda pode ter sido antes, inclusive à noite,
                  quando ele não roda. {textoFora ? `${textoFora} ` : ""}Comprou alguma destas? Mande o link em{" "}
                  {/* O formulário de exemplos (com "Comprei") fica na tela Decisões da Ville. */}
                  <Link
                    href="/decisoes?marca=ville#mandar-exemplos"
                    onClick={() => escolherLoja("ville")}
                    className="text-ink-2 underline underline-offset-2 hover:text-ink"
                  >
                    Decisões › Comprei
                  </Link>{" "}
                  e ela sai daqui.
                </p>

                {n === 0 ? (
                  <div className="py-20 text-center">
                    <p className="text-ink font-medium">Nenhuma oferta perdida{nomeMarca ? ` da ${nomeMarca}` : ""}.</p>
                    <p className="mt-1 text-sm text-ink-3">
                      Quando uma oferta da lista for vendida no Vinted antes de você arquivar, ela aparece aqui.
                    </p>
                  </div>
                ) : (
                  <>
                    <div className="mt-5 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                      {visiveis.slice(0, limite).map((p) => (
                        <CardPerdida key={p.id} p={p} />
                      ))}
                    </div>
                    {n > limite && (
                      <div className="flex justify-center mt-8">
                        <button
                          onClick={() => setLimite((l) => l + POR_PAGINA)}
                          className="h-10 px-5 rounded-lg text-sm bg-surface border border-line text-ink-2 hover:text-ink hover:border-line-strong transition-colors"
                        >
                          Mostrar mais <span className="num text-ink-3">({n - limite})</span>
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

function CardPerdida({ p }: { p: Perdida }) {
  // Os links de foto do Vinted expiram com o tempo: foto quebrada vira o aviso, não um ícone feio.
  const [semFoto, setSemFoto] = useState(!p.foto);
  const loja = lojaDaMarca(p.marca);
  const compravel = p.decisao === "compravel";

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
        <span className="absolute bottom-3 left-3 text-xs font-medium px-2 py-0.5 rounded-full bg-ink/80 text-white">
          Vendida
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
            quebravam nos cards estreitos. */}
        <dl className="mt-auto rounded-lg bg-canvas px-3 py-0.5 text-sm divide-y divide-line">
          <div className="flex items-baseline justify-between gap-3 py-1.5">
            <dt className="text-ink-3">Entrou no app</dt>
            <dd className="text-ink num whitespace-nowrap">{diaHora(p.entrou_em) ?? "—"}</dd>
          </div>
          <div className="flex items-baseline justify-between gap-3 py-1.5">
            <dt className="text-ink-3" title="Quando o robô viu o anúncio vendido">
              Vendida
            </dt>
            <dd className="text-ink num whitespace-nowrap">{diaHora(p.vendido_em) ?? "—"}</dd>
          </div>
          <div className="flex items-baseline justify-between gap-3 py-1.5">
            <dt className="text-ink-3">Ficou disponível</dt>
            <dd className="font-semibold text-ink num whitespace-nowrap">{duracao(p.minutos)}</dd>
          </div>
        </dl>

        <a
          href={p.url}
          target="_blank"
          rel="noreferrer"
          className="self-start inline-flex items-center gap-1.5 text-sm text-ink-2 hover:text-ink"
        >
          Ver o anúncio no Vinted
          <ExternalLink size={14} strokeWidth={1.75} aria-hidden />
        </a>
      </div>
    </article>
  );
}
