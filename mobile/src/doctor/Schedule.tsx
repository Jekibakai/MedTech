import { ClinicEntry } from '@/clinic/Entry';
import Ionicons from '@expo/vector-icons/Ionicons';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';

import { addDays, formatDate, isoDate } from '@/domain/format';
import { switchContext } from '@/session/actions';
import { AppText, Button, Card, Eyebrow, Field, Notice, Screen } from '@/ui/components';
import { colors, radius, spacing } from '@/ui/theme';

import { useDoctor, useSchedule } from './data';
import { DatePicker } from './DatePicker';
import { AppointmentInfo, Loading } from './ui';

export function Schedule({ mode }: { mode: 'today' | 'schedule' | 'patients' }) {
  const { t } = useTranslation();
  const d = useDoctor();
  const { width, fontScale } = useWindowDimensions();
  const wide = width >= 880 && width / fontScale >= 880;
  const [day, setDay] = useState(() => new Date());
  const [select, setSelect] = useState(false);
  const [search, setSearch] = useState('');
  const [switching, setSwitching] = useState(false);
  const [failed, setFailed] = useState(false);
  const date = isoDate(day);
  const patients = mode === 'patients';
  const query = useSchedule(d, patients && !d.can('chart') ? '' : date);
  const { refetch } = query;
  const enabled = d.can('schedule') && (!patients || d.can('chart'));

  useFocusEffect(useCallback(() => {
    if (mode === 'today') setDay(new Date());
    if (enabled) void refetch();
  }, [mode, enabled, refetch]));

  const items = query.data?.filter(a => !patients || (a.patient_id &&
    a.patient_name?.toLowerCase().includes(search.trim().toLowerCase())));

  return (
    <Screen wide>
      <View style={[styles.layout, wide && styles.columns]}>
        <View style={[styles.tools, wide && styles.side]}>
          <Eyebrow>{t('roles.doctor')}</Eyebrow>
          <View style={styles.row}>
            <AppText variant="title" style={[styles.title, wide && styles.display]}>{t(`doctorTabs.${mode}`)}</AppText>
            <Pressable accessibilityRole="button" accessibilityLabel={t('doctor.refresh')}
              accessibilityState={{ disabled: !enabled || query.isFetching, busy: query.isFetching }}
              disabled={!enabled || query.isFetching} onPress={() => void refetch()}
              style={({ pressed }) => [styles.iconButton, styles.refresh, pressed && styles.pressed]}>
              <Ionicons name="refresh" size={21} color={enabled && !query.isFetching ? colors.primary : colors.textMuted} />
            </Pressable>
          </View>
      <ClinicEntry />
          <Card glow>
            <Pressable accessibilityRole="button" accessibilityState={{ expanded: select }} aria-expanded={select}
              onPress={() => setSelect(!select)} style={({ pressed }) => [styles.row, pressed && styles.pressed]}>
              <Ionicons aria-hidden name="business-outline" color={colors.primary} size={22} />
              <View style={{ flex: 1 }}>
                <AppText variant="subtitle">{d.place.clinicName}</AppText>
                <AppText variant="caption" muted>{d.place.branch.name}</AppText>
              </View>
              <Ionicons aria-hidden name={select ? 'chevron-up' : 'chevron-down'} color={colors.textMuted} size={18} />
            </Pressable>
            {select && d.options.map(o => (
              <Button key={o.clinicId + '/' + o.branchId} title={[o.clinicName, o.branch.name].join(' · ')}
                variant="secondary" disabled={switching || (o.clinicId === d.place.clinicId && o.branchId === d.place.branchId)}
                onPress={async () => {
                  setSwitching(true);
                  setFailed(false);
                  try {
                    await switchContext({ role: 'doctor', clinicId: o.clinicId, branchId: o.branchId });
                    setSelect(false);
                  } catch { setFailed(true); } finally { setSwitching(false); }
                }} />
            ))}
            {failed && <Notice text={t('common.failed')} tone="error" />}
            <View style={[styles.date, mode === 'today' && styles.today]}>
              {mode === 'today' && <Ionicons aria-hidden name="today-outline" size={21} color={colors.primary} />}
              {mode !== 'today' && <DayButton delta={-1} onPress={() => setDay(addDays(day, -1))} />}
              {mode === 'today' ? <AppText variant="subtitle" style={styles.dateText}>{formatDate(date)}</AppText> :
                <DatePicker value={day} onChange={setDay} />}
              {mode !== 'today' && <DayButton delta={1} onPress={() => setDay(addDays(day, 1))} />}
            </View>
            {mode !== 'today' && date !== isoDate(new Date()) &&
              <Button title={t('doctorTabs.today')} variant="secondary" onPress={() => setDay(new Date())} />}
            {patients && <Field icon="search-outline" label={t('doctor.search')} value={search} onChangeText={setSearch} />}
          </Card>
        </View>
        <View style={wide && styles.agenda}>
          {!enabled ? <Notice text={t('common.accessDenied')} /> :
            !query.isSuccess ? <Loading query={query} /> :
            !items?.length ? <Notice text={t(patients ? 'doctor.noPatients' : 'doctor.empty')} /> : (
              <Card style={styles.list}>
                {items.map((item, index) => {
                  const visitId = item.visit_id;
                  const action = visitId && item.patient_id ? (
                    <Pressable accessibilityRole="button"
                      onPress={() => router.push({
                        pathname: patients ? '/doctor/chart' : '/doctor/visit', params: { date, visitId },
                      })}
                      style={({ pressed }) => [styles.open, pressed && styles.pressed]}>
                      <AppText style={styles.openText}>{t(patients ? 'doctor.chart' : 'visits.open')}</AppText>
                      <Ionicons aria-hidden name="chevron-forward" color={colors.primary} size={16} />
                    </Pressable>
                  ) : null;
                  return (
                    <View key={item.slot.id} style={[styles.entry, index > 0 && styles.divider]}>
                      <View style={styles.info}>
                        <AppointmentInfo item={item} action={!wide && action} />
                      </View>
                      {wide && action}
                    </View>
                  );
                })}
              </Card>
            )}
        </View>
      </View>
    </Screen>
  );
}

function DayButton({ delta, onPress }: { delta: number; onPress: () => void }) {
  const { t } = useTranslation();
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={t(delta < 0 ? 'doctor.previous' : 'doctor.next')}
      onPress={onPress} style={({ pressed }) => [styles.iconButton, pressed && styles.pressed]}>
      <Ionicons name={delta < 0 ? 'chevron-back' : 'chevron-forward'} size={20} color={colors.text} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  layout: { gap: spacing.md },
  columns: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.xl },
  tools: { gap: spacing.md },
  side: { width: '34%', minWidth: 316 },
  row: { flexDirection: 'row', gap: spacing.sm, alignItems: 'center', minHeight: 44 },
  title: { flex: 1 },
  display: { fontSize: 42, lineHeight: 50, letterSpacing: -1.6 },
  refresh: { borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  iconButton: { width: 44, height: 44, borderRadius: radius.pill, alignItems: 'center', justifyContent: 'center' },
  pressed: { opacity: 0.65 },
  date: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border, paddingTop: spacing.sm,
  },
  today: { justifyContent: 'flex-start', gap: spacing.sm, paddingTop: spacing.md },
  dateText: { flexShrink: 1, fontVariant: ['tabular-nums'] },
  agenda: { flex: 1, minWidth: 0 },
  list: { paddingVertical: 0, gap: 0 },
  entry: { flexDirection: 'row', alignItems: 'center', paddingVertical: spacing.md, gap: spacing.sm },
  info: { flex: 1, minWidth: 0 },
  divider: { borderTopColor: colors.border, borderTopWidth: StyleSheet.hairlineWidth },
  open: {
    flexDirection: 'row', gap: spacing.xs, alignItems: 'center', justifyContent: 'center',
    maxWidth: '100%', minHeight: 44,
  },
  openText: { color: colors.primary, fontWeight: '600', fontSize: 15, flexShrink: 1 },
});
