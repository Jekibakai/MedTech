import { type Href, useRouter } from 'expo-router';
import { useEffect } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { type SessionState, useSession } from '@/session/store';
import { colors } from '@/ui/theme';

const links = {
  patient:{voice:'/patient/voice',stage3:{pathname:'/patient/followup',params:{page:JSON.stringify({name:'stage3'})}},booking:'/patient/booking',chat:'/patient/chat',records:'/patient/records',treatment:'/patient/treatment',trends:'/patient/trends',family:'/patient/family',payments:'/patient/payments'},
  doctor:{stage3:{pathname:'/doctor/followup',params:{page:JSON.stringify({name:'stage3'})}},schedule:'/doctor/schedule',patients:'/doctor/patients',services:'/doctor/services'},
} as const;
const requested=process.env.EXPO_OS==='web'?new URLSearchParams(location.search).get('open'):null;
let consumed=false;
function target(session: SessionState): Href | null {
  if (session.status === 'loading') return null;
  if (session.status === 'signedOut') return '/login';
  if (!session.context) return '/select-context';
  const destinations:Record<string,Href>=links[session.context.role];
  if(!consumed&&requested&&Object.hasOwn(destinations,requested))return destinations[requested];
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
    const frame = requestAnimationFrame(() => {if(session.status==="signedIn"&&session.context)consumed=true;router.replace(href);});
    return () => cancelAnimationFrame(frame);
  }, [href, router, session]);

  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.background }}>
      <ActivityIndicator color={colors.primary} />
    </View>
  );
}
