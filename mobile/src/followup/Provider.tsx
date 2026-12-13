import { useQuery } from "@tanstack/react-query";
import { router } from "expo-router";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { AppState } from "react-native";

import { api, unwrap } from "@/api/client";
import { switchContext } from "@/session/actions";
import { updateAccess, useSession } from "@/session/store";

import { environment, newKey, raw, sameScope, scopes } from "./api";
import { Context, type AppCtx } from "./context";
import { Client } from "./http";
import type { Language, Page, Scope } from "./types";

/** Страница сопровождения в адресе маршрута: /patient/followup?page={...}. */
export const pageHref = (role: Scope["role"], page: Page) =>
  ({ pathname: `/${role}/followup`, params: { page: JSON.stringify(page) } }) as const;

export function useLanguage() {
  const { i18n } = useTranslation();
  const kk = i18n.language.startsWith("kk");
  const t = useCallback<Language>((ru, kz) => (kk ? kz : ru), [kk]);
  return { kk, t };
}

/** Выбранный в сессии контекст в форме, которую ждут экраны сопровождения. */
export function useScope(): Scope | null {
  const session = useSession();
  if (session.status !== "signedIn" || !session.context) return null;
  const selected = session.context;
  if (selected.child) {
    const { branch, clinicName } = selected.child;
    return { role: "patient", clinicId: branch.clinic_id, clinic: clinicName, branchId: branch.id, branch: branch.name, features: branch.features };
  }
  return scopes(session.access).find(s => sameScope(s, { ...selected, clinic: "", branch: "", features: [] })) ?? null;
}

/**
 * Мост между навигацией expo-router и экранами сопровождения (план, сообщения, второе мнение, QR, голос).
 * Запросы идут через общий транспорт: те же токены, контекст и проверка прав сервером.
 */
export function FollowupProvider({ scope, children }: { scope: Scope; children: ReactNode }) {
  const { kk, t } = useLanguage();
  const session = useSession();
  const [revision, setRevision] = useState(0);
  const alive = useRef(true);
  // Новый клиент — только при смене роли: незавершённые операции с ключом идемпотентности живут в нём.
  const client = useMemo(() => new Client(raw, scope.role, newKey), [scope.role]);
  const [fallbackToday] = useState(() => new Date(Date.now() + 5 * 3600 * 1000).toISOString().slice(0, 10));
  const env = useQuery({ queryKey: ["followup-environment"], queryFn: environment, staleTime: 5 * 60 * 1000 });

  const go = useCallback((page: Page) => {
    if (!alive.current) return;
    if (page.name === "profile") router.navigate(`/${scope.role}/profile`);
    else router.push(pageHref(scope.role, page));
  }, [scope.role]);
  const back = useCallback(() => { if (router.canGoBack()) router.back(); }, []);
  const refresh = useCallback(() => {
    if (!alive.current) return;
    setRevision(v => v + 1);
    // Права могли измениться в МИС: недоступный контекст сбросит store.
    unwrap(api.GET("/api/v1/context")).then(updateAccess).catch(() => undefined);
  }, []);

  useEffect(() => {
    alive.current = true;
    const active = AppState.addEventListener("change", state => { if (state === "active") refresh(); });
    return () => { active.remove(); alive.current = false; };
  }, [refresh]);

  const openIn = useCallback((clinicId: string, branchId: string, page: Page) => {
    if (session.status !== "signedIn") return;
    // Профиль ребёнка не переключаем молча на свой: смена профиля — только на экране «Семья».
    if (session.context?.child) { if (scope.clinicId === clinicId && scope.branchId === branchId) go(page); return; }
    const target = scopes(session.access).find(s => s.role === scope.role && s.clinicId === clinicId && s.branchId === branchId);
    if (!target) { refresh(); return; }
    if (sameScope(scope, target)) { go(page); return; }
    // Другой филиал: данные прежнего контекста удаляются, права сверяет сервер.
    switchContext({ role: target.role, clinicId, branchId })
      .then(() => router.push(pageHref(target.role, page)))
      .catch(() => refresh());
  }, [session, scope, go, refresh]);

  const value: AppCtx = {
    ...scope, kk, t, go, back, refresh, revision, openIn,
    today: env.data?.today ?? fallbackToday,
    raw: client.raw, get: client.get, post: client.post, patch: client.patch, upload: client.upload,
  };
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
