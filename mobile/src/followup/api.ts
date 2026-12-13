import * as Crypto from "expo-crypto";

import { API_URL } from "@/config";
import { gatewayRequest } from "@/api/client";

import { ApiError } from "./http";

export { ApiError, sameScope, scopes } from "./http";
export const newKey = () => Crypto.randomUUID();

/**
 * Запрос экранов сопровождения через общий транспорт приложения: Bearer, X-Role/X-Clinic-Id/X-Branch-Id
 * выбранного контекста и одно обновление пары при 401 добавляет src/api/client.ts.
 * Пути — относительно /api/v1, как в прежнем клиенте.
 */
export async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  if (!path.startsWith("/") || path.startsWith("//") || path.includes("..")) throw new ApiError(422, "invalid_path");
  const signal = new AbortController();
  const timeout = setTimeout(() => signal.abort(), 60000);
  let response: Response;
  try {
    response = await gatewayRequest("/api/v1" + path, { ...init, signal: signal.signal });
  } catch {
    // Нет сети, таймаут или шлюз не ответил: статус операции неизвестен, клиент спросит его у МИС.
    throw new ApiError(0, "network");
  } finally {
    clearTimeout(timeout);
  }
  if (!response.ok) {
    const trouble = (await response.json().catch(() => null))?.error;
    throw new ApiError(response.status, trouble?.code || "request_failed", trouble?.alternatives);
  }
  return response;
}

export type Environment = { demo: boolean; live: string[]; today: string };

/** Режим МИС шлюза: fake — только демо, live — клиники из live_clinics идут в API MyDoc. */
export async function environment(): Promise<Environment> {
  const info = await fetch(API_URL.replace(/\/+$/, "") + "/health").then(r => r.json()).catch(() => null);
  const demo = info?.mydoc === "fake";
  const live: string[] = info?.mydoc === "live" ? String(info?.live_clinics ?? "").split(",").filter(Boolean) : [];
  const local = new Date(Date.now() + 5 * 3600 * 1000).toISOString().slice(0, 10);
  return { demo, live, today: demo ? process.env.EXPO_PUBLIC_DEMO_DATE || "2026-12-12" : local };
}
