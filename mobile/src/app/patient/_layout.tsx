import { Stack } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { ProfileStrip } from '@/patient/ProfileStrip';
import { ReminderBanner } from '@/patient/ReminderBanner';
import { WaitlistBanner } from '@/patient/WaitlistBanner';

import { colors } from '@/ui/theme';

/** Кабинет пациента: вкладки и экраны деталей поверх них (с кнопкой «Назад»). */
export default function PatientLayout() {
  const { t, i18n } = useTranslation();
  return (
    <View style={{ flex: 1 }}>
    <ProfileStrip />
    <Stack
      screenOptions={{
        headerBackTitle: t('common.back'),
        headerTintColor: colors.primary,
        headerStyle: { backgroundColor: colors.surface },
        headerTitleStyle: { color: colors.text, fontWeight: '600' },
        headerShadowVisible: false,
        contentStyle: { backgroundColor: colors.background },
      }}>
      <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
      <Stack.Screen name="voice" options={{ title: i18n.language==='kk'?'Емханаға қоңырау шалу':'Позвонить в клинику' }} />
      <Stack.Screen name="chat" options={{ title: t('extra.chat') }} />
      <Stack.Screen name="intake" options={{ title: t('extra.intake') }} />
      <Stack.Screen name="trends" options={{ title: t('extra.trends') }} />
      <Stack.Screen name="earlier" options={{ title: t('extra.wait') }} />
      <Stack.Screen name="repeat" options={{ title: t('extra.repeat') }} />
      <Stack.Screen name="labs" options={{ title: t('extra.chooseTime') }} />
      <Stack.Screen name="family" options={{ title: t('extra.family') }} />
      <Stack.Screen name="plan" options={{ title: t('extra.plan') }} />
      <Stack.Screen name="booking/confirm" options={{ title: t('booking.confirmTitle') }} />
      <Stack.Screen name="visits/index" options={{ title: t('visits.title') }} />
      <Stack.Screen name="visits/[id]" options={{ title: t('visits.detailTitle') }} />
      <Stack.Screen name="history/index" options={{ title: t('history.title') }} />
      <Stack.Screen name="history/[visitId]" options={{ title: t('history.detailTitle') }} />
      <Stack.Screen name="analyses" options={{ title: t('analyses.title') }} />
      <Stack.Screen name="documents" options={{ title: t('documents.title') }} />
      <Stack.Screen name="media" options={{ title: t('media.title') }} />
      <Stack.Screen name="file/[id]" options={{ title: t('files.title') }} />
      <Stack.Screen name="bonuses" options={{ title: t('bonuses.title') }} />
      <Stack.Screen name="payments" options={{ title: t('payments.title') }} />
      <Stack.Screen name="followup" options={{ title: t('followup.title') }} />
    </Stack>
    <ReminderBanner />
    <WaitlistBanner />
    </View>
  );
}
