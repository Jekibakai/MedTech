import '@/i18n';
import '@/ui/web.css';

import { useFonts, Manrope_400Regular, Manrope_600SemiBold, Manrope_700Bold } from '@expo-google-fonts/manrope';
import { QueryClientProvider } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { queryClient } from '@/api/queryClient';
import { bootstrapSession } from '@/session/actions';
import { useSession } from '@/session/store';
import { OfflineBanner } from '@/ui/components';
import { enableForegroundNotifications } from '@/ui/push';
import { colors } from '@/ui/theme';

SplashScreen.preventAutoHideAsync();
void enableForegroundNotifications().catch(() => {
  // A missing native module must not block login.
});

export default function RootLayout() {
  const [loaded,error]=useFonts({Manrope_400Regular,Manrope_600SemiBold,Manrope_700Bold});
  if(!loaded&&!error)return null;
  return (
    <SafeAreaProvider>
      <QueryClientProvider client={queryClient}>
        <StatusBar style="dark" />
        <RootNavigator />
        <OfflineBanner />
      </QueryClientProvider>
    </SafeAreaProvider>
  );
}

/**
 * Раздельные ветки: вход → выбор контекста → кабинет пациента или врача.
 * Недоступная ветка закрывается, роутер возвращается на index, который перенаправляет дальше.
 */
function RootNavigator() {
  const session = useSession();

  useEffect(() => {
    bootstrapSession().finally(() => SplashScreen.hideAsync());
  }, []);

  const signedIn = session.status === 'signedIn';
  const role = signedIn ? session.context?.role : undefined;

  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }}>
      <Stack.Screen name="index" />
      <Stack.Screen name="clinic" options={{headerShown:true,title:'MyDoc',headerTintColor:colors.primary}} />
      <Stack.Protected guard={session.status === 'signedOut'}>
        <Stack.Screen name="login" />
        <Stack.Screen name="first-login" />
      </Stack.Protected>
      <Stack.Protected guard={signedIn && !role}>
        <Stack.Screen name="select-context" />
      </Stack.Protected>
      <Stack.Protected guard={role === 'patient'}>
        <Stack.Screen name="patient" />
      </Stack.Protected>
      <Stack.Protected guard={role === 'doctor'}>
        <Stack.Screen name="doctor" />
      </Stack.Protected>
    </Stack>
  );
}
