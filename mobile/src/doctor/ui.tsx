import type { UseQueryResult } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { formatDateTime, formatTime } from '@/domain/format';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors, radius, spacing } from '@/ui/theme';

import type { useDoctorAction } from './data';
import type { Appointment } from './model';

export function Page({ children }: { children: ReactNode }) {
  return <Screen edges={['left', 'right']}>{children}</Screen>;
}

export function Loading({ query }: { query: UseQueryResult }) {
  const { t } = useTranslation();
  if (query.isError) return (
    <Card>
      <Notice tone="error" text={errorText(query.error, t)} />
      <Button variant="secondary" title={t('common.retry')} onPress={() => void query.refetch()} />
    </Card>
  );
  if (query.isPaused) return <Notice text={t('common.offline')} />;
  return <ActivityIndicator accessibilityLabel={t('common.loading')} color={colors.primary} />;
}

export function ActionResult({ action }: { action: ReturnType<typeof useDoctorAction> }) {
  const { t } = useTranslation();
  if (action.retry) return (
    <Card>
      <Notice text={t('safe.uncertain')} />
      <Button loading={action.busy} title={t('safe.checkAndRetry')} onPress={action.retry} />
    </Card>
  );
  return action.error ? <Notice tone="error" text={errorText(action.error, t)} /> : null;
}

const states = ['created', 'confirmed', 'arrived', 'in_progress', 'completed', 'cancelled', 'no_show', 'free'] as const;

export function useStatus() {
  const { t } = useTranslation();
  return (value: string) => {
    const key = states.find(state => state === value);
    return key ? t(`doctor.status.${key}`) : value;
  };
}

export function AppointmentInfo({ item, details, hideName, action }: {
  item: Appointment; details?: boolean; hideName?: boolean; action?: ReactNode;
}) {
  const { t } = useTranslation();
  const status = useStatus();
  const free = item.status === 'free';
  const cancelled = item.status === 'cancelled' || item.status === 'no_show';
  const muted = free || item.status === 'completed';
  return (
    <View style={details ? styles.details : styles.slot}>
      <View style={details ? styles.line : styles.time}>
        <AppText variant="subtitle" style={[styles.timeText, free && styles.free]}>
          {details ? formatDateTime(item.slot.start) : formatTime(item.slot.start)}
        </AppText>
        <AppText muted variant="caption">{t('visits.minutes', { count: item.slot.duration_minutes })}</AppText>
      </View>
      <View style={[styles.description, !details && styles.summary]}>
        {!free && !hideName && (
          <AppText variant={details ? 'title' : 'subtitle'}>{item.patient_name || t('common.noData')}</AppText>
        )}
        <AppText muted>{item.service}</AppText>
        <View style={styles.line}>
          <View style={[styles.badge, muted && styles.badgeMuted, cancelled && styles.badgeDanger]}>
            <AppText variant="caption" style={{ fontWeight: '600', color: cancelled ? colors.danger : muted ? colors.textMuted : colors.primary }}>
              {status(item.status)}
            </AppText>
          </View>
          {action}
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  details: { gap: spacing.sm },
  slot: { flexDirection: 'row', gap: spacing.md },
  time: { width: '20%', minWidth: 64, maxWidth: 100, gap: spacing.xs },
  timeText: { fontVariant: ['tabular-nums'], color: colors.primary },
  free: { color: colors.textMuted },
  description: { gap: spacing.xs },
  summary: { flex: 1, minWidth: 0 },
  line: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', columnGap: spacing.sm },
  badge: {
    maxWidth: '100%', borderRadius: radius.pill, paddingHorizontal: 10, paddingVertical: spacing.xs,
    backgroundColor: colors.tint, marginVertical: spacing.xs,
  },
  badgeMuted: { backgroundColor: colors.raised },
  badgeDanger: { backgroundColor: colors.dangerBackground },
});
