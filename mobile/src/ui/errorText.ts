import type { TFunction } from 'i18next';

import { ApiError, NetworkError } from '@/api/errors';

/** Понятный текст ошибки шлюза по коду из контракта; детали сервера пользователю не показываем. */
export function errorText(error: unknown, t: TFunction): string {
  if (error instanceof NetworkError) return t('common.unavailable');
  if (!(error instanceof ApiError)) return t('common.failed');
  switch (error.code) {
    case 'mydoc_unavailable':
      return t('common.unavailable');
    case 'invalid_credentials':
      return t('auth.invalidCredentials');
    case 'access_denied':
      return t('common.accessDenied');
    case 'validation_error':
      return t('common.validation');
    case 'session_expired':
      return t('auth.sessionExpired');
    default:
      return t('common.failed');
  }
}
