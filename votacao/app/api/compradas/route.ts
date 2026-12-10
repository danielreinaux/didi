import { Redis } from "@upstash/redis";
import { NextRequest, NextResponse } from "next/server";

const redis = Redis.fromEnv();

// Botão "Já comprei" da aba Perdidas (pedido do Daniel, 09/12/2026): oferta vendida que foi
// o próprio cliente quem comprou sai da conta das perdidas. Um Set no Redis com os ids (global,
// como o das arquivadas).
const CHAVE = "compradas";

// GET /api/compradas → string[] com os ids
export async function GET() {
  const ids = await redis.smembers(CHAVE);
  // O Upstash devolve id só de dígitos como number; a tela compara com string (ver /api/archive).
  return NextResponse.json((ids ?? []).map(String), { headers: { "Cache-Control": "no-store" } });
}

// POST /api/compradas  body: { id, comprada: boolean } — true marca, false desfaz.
export async function POST(req: NextRequest) {
  const body = await req.json().catch(() => null);
  const id = String(body?.id ?? "");
  // Id de anúncio do Vinted: só dígitos.
  if (!/^\d{1,20}$/.test(id)) return NextResponse.json({ error: "id inválido" }, { status: 400 });
  if (body?.comprada) await redis.sadd(CHAVE, id);
  else await redis.srem(CHAVE, id);
  return NextResponse.json({ ok: true });
}
