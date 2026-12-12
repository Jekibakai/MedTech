import { type Href, useRouter } from 'expo-router';
import { useEffect } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { type SessionState, useSession } from '@/session/store';
import { colors } from '@/ui/theme';

function target(session: SessionState): Href | null {
  if (session.status === 'loading') return null;
  if (session.status === 'signedOut') return '/login';
  if (!session.context) return '/select-context';
  return session.context.role === 'doctor' ? '/doctor' : '/patient';
}

/**
 * Точка входа: направляет в нужную ветку по состоянию сессии.
 * Переход откладывается на кадр: при смене guard в Stack.Protected навигатор сам сбрасывается
 * на index, и мгновенный <Redirect> в том же кадре теряется (воспроизводится в вебе).
 */
export default function Index() {
  const session = useSession();
  const router = useRouter();
  const href = target(session);

  useEffect(() => {
    if (!href) return;
    const frame = requestAnimationFrame(() => router.replace(href));
    return () => cancelAnimationFrame(frame);
  }, [href, router]);

  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.background }}>
      <ActivityIndicator color={colors.primary} />
    </View>
  );
}
