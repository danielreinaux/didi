import type { Metadata } from "next";

// A page.tsx é client component (não pode exportar metadata) — o título fica neste layout.
export const metadata: Metadata = {
  title: "Perdidas",
  description: "Ofertas da lista que foram vendidas no Vinted antes de você arquivar ou comprar",
};

export default function PerdidasLayout({ children }: { children: React.ReactNode }) {
  return children;
}
