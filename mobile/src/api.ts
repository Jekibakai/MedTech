import { Platform } from "react-native";
import * as Crypto from "expo-crypto";
import * as SecureStore from "expo-secure-store";
import { Session, firstLogin, login, transportFor } from "./http";
import type { FirstLogin, Role, Tokens } from "./types";

export { ApiError, sameScope, scopes } from "./http";
export const newKey = () => Crypto.randomUUID();
const configured = process.env.EXPO_PUBLIC_API_URL?.replace(/\/+$/, "");
const root = configured || (Platform.OS === "web" ? "" :
  Platform.OS === "android" ? "http://10.0.2.2:8000" : "http://127.0.0.1:8000");

const transport = transportFor(root, newKey);
const key = "mydoc-session-v1";

async function save(tokens: Tokens | null) {
  if (Platform.OS === "web") return;
  if (tokens) {
    await SecureStore.setItemAsync(key,JSON.stringify({root,tokens}), {
      keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
    });
  } else {
    await SecureStore.deleteItemAsync(key);
  }
}

export async function restore(exit: () => void) {
  if (Platform.OS === "web") return;
  const data = await SecureStore.getItemAsync(key);
  if (!data) return;
  const previous = JSON.parse(data);
  if (previous.root !== root || !previous.tokens?.access_token) return;
  const connection = new Session(transport,previous.tokens,save,exit);
  return {connection,access:await connection.access()};
}

export async function signIn(role: Role, phone: string,password: string,exit: () => void) {
  const loginResult=await login(transport,role,phone.replace(/[()\s-]/g,""),password);
  await save(loginResult.tokens);
  return {connection:new Session(transport,loginResult.tokens,save,exit),access:loginResult.access};
}

// Ключ привязан к содержимому формы: повтор после обрыва связи получает прежний ответ МИС.
const firstLoginKeys = new Map<string, string>();
export function findCard(body: FirstLogin) {
  const fingerprint = JSON.stringify(body);
  let requestKey = firstLoginKeys.get(fingerprint);
  if (!requestKey) firstLoginKeys.set(fingerprint, requestKey = newKey());
  return firstLogin(transport, body, requestKey);
}

export async function environment() {
  const info = await fetch(root + "/health").then(r=>r.json());
  // fake — только демо-МИС; live — клиники из live_clinics идут в API MyDoc, остальные — демо.
  const demo = info?.mydoc === "fake";
  const live: string[] = info?.mydoc === "live" ? String(info?.live_clinics ?? "").split(",").filter(Boolean) : [];
  const local = new Date(Date.now()+5*3600*1000).toISOString().slice(0,10);
  return {demo,live,today:demo ? process.env.EXPO_PUBLIC_DEMO_DATE || "2026-12-12" : local};
}
