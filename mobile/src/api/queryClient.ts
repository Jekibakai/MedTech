import NetInfo from '@react-native-community/netinfo';
import { QueryClient, onlineManager } from '@tanstack/react-query';

import { NetworkError } from './errors';

/** Без сети запросы ставятся на паузу и продолжаются после восстановления связи. */
onlineManager.setEventListener((setOnline) =>
  NetInfo.addEventListener((state) => setOnline(state.isConnected !== false)),
);

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Повторяем только сетевые сбои; ответы сервера (403, 404, 409…) повтором не исправить.
      retry: (failureCount, error) => error instanceof NetworkError && failureCount < 2,
    },
    mutations: {
      // Запись, перенос, платёж, протокол: никаких автоповторов.
      // Перед ручным повтором экран спрашивает статус операции в МИС (тот же Idempotency-Key).
      retry: false,
    },
  },
});
