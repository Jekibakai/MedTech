import { getLocales } from 'expo-localization';
import { createInstance } from 'i18next';
import { initReactI18next } from 'react-i18next';

import { SECURE_KEYS, readSecureStringSync, writeSecureString } from '@/session/secure';

import { kk } from './kk';
import { ru } from './ru';

export const LANGUAGES = ['ru', 'kk'] as const;
export type Language = (typeof LANGUAGES)[number];

function isLanguage(value: string | null | undefined): value is Language {
  return LANGUAGES.includes(value as Language);
}

/** Выбор пользователя → язык устройства → русский. */
function initialLanguage(): Language {
  if (process.env.EXPO_OS === 'web') {
    const requested = new URLSearchParams(location.search).get('lang');
    if (isLanguage(requested)) return requested;
  }
  const saved = readSecureStringSync(SECURE_KEYS.language);
  if (isLanguage(saved)) return saved;
  const device = getLocales()[0]?.languageCode;
  return isLanguage(device) ? device : 'ru';
}

const i18n = createInstance();
i18n.use(initReactI18next).init({
  resources: { ru: { translation: ru }, kk: { translation: kk } },
  lng: initialLanguage(),
  fallbackLng: 'ru',
  interpolation: { escapeValue: false },
});

export async function setLanguage(language: Language): Promise<void> {
  await i18n.changeLanguage(language);
  await writeSecureString(SECURE_KEYS.language, language);
}

export function currentLanguage(): Language {
  return isLanguage(i18n.language) ? i18n.language : 'ru';
}

declare module 'i18next' {
  interface CustomTypeOptions {
    resources: { translation: typeof ru };
  }
}

export default i18n;

/** Ключ перевода, проверяемый TypeScript по структуре ru.ts. */
export type TranslationKey = import('i18next').ParseKeys;
