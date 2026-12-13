import Ionicons from '@expo/vector-icons/Ionicons';
import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AppState, Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { api, unwrap } from '@/api/client';
import { AppText } from '@/ui/components';
import { colors, radius, spacing } from '@/ui/theme';

import { usePatient } from './data';
import { offersToShow } from './extra/care';

const POLL_MS = 60_000;

/**
 * Лист ожидания (6.3): пока приложение открыто, раз в минуту спрашиваем очередь — шлюз при этом
 * ищет освободившееся время в МИС. Текст нейтральный, без врача и услуги; подробности — на экране.
 * Одно предложение — одно уведомление на этом устройстве.
 */
export function WaitlistBanner() {
  const patient = usePatient();
  if (!patient.has('booking')) return null;
  return <Watcher key={patient.scope} />;
}

function Watcher() {
  const { t } = useTranslation();
  const insets = useSafeAreaInsets();
  const patient = usePatient();
  const [seen, setSeen] = useState<ReadonlySet<string>>(() => new Set());
  const queue = useQuery({
    queryKey: ['patient', patient.scope, 'waitlist'],
    queryFn: () => unwrap(api.GET('/api/v1/patient/waitlist', { params: { header: patient.headers } })),
    refetchInterval: () => (AppState.currentState === 'active' ? POLL_MS : false),
    retry: false,
  });
  // Время последнего ответа: просроченные предложения шлюз закрывает сам при каждом запросе.
  const [entry] = offersToShow(queue.data ?? [], queue.dataUpdatedAt, seen);
  if (!entry?.offer) return null;
  const offerId = entry.offer.id;
  const close = () => setSeen(previous => new Set(previous).add(offerId));
  const open = () => {
    close();
    router.push({ pathname: '/patient/earlier', params: { id: entry.visit_id } });
  };
  return (
    <View pointerEvents="box-none" style={[styles.wrap, { top: insets.top + spacing.sm }]}>
      <View accessibilityRole="alert" accessibilityLiveRegion="polite" style={styles.banner}>
        <Pressable accessibilityRole="button" accessibilityHint={t('reminder.open')} onPress={open} style={styles.body}>
          <Ionicons aria-hidden name="time-outline" size={22} color={colors.primary} />
          <View style={styles.text}>
            <AppText style={styles.title}>{t('extra.offerBanner')}</AppText>
            <AppText variant="caption" style={{ color: colors.primary }}>{t('reminder.open')}</AppText>
          </View>
        </Pressable>
        <Pressable accessibilityRole="button" accessibilityLabel={t('reminder.close')} hitSlop={12}
          onPress={close} style={styles.close}>
          <Ionicons name="close" size={20} color={colors.textMuted} />
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { position: 'absolute', left: spacing.md, right: spacing.md, zIndex: 11, elevation: 11 },
  banner: {
    flexDirection: 'row', alignItems: 'flex-start', gap: spacing.sm,
    backgroundColor: colors.raised, borderColor: colors.primary, borderWidth: 1, borderRadius: radius.lg,
    padding: spacing.md, shadowColor: '#000', shadowOpacity: 0.3, shadowRadius: 12, shadowOffset: { width: 0, height: 4 },
  },
  body: { flex: 1, flexDirection: 'row', gap: spacing.md },
  text: { flex: 1, gap: spacing.xs },
  title: { fontWeight: '600' },
  close: { padding: spacing.xs },
});
