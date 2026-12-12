import { createContext, useContext, useEffect, useRef, useState } from "react";
import { ApiError, type Client } from "./http";
import type { Language, Page, Scope } from "./types";

export type AppCtx = Scope & {
  kk: boolean;
  t: Language;
  revision: number;
  refresh: () => void;
  go: (page: Page) => void;
  back: () => void;
  openIn: (clinicId: string, branchId: string, page: Page) => void;
  get: Client["get"];
  post: Client["post"];
  patch: Client["patch"];
  raw: Client["raw"];
  upload: Client["upload"];
  today: string;
};

export const Context = createContext<AppCtx | null>(null);

export function useApp() {
  const ctx = useContext(Context);
  if (!ctx) throw new Error("MyDoc provider required");
  return ctx;
}

export function feedback(err: unknown, t: Language, writing = false) {
  if (err instanceof ApiError) {
    if (err.code === "ai_unavailable") return t("Помощник временно недоступен. Откройте расписание.", "Көмекші уақытша қолжетімсіз. Кестені ашыңыз.");
    if (err.status === 401) return t("Проверьте данные и войдите снова.", "Деректерді тексеріп, қайта кіріңіз.");
    if (err.status === 403) return t("Доступ ограничен. Проверьте филиал и права.", "Қолжетімділік шектелген. Филиал мен құқықтарды тексеріңіз.");
    if (err.status === 404) return t("Данные недоступны.", "Деректер қолжетімсіз.");
    if (err.status === 409) return t("Данные изменились. Обновите экран.", "Деректер өзгерді. Экранды жаңартыңыз.");
    if (err.code === "unsupported_audio") return t("Запишите голосовое сообщение ещё раз: формат M4A, WebM или WAV до 10 МиБ.", "Дауыстық хабарды қайта жазыңыз: 10 МиБ дейін M4A, WebM немесе WAV пішімі.");
    if (err.status === 413 || err.status === 415) return t("Выберите PDF, JPEG, PNG или HEIC до 10 МиБ.", "10 МиБ дейін PDF, JPEG, PNG немесе HEIC таңдаңыз.");
    if (err.status === 429) return t("Слишком много попыток. Повторите через час или обратитесь в клинику.", "Әрекет тым көп. Бір сағаттан кейін қайталаңыз немесе емханаға хабарласыңыз.");
    if (err.status === 422) return t("Проверьте заполненные поля.", "Толтырылған өрістерді тексеріңіз.");
    if (writing && err.uncertain) return t("Подтверждение не получено. Повторите без изменений, чтобы проверить отправку.", "Растау алынбады. Жіберуді тексеру үшін өзгертпей қайталаңыз.");
  }
  return t("Не удалось загрузить данные. Проверьте соединение.", "Деректер жүктелмеді. Байланысты тексеріңіз.");
}

export function useLoad<T>(path?: string) {
  const {get,revision,t} = useApp();
  const [state,set]=useState<{path?: string; value?:T; error?:string}>({});
  useEffect(()=>{
    let valid=true;
    if(!path){set({});return}
    get<T>(path).then(value=>{if(valid)set({path,value})})
      .catch(error=>{if(valid)set({path,error:feedback(error,t)})});
    return ()=>{valid=false};
  },[path,get,revision,t]);
  return state.path===path ? state : {};
}

export function useAction() {
  const { t }=useApp();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const lock=useRef(false);
  const mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false}},[]);
  async function run(action:()=>Promise<void>,writing=true) {
    if(lock.current)return;
    lock.current=true; setBusy(true);setError("");
    try { await action() }
    catch (err) { if (mounted.current) setError(feedback(err,t,writing)) }
    finally {lock.current=false;if(mounted.current)setBusy(false)}
  }
  return {run,busy,error,setError};
}
