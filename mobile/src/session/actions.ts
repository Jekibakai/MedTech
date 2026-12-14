import { careWeb, attachBrowser, changeBrowser, browserHeaders, resumeBrowser, leaveBrowser } from './browser';
import { api, unwrap } from '@/api/client';
import { NetworkError } from '@/api/errors';
import type { components } from '@/api/schema';
import { clearDownloads } from '@/patient/files';

import { SECURE_KEYS, readSecureJson } from './secure';
import {
  type Access,
  type SelectedContext,
  type Tokens,
  endSession,
  getSession,
  listContexts,
  restoreSession,
  setContext,
  startSession,
  updateAccess,
} from './store';

type LoginResult = components['schemas']['LoginResult'];

/**
 * Старт приложения: сессия поднимается из Keychain/Keystore сразу, без ожидания сети,
 * затем права обновляются с сервера. Истёкшую сессию завершит HTTP-клиент.
 */
export async function bootstrapSession(): Promise<void> {
  if(careWeb){
    try{
      const context=await resumeBrowser();
      if(context){
        const access=await unwrap(api.GET('/api/v1/context'));
        restoreSession(null,access,context);
        return;
      }
    }catch{
      location.replace('/login');
      return;
    }
  }
  const [tokens, access, context] = await Promise.all([
    readSecureJson<Tokens>(SECURE_KEYS.tokens),
    readSecureJson<Access>(SECURE_KEYS.access),
    readSecureJson<SelectedContext>(SECURE_KEYS.context),
  ]);
  if (!tokens || !access) {
    await endSession(false);
    return;
  }
  restoreSession(tokens, access, context);
  try {
    await updateAccess(await unwrap(api.GET('/api/v1/context')));
  } catch (error) {
    // Без сети работаем с сохранёнными правами: сервер всё равно проверит каждый запрос.
    if (!(error instanceof NetworkError)) console.warn('context refresh failed');
  }
}

/** После входа: единственный вариант роли/клиники/филиала выбирается сам (контракт шлюза). */
export async function completeLogin(result: LoginResult, role: SelectedContext['role']): Promise<void> {
  const options = listContexts(result.access);
  if(careWeb){
    const selected=options.find(o=>o.role===role);
    if(!selected)throw Error('context');
    await attachBrowser(result.tokens.access_token,selected);
    return;
  }
  const only = options.length === 1 ? options[0] : null;
  await startSession(
    result.tokens,
    result.access,
    only && { role: only.role, clinicId: only.clinicId, branchId: only.branchId },
  );
}

/** Выход: отзыв пары на сервере — по возможности; локально сессия удаляется в любом случае. */
export async function signOut(): Promise<void> {
  if(careWeb&&browserHeaders['X-Web-Context']){
    try{await leaveBrowser();}catch{location.replace('/login');}
    return;
  }
  try {
    await api.POST('/api/v1/auth/logout');
  } catch {
    // Нет сети — токены всё равно удаляются с устройства.
  }
  await endSession(false);
  clearDownloads();
}

/**
 * Смена роли, клиники или филиала (стр. 12): сервер заново проверяет права на выбор
 * через `GET /context/current`, и только после ответа приложение переключает кабинет.
 * Ошибка (нет прав, нет связи с МИС) пробрасывается — прежний контекст остаётся.
 */
export async function switchContext(next: SelectedContext): Promise<void> {
  const session = getSession();
  if (session.status !== 'signedIn') return;
  if(careWeb&&!next.child)await changeBrowser(next);
  // Свой профиль — собственный ID (сервер не подставит ребёнка), профиль ребёнка — его ID.
  const patientId = next.child?.id ?? session.access.user_id;
  await unwrap(api.GET('/api/v1/context/current', {
    params: { header: { 'X-Role': next.role, 'X-Clinic-Id': next.clinicId, 'X-Branch-Id': next.branchId } },
    headers: { 'X-Patient-Id': patientId },
  }));
  await setContext(next);
}
