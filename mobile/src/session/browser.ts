import type { Role, SelectedContext } from './store';

export const careWeb = process.env.EXPO_OS === 'web' && /^\/care(\/|$)/.test(globalThis.location.pathname);
export const browserHeaders: Record<string, string> = {};
type Session = { user?: string; role: Role; clinic: string; branch: string; csrf: string; context: string };
export async function resumeBrowser() {
  const res = await fetch('/api/v1/web/session', { cache: 'no-store' });
  if (!res.ok) throw Error('session');
  const s: Session = await res.json();
  browserHeaders['X-CSRF-Token'] = s.csrf;
  if (!s.user || !['patient', 'doctor'].includes(s.role)) return null;
  browserHeaders['X-Web-Context'] = s.context;
  return { role: s.role, clinicId: s.clinic, branchId: s.branch };
}
export async function leaveBrowser() {
  const res = await fetch('/api/v1/web/session', { method: 'DELETE', headers: browserHeaders });
  if (!res.ok && res.status !== 401) throw Error('logout');
  location.replace('/login');
}

export async function attachBrowser(token: string, ctx: SelectedContext) {
  const res = await fetch('/api/v1/web/attach', {
    method: 'POST',
    headers: {
      ...browserHeaders,
      Authorization: 'Bearer ' + token,
      'X-Role': ctx.role,
      'X-Clinic-Id': ctx.clinicId,
      'X-Branch-Id': ctx.branchId,
    },
  });
  if (!res.ok) throw Error('session');
  location.replace('/care/');
}
export async function changeBrowser(ctx: SelectedContext) {
  const res = await fetch('/api/v1/web/context', {
    method: 'POST',
    headers: { ...browserHeaders, 'Content-Type': 'application/json' },
    body: JSON.stringify({ role: ctx.role, clinic: ctx.clinicId, branch: ctx.branchId }),
  });
  if (!res.ok) throw Error('context');
  const next: Session = await res.json();
  browserHeaders['X-Web-Context'] = next.context;
}
