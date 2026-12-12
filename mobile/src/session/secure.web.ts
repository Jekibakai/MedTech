/**
 * Веб-превью для ПК (только разработка). В браузере нет Keychain/Keystore, а класть токены
 * в localStorage нельзя (правило 7), поэтому значения живут только в памяти вкладки:
 * после перезагрузки страницы нужно войти заново. Контракт совпадает с secure.ts.
 */
const memory = new Map<string, string>();

export const SECURE_KEYS = {
  tokens: 'mydoc.tokens',
  access: 'mydoc.access',
  context: 'mydoc.context',
  language: 'mydoc.lang',
} as const;

type SecureKey = (typeof SECURE_KEYS)[keyof typeof SECURE_KEYS];

export async function readSecureJson<T>(key: SecureKey): Promise<T | null> {
  const raw = memory.get(key);
  if (raw === undefined) return null;
  try {
    return JSON.parse(raw) as T;
  } catch {
    memory.delete(key);
    return null;
  }
}

export async function writeSecureJson(key: SecureKey, value: unknown): Promise<void> {
  memory.set(key, JSON.stringify(value));
}

export async function deleteSecure(key: SecureKey): Promise<void> {
  memory.delete(key);
}

export function readSecureStringSync(key: SecureKey): string | null {
  return memory.get(key) ?? null;
}

export async function writeSecureString(key: SecureKey, value: string): Promise<void> {
  memory.set(key, value);
}
