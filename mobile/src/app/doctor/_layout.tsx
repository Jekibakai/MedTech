import { Stack } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { DoctorContext, useDoctorAccess } from '@/doctor/data';
import { colors } from '@/ui/theme';

export default function DoctorLayout() {
  const { t } = useTranslation();
  const d = useDoctorAccess();
  if (!d) return null;
  return (
    <DoctorContext.Provider value={d} key={d.scope}>
      <Stack screenOptions={{
        headerBackTitle: t('common.back'), headerTintColor: colors.primary,
        headerStyle: { backgroundColor: colors.surface },
        headerTitleStyle: { color: colors.text, fontWeight: '600' },
        headerShadowVisible: false,
        contentStyle: { backgroundColor: colors.background },
      }}>
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="visit" options={{ title: t('visits.detailTitle') }} />
        <Stack.Screen name="chart" options={{ title: t('doctor.chart') }} />
        <Stack.Screen name="protocol" options={{ title: t('history.detailTitle') }} />
        <Stack.Screen name="followup" options={{ title: t('followup.title') }} />
      </Stack>
    </DoctorContext.Provider>
  );
}
