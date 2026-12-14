import { useSyncExternalStore } from 'react';

import { queryClient } from '@/api/queryClient';
import type { components } from '@/api/schema';

import { SECURE_KEYS, deleteSecure, writeSecureJson } from './secure';

export type Tokens = components['schemas']['Tokens'];
export type Access = components['schemas']['Access'];
export type Role = components['schemas']['Role'];
export type Branch = components['schemas']['BranchAccess'];

/**
 * Профиль ребёнка в семейном кабинете (6.7): чьи данные открыты. Филиал и функции — из
 * `GET /patient/family`; права всё равно проверяет сервер на каждом запросе по `X-Patient-Id`.
 */
export type ChildProfile = {
  id: string;
  name: string;
  birthYear: number;
  clinicName: string;
  branch: Branch;
};

/** Выбор пользователя; уходит в заголовки X-Role / X-Clinic-Id / X-Branch-Id (и X-Patient-Id). */
export type SelectedContext = { role: Role; clinicId: string; branchId: string; child?: ChildProfile };

export type ContextOption = SelectedContext & { clinicName: string; branch: Branch };

export type SessionState =
  | { status: 'loading' }
  | { status: 'signedOut'; expired: boolean }
  | { status: 'signedIn'; access: Access; context: SelectedContext | null };

let state: SessionState = { status: 'loading' };
/** Токены не кладём в React-состояние: они нужны только HTTP-клиенту. */
let tokens: Tokens | null = null;
const listeners = new Set<() => void>();

function setState(next: SessionState) {
  state = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function getSession(): SessionState {
  return state;
}

export function useSession(): SessionState {
  return useSyncExternalStore(subscribe, getSession);
}

export function getTokens(): Tokens | null {
  return tokens;
}

export function getContext(): SelectedContext | null {
  return state.status === 'signedIn' ? state.context : null;
}

/** Все сочетания роль → клиника → филиал, которые МИС вернула при входе. */
export function listContexts(access: Access): ContextOption[] {
  return access.roles.flatMap((role) =>
    role.clinics.flatMap((clinic) =>
      clinic.branches.map((branch) => ({
        role: role.role,
        clinicId: clinic.id,
        branchId: branch.id,
        clinicName: clinic.name,
        branch,
      })),
    ),
  );
}

function isAllowed(access: Access, context: SelectedContext | null): context is SelectedContext {
  if (context?.child) {
    // Филиал ребёнка может отсутствовать в правах родителя: проверяет сервер (X-Patient-Id).
    return (
      context.role === 'patient' &&
      context.child.branch.id === context.branchId &&
      context.child.branch.clinic_id === context.clinicId &&
      access.roles.some((role) => role.role === 'patient')
    );
  }
  return (
    context !== null &&
    listContexts(access).some(
      (option) =>
        option.role === context.role &&
        option.clinicId === context.clinicId &&
        option.branchId === context.branchId,
    )
  );
}

export async function saveTokens(next: Tokens): Promise<void> {
  tokens = next;
  await writeSecureJson(SECURE_KEYS.tokens, next);
}

/** Восстановление из Keychain/Keystore при старте — без записи. */
export function restoreSession(saved: Tokens | null, access: Access, context: SelectedContext | null) {
  tokens = saved;
  setState({ status: 'signedIn', access, context: isAllowed(access, context) ? context : null });
}

export async function startSession(next: Tokens, access: Access, context: SelectedContext | null) {
  queryClient.clear();
  await Promise.all([saveTokens(next), writeSecureJson(SECURE_KEYS.access, access)]);
  restoreSession(next, access, null);
  await setContext(context);
}

/** Права могли измениться в МИС: недоступный больше контекст сбрасывается. */
export async function updateAccess(access: Access): Promise<void> {
  if (state.status !== 'signedIn') return;
  await writeSecureJson(SECURE_KEYS.access, access);
  const context = isAllowed(access, state.context) ? state.context : null;
  if (context !== state.context) queryClient.clear();
  setState({ status: 'signedIn', access, context });
}

/**
 * Смена роли, клиники или филиала. Данные прежнего контекста удаляются из кэша:
 * всё запрашивается заново, права сверяет сервер.
 */
export async function setContext(context: SelectedContext | null): Promise<void> {
  if (state.status !== 'signedIn') return;
  const next = isAllowed(state.access, context) ? context : null;
  queryClient.clear();
  if (next) await writeSecureJson(SECURE_KEYS.context, next);
  else await deleteSecure(SECURE_KEYS.context);
  setState({ status: 'signedIn', access: state.access, context: next });
}

/** Выход или истёкшая сессия: память, кэш и Keychain/Keystore очищаются. */
export async function endSession(expired: boolean): Promise<void> {
  tokens = null;
  queryClient.clear();
  setState({ status: 'signedOut', expired });
  await Promise.all([
    deleteSecure(SECURE_KEYS.tokens),
    deleteSecure(SECURE_KEYS.access),
    deleteSecure(SECURE_KEYS.context),
  ]);
}
