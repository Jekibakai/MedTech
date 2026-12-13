import React, { useCallback, useEffect, useRef, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { ApiError, newKey } from "../api";
import { feedback, useApp } from "../context";
import { Icon, Label, Row, Small, colors } from "../ui";
import type { components } from "../../api/schema";
import type { Language } from "../types";

export type Models = components["schemas"];

/** Понятное сообщение об ошибке. Чтение и запись различаются: при записи 503/обрыв — не «ошибка», а «неизвестен итог». */
export function explain(err: unknown, t: Language, writing = false) {
  if (err instanceof ApiError) {
    if (err.status === 409 && writing) return t("Данные изменились у другого участника. Экран обновлён — проверьте и повторите.", "Деректерді басқа қатысушы өзгертті. Экран жаңартылды — тексеріп, қайталаңыз.");
    if (err.status === 503 && !writing) return t("МИС временно недоступна. Повторите позже.", "МАЖ уақытша қолжетімсіз. Кейінірек қайталаңыз.");
    if (err.status === 503 && writing) return t("МИС не ответила. Нажмите ещё раз без изменений — повтор не создаст копию.", "МАЖ жауап бермеді. Өзгертпей қайта басыңыз — қайталау көшірме жасамайды.");
    if (err.status === 0 && writing) return t("Нет связи. Нажмите ещё раз без изменений — повтор не создаст копию.", "Байланыс жоқ. Өзгертпей қайта басыңыз — қайталау көшірме жасамайды.");
  }
  return feedback(err, t, writing);
}

/** GET с перезагрузкой по revision. Ошибки в виде понятного текста. */
export function useFetch<T>(path?: string) {
  const { get, revision, t } = useApp();
  const [state, set] = useState<{ path?: string; value?: T; error?: string; tick?: number }>({});
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let valid = true;
    if (!path) { set({}); return; }
    get<T>(path).then(value => { if (valid) set({ path, value, tick }); })
      .catch(error => { if (valid) set({ path, error: explain(error, t), tick }); });
    return () => { valid = false; };
  }, [path, get, revision, t, tick]);
  const reload = useCallback(() => setTick(v => v + 1), []);
  const current = state.path === path ? state : {};
  return { value: current.value, error: current.error, loading: !!path && !current.value && !current.error, reload };
}

/**
 * Одна пользовательская операция — один Idempotency-Key.
 * Ключ сохраняется, пока итог неизвестен (обрыв, 5xx), и переиспользуется при повторе того же запроса.
 */
export function useSend() {
  const { post, t, refresh } = useApp();
  const pending = useRef(new Map<string, string>());
  const lock = useRef(false);
  const mounted = useRef(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const send = useCallback(async <T,>(path: string, body: unknown, onConflict?: () => void): Promise<T | undefined> => {
    if (lock.current) return undefined;
    lock.current = true; setBusy(true); setError("");
    const fingerprint = path + "\n" + JSON.stringify(body);
    const key = pending.current.get(fingerprint) ?? newKey();
    pending.current.set(fingerprint, key);
    try {
      const result = await post<T>(path, body, key);
      pending.current.delete(fingerprint);
      return result;
    } catch (err) {
      if (!(err instanceof ApiError && err.uncertain)) pending.current.delete(fingerprint);
      if (mounted.current) setError(explain(err, t, true));
      if (err instanceof ApiError && err.status === 409) { onConflict?.(); refresh(); }
      return undefined;
    } finally {
      lock.current = false;
      if (mounted.current) setBusy(false);
    }
  }, [post, t, refresh]);
  return { send, busy, error, setError };
}

export function Check({ label, value, onChange, disabled }: { label: string; value: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return <Pressable accessibilityRole="checkbox" accessibilityLabel={label} accessibilityState={{ checked: value, disabled: !!disabled }}
    disabled={disabled} onPress={() => onChange(!value)} style={({ pressed }) => ({ opacity: disabled ? .5 : pressed ? .7 : 1, minHeight: 44, justifyContent: "center" })}>
    <Row style={{ alignItems: "flex-start" }}>
      <Icon name={value ? "check-square" : "square"} color={value ? colors.primary : colors.muted} />
      <Label style={{ flex: 1 }}>{label}</Label>
    </Row>
  </Pressable>;
}

export function Note({ text, tone = "muted" }: { text?: string; tone?: "muted" | "ok" | "warn" }) {
  if (!text) return null;
  const color = tone === "ok" ? colors.primary : tone === "warn" ? colors.amber : colors.muted;
  return <Row style={{ alignItems: "flex-start" }}>
    <Icon name={tone === "ok" ? "check-circle" : tone === "warn" ? "alert-triangle" : "info"} size={17} color={color} />
    <Small style={{ color, flex: 1 }}>{text}</Small>
  </Row>;
}

export function Line({ left, right, strong }: { left: string; right?: string; strong?: boolean }) {
  return <Row style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
    <Label style={{ flex: 1, fontWeight: strong ? "700" : "400" }}>{left}</Label>
    {right ? <Label style={{ fontWeight: strong ? "700" : "600", textAlign: "right" }}>{right}</Label> : null}
  </Row>;
}

export function Divider() {
  return <View style={{ height: 1, backgroundColor: colors.line }} />;
}

/** Пословное сравнение «было → стало» (LCS). Только отображение. */
export function WordDiff({ before, after }: { before: string; after: string }) {
  const a = before.split(/\s+/).filter(Boolean);
  const b = after.split(/\s+/).filter(Boolean);
  const n = a.length, m = b.length;
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
    dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const parts: { text: string; kind: "same" | "del" | "add" }[] = [];
  let i = 0, j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) { parts.push({ text: a[i], kind: "same" }); i++; j++; }
    else if (j < m && (i >= n || dp[i][j + 1] >= dp[i + 1][j])) { parts.push({ text: b[j], kind: "add" }); j++; }
    else { parts.push({ text: a[i], kind: "del" }); i++; }
  }
  return <Text style={{ fontSize: 15, lineHeight: 23, color: colors.ink }}>
    {parts.map((p, k) => <Text key={k} style={p.kind === "del" ? { color: colors.danger, textDecorationLine: "line-through" } :
      p.kind === "add" ? { color: colors.primary, fontWeight: "700", backgroundColor: colors.soft } : undefined}>{p.text}{k < parts.length - 1 ? " " : ""}</Text>)}
  </Text>;
}

export const hhmm = (value?: string | null) => (value ?? "").slice(0, 5);
export const isTime = (value: string) => /^([01]\d|2[0-3]):[0-5]\d$/.test(value);
export const isDate = (value: string) => /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(value + "T00:00:00Z"));
/** Время из ISO с поправкой филиала: МИС отдаёт местное время, берём его как есть. */
export const clock = (iso: string) => iso.slice(11, 16);
export const signed = (n: number) => (n > 0 ? "+" : "") + n;
