"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import VotingCard from "@/components/VotingCard";
import { Item, Reaction, StatusLista } from "@/lib/types";
import { instante } from "@/lib/tempo";
import { LOJAS, LOJA_META, Loja, escolherLoja, lojaDaMarca, useLoja } from "@/lib/marca";
import { SEGMENTED_ACTIVE, SEGMENTED_INACTIVE } from "@/lib/theme";
import { Archive, ArrowLeft } from "lucide-react";

type Filtro = "todos" | "compravel" | "medio" | "nao_votados";
type Ordem = "recentes" | "melhores";
// Marca na lista principal: as duas juntas (padrão) ou só uma. Pedido do cliente em 29/11/2026:
// "o padrão continua tudo junto, mas eu poderia ver só um ou só outro".
type MarcaFiltro = "todas" | Loja;

// A marca escolhida vale enquanto o app está aberto (ir a outra tela e voltar mantém). Ao abrir
// o app de novo, volta para as duas, para nenhuma oferta passar despercebida.
let marcaAberta: MarcaFiltro = "todas";
function lembrarMarca(m: MarcaFiltro) {
  marcaAberta = m;
}

// De quanto em quanto tempo a página confere se a lista mudou (o robô roda a cada ~5 min).
const CHECAR_MS = 60_000;

// A lista principal mostra Sundek e Ville juntas (12/11/2026); o card diz de qual marca é, e um
// seletor da página (04/12/2026) deixa ver só uma. A visão "Arquivadas" continua por marca, com o
// seletor Sundek | Ville dela (o do AppShell some nesta tela).

export default function Home() {
  const [items, setItems] = useState<Item[]>([]);
  const [reacoes, setReacoes] = useState<Record<string, Reaction>>({});
  const [obs, setObs] = useState<Record<string, string>>({});
  const [filtro, setFiltro] = useState<Filtro>("todos");
  const [marca, setMarca] = useState<MarcaFiltro>(() => marcaAberta);
  const loja = useLoja();
  // Ids arquivados (global, vindos do Redis) e se estamos na visão de arquivados.
  const [arquivados, setArquivados] = useState<Set<string>>(new Set());
  const [verArquivados, setVerArquivados] = useState(false);
  // Enquanto o items.json não resolve, mostramos o loading (antes ficava "vazio").
  const [carregando, setCarregando] = useState(true);
  // Falha ao carregar as ofertas — distingue "deu erro" de "lista vazia".
  const [erroCarregar, setErroCarregar] = useState(false);
  // Atualização automática: horário da lista publicada + relógio pros "há X min".
  const statusRef = useRef<string | null>(null);
  const [agora, setAgora] = useState(() => Date.now());
  // Ids que chegaram na última atualização automática (aviso "N novas ofertas").
  const [chegaram, setChegaram] = useState<string[]>([]);
  const idsAtuais = useRef<Set<string>>(new Set());
  // Ordem dos cards (fica salva no aparelho).
  const [ordem, setOrdem] = useState<Ordem>("recentes");
  // Link do e-mail (?id=…): rola até o card e destaca; aviso se o anúncio já saiu.
  const [destaqueId, setDestaqueId] = useState<string | null>(null);
  const [avisoLink, setAvisoLink] = useState<string | null>(null);
  const linkTratado = useRef(false);
  const linkId = useRef<string | null>(null);
  const mainRef = useRef<HTMLDivElement>(null);
  const headerRef = useRef<HTMLDivElement>(null);

  // Faz o fetch das ofertas. Os setState ficam em callbacks async (não disparam no corpo do effect).
  // `?t=` fura o cache do navegador/CDN; `silencioso` = atualização automática (sem spinner).
  const carregarItens = useCallback((silencioso = false) => {
    fetch(`/items.json?t=${Date.now()}`, { cache: "no-store" })
      .then((r) => {
        if (!r.ok) throw new Error("falha");
        return r.json();
      })
      .then((lista: Item[]) => {
        const novos = lista.map((i) => i.id).filter((id) => !idsAtuais.current.has(id));
        if (silencioso && idsAtuais.current.size > 0 && novos.length > 0) {
          setChegaram((prev) => Array.from(new Set([...prev, ...novos])));
        }
        idsAtuais.current = new Set(lista.map((i) => i.id));
        setItems(lista);
        // Link do e-mail (?id=…): na 1ª carga, leva até o card ou avisa que já saiu.
        const id = linkId.current;
        if (!silencioso && id && !linkTratado.current) {
          linkTratado.current = true;
          const alvo = lista.find((i) => i.id === id);
          if (alvo) {
            // Deixa o seletor na marca do anúncio: se ele estiver arquivado, a visão de
            // arquivadas (que é por marca) abre já na marca certa.
            escolherLoja(lojaDaMarca(alvo.marca));
            setFiltro("todos");
            lembrarMarca("todas");
            setMarca("todas");
            setDestaqueId(id);
          } else {
            setAvisoLink("Esse anúncio já saiu da lista (vendido, apagado ou não passa mais nos critérios).");
          }
        }
      })
      .catch(() => {
        if (!silencioso) setErroCarregar(true);
      })
      .finally(() => setCarregando(false));
  }, []);

  // Confere o status.json (pequeno); se a lista foi refeita desde a última vez, recarrega.
  const checarAtualizacao = useCallback(() => {
    fetch(`/status.json?t=${Date.now()}`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((st: StatusLista | null) => {
        if (!st?.gerado_em) return;
        const anterior = statusRef.current;
        statusRef.current = st.gerado_em;
        if (anterior && anterior !== st.gerado_em) {
          carregarItens(true);
          fetch("/api/archive")
            .then((r) => r.json())
            .then((ids: string[]) => setArquivados(new Set(ids)))
            .catch(() => {});
        }
      })
      .catch(() => {})
      .finally(() => setAgora(Date.now())); // relógio dos "há X min" / selo NOVO
  }, [carregarItens]);

  // Reaproveitado pelo botão "Recarregar": reseta os estados e refaz o fetch.
  function recarregar() {
    setCarregando(true);
    setErroCarregar(false);
    carregarItens();
  }

  useEffect(() => {
    linkId.current = new URLSearchParams(window.location.search).get("id");
    carregarItens();
    checarAtualizacao();
    const timer = setInterval(checarAtualizacao, CHECAR_MS);
    // Voltou pro app (trocou de aba / desbloqueou o celular): confere na hora.
    const aoVoltar = () => {
      if (document.visibilityState === "visible") checarAtualizacao();
    };
    document.addEventListener("visibilitychange", aoVoltar);
    // Ordem salva no aparelho (aplicada fora do corpo do effect: lint react-hooks).
    const aplicarOrdem = setTimeout(() => {
      try {
        const salva = localStorage.getItem("didi:ordem");
        if (salva === "recentes" || salva === "melhores") setOrdem(salva);
      } catch {}
    }, 0);
    return () => {
      clearInterval(timer);
      clearTimeout(aplicarOrdem);
      document.removeEventListener("visibilitychange", aoVoltar);
    };
  }, [carregarItens, checarAtualizacao]);

  function mudarMarca(m: MarcaFiltro) {
    lembrarMarca(m);
    setMarca(m);
  }

  function mudarOrdem(o: Ordem) {
    setOrdem(o);
    try {
      localStorage.setItem("didi:ordem", o);
    } catch {}
  }

  useEffect(() => {
    fetch("/api/archive")
      .then((r) => r.json())
      .then((ids: string[]) => {
        setArquivados(new Set(ids));
        // Short do link do e-mail está arquivado → abre a visão de arquivados pra ele aparecer.
        if (linkId.current && ids.includes(linkId.current)) setVerArquivados(true);
      })
      .catch(() => {});
  }, []);

  function onArquivar(id: string, arquivar: boolean) {
    setArquivados((prev) => {
      const next = new Set(prev);
      if (arquivar) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  useEffect(() => {
    fetch("/api/reactions")
      .then((r) => r.json())
      .then((data: Record<string, { reaction?: Reaction; observacao?: string }>) => {
        const rc: Record<string, Reaction> = {};
        const ob: Record<string, string> = {};
        for (const [id, v] of Object.entries(data || {})) {
          if (v?.reaction) rc[id] = v.reaction;
          if (v?.observacao) ob[id] = v.observacao;
        }
        setReacoes(rc);
        setObs(ob);
      })
      .catch(() => {});
  }, []);

  function onReacao(id: string, r: Reaction | null) {
    setReacoes((prev) => {
      const next = { ...prev };
      if (r === null) delete next[id];
      else next[id] = r;
      return next;
    });
  }

  // Lista principal: as duas marcas juntas. Arquivadas: só a marca escolhida no seletor da
  // própria visão (a loja "ville" no front corresponde à marca "vilebrequin" no items.json).
  const nomeLoja = LOJA_META[loja].nome;
  const naoArquivados = items.filter((i) => !arquivados.has(i.id));
  const nArqPorLoja: Record<Loja, number> = { sundek: 0, ville: 0 };
  for (const i of items) if (arquivados.has(i.id)) nArqPorLoja[lojaDaMarca(i.marca)]++;
  // Badge do botão "Arquivadas": todas, das duas marcas.
  const nArquivados = nArqPorLoja.sundek + nArqPorLoja.ville;

  // Número do menu lateral = ofertas não arquivadas (mesmo número da tela base).
  const nNaoArquivados = naoArquivados.length;
  useEffect(() => {
    if (carregando) return;
    window.dispatchEvent(new CustomEvent("didi:ofertas", { detail: { n: nNaoArquivados } }));
  }, [nNaoArquivados, carregando]);

  const itensLoja = verArquivados
    ? items.filter((i) => arquivados.has(i.id) && lojaDaMarca(i.marca) === loja)
    : naoArquivados.filter((i) => marca === "todas" || lojaDaMarca(i.marca) === marca);

  const compraveis = itensLoja.filter((i) => i.decisao === "compravel").length;
  const barganhas = itensLoja.filter((i) => i.decisao === "medio").length;
  const votados = itensLoja.filter((i) => reacoes[i.id]).length;

  const passaFiltro = (i: Item) => {
    if (filtro === "compravel") return i.decisao === "compravel";
    if (filtro === "medio") return i.decisao === "medio";
    if (filtro === "nao_votados") return !reacoes[i.id];
    return true;
  };
  const filtrados = itensLoja.filter(passaFiltro);

  // Número de cada opção do seletor de marca = quantos cards ela mostra com o filtro de baixo
  // (com "Compráveis" ligado, conta só os compráveis de cada marca).
  const nPorMarca: Record<MarcaFiltro, number> = { todas: 0, sundek: 0, ville: 0 };
  for (const i of naoArquivados) {
    if (!passaFiltro(i)) continue;
    nPorMarca.todas++;
    nPorMarca[lojaDaMarca(i.marca)]++;
  }
  // "Mais recentes": publicação no Vinted (senão, entrada na lista). "Melhores": a ordem do
  // items.json (comprável primeiro, depois a nota).
  if (ordem === "recentes") {
    filtrados.sort(
      (a, b) => instante(b.publicado_em, b.primeiro_visto) - instante(a.publicado_em, a.primeiro_visto)
    );
  }
  // Short premiado (um dos 3 favoritos do cliente) fica sempre no topo; o urgente antes.
  const pesoPremiado = (i: Item) => (i.premiado?.urgente ? 0 : i.premiado ? 1 : 2);
  filtrados.sort((a, b) => pesoPremiado(a) - pesoPremiado(b));

  useEffect(() => {
    if (!destaqueId) return;
    // Rola o container até o card, descontando o cabeçalho fixo (senão o topo do card fica atrás dele).
    const raf = requestAnimationFrame(() => {
      const el = document.getElementById(`item-${destaqueId}`);
      const box = mainRef.current;
      if (!el || !box) return;
      const topo = el.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
      box.scrollTo({ top: topo - (headerRef.current?.offsetHeight ?? 0) - 12, behavior: "smooth" });
    });
    const t = setTimeout(() => setDestaqueId(null), 8000);
    return () => {
      cancelAnimationFrame(raf);
      clearTimeout(t);
    };
  }, [destaqueId]);

  // Aviso "chegaram N ofertas novas": as que continuam na lista, das duas marcas.
  const idsNaLista = new Set(items.map((i) => i.id));
  const chegaramNaLista = chegaram.filter((id) => idsNaLista.has(id));

  function verChegaram() {
    mudarOrdem("recentes");
    setFiltro("todos");
    mudarMarca("todas");
    setVerArquivados(false);
    setChegaram([]);
    mainRef.current?.scrollTo({ top: 0, behavior: "smooth" });
  }

  const FILTROS: { f: Filtro; label: string; n: number }[] = [
    { f: "todos", label: "Todas", n: itensLoja.length },
    { f: "compravel", label: "Compráveis", n: compraveis },
    { f: "medio", label: "Barganhas", n: barganhas },
    { f: "nao_votados", label: "Para avaliar", n: itensLoja.length - votados },
  ];

  // Frase de resumo no topo (o que importa: quanto tem pra comprar agora).
  const nomeMarca = marca === "todas" ? null : LOJA_META[marca].nome;
  const resumo = verArquivados
    ? itensLoja.length === 0
      ? `Nada arquivado da ${nomeLoja}.`
      : `${itensLoja.length} ${itensLoja.length === 1 ? "anúncio arquivado" : "anúncios arquivados"} da ${nomeLoja}. Desarquive para trazer de volta à lista.`
    : itensLoja.length === 0
      ? `Nenhuma oferta${nomeMarca ? ` da ${nomeMarca}` : ""} à venda agora. Quando o robô achar uma, ela aparece aqui.`
      : `${compraveis} ${compraveis === 1 ? "comprável" : "compráveis"} e ${barganhas} ${
          barganhas === 1 ? "barganha" : "barganhas"
        } ${nomeMarca ? `da ${nomeMarca} à venda agora` : "à venda agora, somando Sundek e Ville"}. Você avaliou ${votados} de ${
          itensLoja.length
        }.`;

  return (
    <div ref={mainRef} className="h-full overflow-y-auto">
      <div className="app-wrap pt-6 lg:pt-10 pb-12">
        <div className="max-w-[1180px]">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <h1 className="text-[32px] lg:text-[40px] font-bold leading-none text-ink">
                {verArquivados ? "Arquivadas" : "Ofertas"}
              </h1>
              <p className="mt-2 text-[15px] text-ink-2 max-w-[60ch]">{resumo}</p>
            </div>
            <button
              onClick={() => {
                // Abre as arquivadas na marca que está sendo vista (com "As duas", fica a última escolhida lá).
                if (!verArquivados && marca !== "todas") escolherLoja(marca);
                setVerArquivados((v) => !v);
              }}
              aria-pressed={verArquivados}
              aria-label={verArquivados ? "Voltar às ofertas" : `Arquivadas (${nArquivados})`}
              className="flex-none h-9 px-2.5 sm:px-3 inline-flex items-center gap-2 rounded-lg text-sm bg-surface border border-line text-ink-2 hover:text-ink hover:border-line-strong transition-colors"
            >
              {verArquivados ? <ArrowLeft size={16} aria-hidden /> : <Archive size={16} aria-hidden />}
              <span className="hidden sm:inline">{verArquivados ? "Voltar às ofertas" : "Arquivadas"}</span>
              {!verArquivados && nArquivados > 0 && (
                <span className="num text-xs px-1.5 rounded bg-sunken text-ink-2">{nArquivados}</span>
              )}
            </button>
          </div>

          {/* Arquivadas: por marca, com o seletor aqui mesmo (a lista principal junta as duas). */}
          {verArquivados && (
            <div role="group" aria-label="Marca das arquivadas" className="mt-4 flex w-fit p-1 rounded-lg bg-sunken">
              {LOJAS.map((l) => {
                const on = loja === l;
                return (
                  <button
                    key={l}
                    type="button"
                    onClick={() => escolherLoja(l)}
                    aria-pressed={on}
                    translate="no"
                    className={`h-8 px-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium transition-colors ${
                      on ? SEGMENTED_ACTIVE : SEGMENTED_INACTIVE
                    }`}
                  >
                    {LOJA_META[l].nome}
                    <span className="num text-xs text-ink-3">{nArqPorLoja[l]}</span>
                  </button>
                );
              })}
            </div>
          )}

          {/* Lista principal: as duas marcas (padrão) ou só uma. */}
          {!verArquivados && (
            <div role="group" aria-label="Marca das ofertas" className="mt-4 flex w-fit p-1 rounded-lg bg-sunken">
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
                    <span className="num text-xs text-ink-3">{nPorMarca[m]}</span>
                  </button>
                );
              })}
            </div>
          )}

          {/* Filtros: fixos no topo ao rolar (o deep link desconta a altura deles). */}
          <div
            ref={headerRef}
            className="sticky top-0 z-20 -mx-4 px-4 sm:mx-0 sm:px-0 py-3 mt-1 bg-canvas/95 backdrop-blur-sm flex items-center gap-2"
          >
            <div className="flex-1 min-w-0 flex gap-1.5 overflow-x-auto [scrollbar-width:none]" role="group" aria-label="Filtrar ofertas">
              {FILTROS.map(({ f, label, n }) => (
                <button
                  key={f}
                  onClick={() => setFiltro(f)}
                  aria-pressed={filtro === f}
                  className={`h-9 px-3 flex-none inline-flex items-center gap-1.5 rounded-full text-sm transition-colors ${
                    filtro === f ? "bg-ink text-white" : "bg-surface border border-line text-ink-2 hover:text-ink hover:border-line-strong"
                  }`}
                >
                  {label}
                  <span className={`num text-xs ${filtro === f ? "text-white/70" : "text-ink-3"}`}>{n}</span>
                </button>
              ))}
            </div>
            <label className="flex-none flex items-center gap-2 text-sm text-ink-2">
              <span className="sr-only lg:not-sr-only">Ordenar por</span>
              <select
                value={ordem}
                onChange={(e) => mudarOrdem(e.target.value as Ordem)}
                className="h-9 pl-3 pr-8 rounded-lg bg-surface border border-line text-sm text-ink appearance-none bg-[url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2212%22 height=%2212%22 viewBox=%220 0 24 24%22 fill=%22none%22 stroke=%22%234b5462%22 stroke-width=%222.5%22><path d=%22m6 9 6 6 6-6%22/></svg>')] bg-no-repeat bg-[right_0.7rem_center]"
              >
                <option value="recentes">Recentes</option>
                <option value="melhores">Melhor nota</option>
              </select>
            </label>
          </div>

          {chegaramNaLista.length > 0 && (
            <button
              onClick={verChegaram}
              className="mt-2 w-full flex items-center justify-between gap-3 text-sm rounded-lg px-4 py-3 bg-info text-white hover:bg-[#244bb4] transition-colors"
            >
              <span className="font-medium">
                {chegaramNaLista.length === 1 ? "Chegou 1 oferta nova" : `Chegaram ${chegaramNaLista.length} ofertas novas`}
              </span>
              <span className="text-white/85">Mostrar</span>
            </button>
          )}
          {avisoLink && (
            <p className="mt-2 text-sm rounded-lg px-4 py-3 bg-deal-soft text-[#7a4600] flex items-center gap-3" role="status">
              {avisoLink}
              <button onClick={() => setAvisoLink(null)} className="ml-auto font-medium underline underline-offset-2">
                Entendi
              </button>
            </p>
          )}

          <main className="mt-4">
            {carregando ? (
              <div className="flex flex-col items-center gap-3 py-24 text-sm text-ink-3" role="status">
                <span className="w-6 h-6 rounded-full border-2 border-line border-t-ink animate-spin" aria-hidden />
                Carregando ofertas…
              </div>
            ) : erroCarregar ? (
              <div className="flex flex-col items-center gap-3 py-24 text-sm text-ink-2" role="alert">
                A lista de ofertas não carregou. Confira a conexão e tente de novo.
                <button onClick={recarregar} className="h-9 px-4 rounded-lg text-sm font-semibold bg-ink text-white">
                  Tentar de novo
                </button>
              </div>
            ) : filtrados.length === 0 ? (
              <div className="py-20 text-center">
                <p className="text-ink font-medium">
                  {verArquivados ? `Nada arquivado da ${nomeLoja}.` : filtro === "nao_votados" ? "Tudo avaliado." : "Nenhuma oferta neste filtro."}
                </p>
                <p className="mt-1 text-sm text-ink-3">
                  {verArquivados
                    ? "Os anúncios que você arquivar aparecem aqui."
                    : "Quando o robô achar um anúncio que passa nas regras, ele aparece aqui."}
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {filtrados.map((item) => (
                  <VotingCard
                    key={item.id}
                    item={item}
                    reacaoInicial={reacoes[item.id]}
                    obsInicial={obs[item.id]}
                    onReacao={onReacao}
                    arquivado={verArquivados}
                    onArquivar={onArquivar}
                    agora={agora}
                    destaque={destaqueId === item.id}
                  />
                ))}
              </div>
            )}
          </main>
        </div>
      </div>
    </div>
  );
}
