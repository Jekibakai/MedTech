// EAS запускает этот скрипт на сборочной машине до установки зависимостей.
// Адрес вшивается в JS, после установки приложения поменять его нельзя.
if (process.env.EAS_BUILD_PROFILE === 'preview') {
  const { EXPO_PUBLIC_API_URL: url, EXPO_PUBLIC_MOCK_API_URL: mock } = process.env;
  const api = URL.canParse(url) ? new URL(url) : null;
  if (!api || api.protocol !== 'https:' || api.pathname !== '/' || api.search || api.hash ||
      api.username || api.password || /^(localhost|127\..*|0\.0\.0\.0|\[::1\])$/.test(api.hostname)) {
    throw new Error('Для preview задайте EXPO_PUBLIC_API_URL — HTTPS-адрес шлюза без пути, доступный телефону.');
  }
  if (mock) throw new Error('Для preview удалите EXPO_PUBLIC_MOCK_API_URL из окружения EAS.');
}
