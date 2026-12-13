import * as SecureStore from 'expo-secure-store';

/**
 * Keychain (iOS) / Keystore (Android). AsyncStorage для сессии не используем.
 * THIS_DEVICE_ONLY — токены не попадают в резервные копии и на другое устройство.
 */
const OPTIONS: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

export const SECURE_KEYS = {
  tokens: 'mydoc.tokens',
  access: 'mydoc.access',
  context: 'mydoc.context',
  language: 'mydoc.lang',
} as const;

type SecureKey = (typeof SECURE_KEYS)[keyof typeof SECURE_KEYS];

export async function readSecureJson<T>(key: SecureKey): Promise<T | null> {
  const raw = await SecureStore.getItemAsync(key, OPTIONS);
  if (raw === null) return null;
  try {
    return JSON.parse(raw) as T;
  } catch {
    await SecureStore.deleteItemAsync(key, OPTIONS);
    return null;
  }
}

export function writeSecureJson(key: SecureKey, value: unknown): Promise<void> {
  return SecureStore.setItemAsync(key, JSON.stringify(value), OPTIONS);
}

export function deleteSecure(key: SecureKey): Promise<void> {
  return SecureStore.deleteItemAsync(key, OPTIONS);
}

/** Синхронное чтение — только для языка при старте, чтобы первый кадр был на нужном языке. */
export function readSecureStringSync(key: SecureKey): string | null {
  return SecureStore.getItem(key, OPTIONS);
}

export function writeSecureString(key: SecureKey, value: string): Promise<void> {
  return SecureStore.setItemAsync(key, value, OPTIONS);
}
