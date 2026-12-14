import Ionicons from '@expo/vector-icons/Ionicons';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Switch, View } from 'react-native';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import type { components } from '@/api/schema';
import { addDays, formatDate, isoDate } from '@/domain/format';
import { AppText, Button, Card, Field, Notice } from '@/ui/components';
import { colors, radius, spacing } from '@/ui/theme';

import { DrugEditor } from '@/followup/DrugEditor';
import { drugPayload, type DrugForm } from '@/followup/drug';
import { useLanguage } from '@/followup/Provider';

import { type Doctor, useDoctorAction } from './data';
import { DatePicker } from './DatePicker';
import { ActionResult } from './ui';

type Task = components['schemas']['Task'];

/** Строки поля «Назначения» опубликованного протокола — только их сервер принимает на контроль. */
export function prescriptionLines(fields: Record<string, string>): string[] {
  const lines = (fields.prescriptions ?? '').split('\n').map(line => line.trim()).filter(Boolean);
  return [...new Set(lines)];
}

function useTracked(d: Doctor, visitId: string) {
  return useQuery({
    queryKey: [...d.key, 'follow-ups', visitId],
    queryFn: async () => {
      const tasks = await unwrap(api.GET('/api/v1/doctor/follow-ups', { params: { header: d.header } }));
      return tasks.filter(task => task.visit_id === visitId && task.is_current);
    },
  });
}

/**
 * Врач явно ставит назначение из опубликованного протокола на контроль:
 * первая дата, сколько раз и с каким интервалом, нужен ли результат.
 * Задачи появятся у пациента в «Плане лечения»; одна строка — одна серия задач.
 */
export function TrackPrescriptions({ d, visitId, fields }: { d: Doctor; visitId: string; fields: Record<string, string> }) {
  const { t } = useTranslation();
  const tracked = useTracked(d, visitId);
  const [open, setOpen] = useState<string>();
  const lines = prescriptionLines(fields);
  if (!d.can('care')) return null;
  return (
    <Card>
      <AppText variant="subtitle">{t('track.title')}</AppText>
      <AppText muted>{t('track.hint')}</AppText>
      {!lines.length && <Notice text={t('track.none')} />}
      {lines.map(line => {
        const series = tracked.data?.filter(task => task.prescription === line) ?? [];
        const active = open === line;
        return (
          <View key={line} style={styles.line}>
            <Pressable accessibilityRole="button" accessibilityState={{ expanded: active }}
              disabled={!tracked.isSuccess || series.length > 0}
              onPress={() => setOpen(active ? undefined : line)}
              style={({ pressed }) => [styles.row, pressed && styles.pressed]}>
              <Ionicons aria-hidden size={20}
                name={series.length ? 'checkmark-circle' : 'add-circle-outline'}
                color={series.length ? colors.primary : colors.textMuted} />
              <View style={styles.text}>
                <AppText>{line}</AppText>
                {series.length > 0 && <AppText variant="caption" muted>{summary(series, t)}</AppText>}
              </View>
              {!series.length && tracked.isSuccess &&
                <Ionicons aria-hidden size={18} name={active ? 'chevron-up' : 'chevron-down'} color={colors.textMuted} />}
            </Pressable>
            {active && <TrackForm d={d} visitId={visitId} prescription={line}
              onDone={() => setOpen(undefined)} />}
          </View>
        );
      })}
      {tracked.isError && <Notice tone="error" text={t('track.loadFailed')} />}
    </Card>
  );
}

function summary(series: Task[], t: ReturnType<typeof useTranslation>['t']) {
  const first = [...series].sort((a, b) => a.due_date.localeCompare(b.due_date))[0];
  return t('track.onControl', { date: formatDate(first.due_date), count: series.length });
}

function TrackForm({ d, visitId, prescription, onDone }: {
  d: Doctor; visitId: string; prescription: string; onDone: () => void;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const action = useDoctorAction();
  const [due, setDue] = useState(() => addDays(new Date(), 1));
  const [count, setCount] = useState('1');
  const [gap, setGap] = useState('1');
  const [requires, setRequires] = useState(false);
  const [local, setLocal] = useState<string>();
  const [done, setDone] = useState(false);
  const [medication, setMedication] = useState<DrugForm>(null);
  const { t: translate } = useLanguage();

  function submit() {
    const repeat_count = Number(count);
    const interval_days = Number(gap);
    if (isoDate(due) < isoDate(new Date())) return setLocal(t('track.past'));
    if (!Number.isInteger(repeat_count) || repeat_count < 1 || repeat_count > 90) return setLocal(t('track.count'));
    if (!Number.isInteger(interval_days) || interval_days < 1 || interval_days > 365) return setLocal(t('track.interval'));
    const drug = drugPayload(medication, translate);
    if (typeof drug === 'string') return setLocal(drug);
    setLocal(undefined);
    const body = { ...(drug ? { drug } : {}), prescription, due_date: isoDate(due), requires_result: requires, repeat_count, interval_days };
    void action.execute(async (key, checking) => {
      // После обрыва связи сначала смотрим, не поставлено ли уже назначение, и только потом повторяем.
      const already = checking && (await queryClient.fetchQuery({
        queryKey: [...d.key, 'follow-ups', visitId, 'check'],
        queryFn: () => unwrap(api.GET('/api/v1/doctor/follow-ups', { params: { header: d.header } })),
        staleTime: 0,
      })).some(task => task.visit_id === visitId && task.is_current && task.prescription === prescription);
      if (!already) {
        try {
          await unwrap(api.POST('/api/v1/doctor/visits/{visit_id}/tasks', {
            params: { header: { ...d.header, 'Idempotency-Key': key }, path: { visit_id: visitId } },
            body,
          }));
        } catch (error) {
          // 409: строку уже поставили на контроль (например, с другого устройства) — обновляем список.
          if (error instanceof ApiError && error.status === 409) {
            void queryClient.invalidateQueries({ queryKey: [...d.key, 'follow-ups'] });
          }
          throw error;
        }
      }
      setDone(true);
      await queryClient.invalidateQueries({ queryKey: [...d.key, 'follow-ups'] });
    });
  }

  if (done) return (
    <View style={styles.form}>
      <Notice text={t('track.done')} />
      <Button variant="secondary" title={t('track.close')} onPress={onDone} />
    </View>
  );
  const edit = (setter: (v: string) => void) => (v: string) => { setter(v.replace(/\D/g, '')); setLocal(undefined); action.clear(); };
  return (
    <View style={styles.form}>
      <AppText variant="caption" style={styles.label}>{t('track.first')}</AppText>
      <DatePicker value={due} onChange={value => { setDue(value); setLocal(undefined); }} />
      <View style={styles.columns}>
        <View style={styles.column}>
          <Field label={t('track.times')} value={count} onChangeText={edit(setCount)}
            keyboardType="number-pad" maxLength={2} editable={!action.locked} />
        </View>
        <View style={styles.column}>
          <Field label={t('track.every')} value={gap} onChangeText={edit(setGap)}
            keyboardType="number-pad" maxLength={3} editable={!action.locked} />
        </View>
      </View>
      <View style={styles.switch}>
        <AppText style={styles.text}>{t('track.result')}</AppText>
        <Switch value={requires} onValueChange={setRequires} disabled={action.locked}
          accessibilityLabel={t('track.result')}
          trackColor={{ true: colors.primary, false: colors.border }} />
      </View>
      {d.can('drug_scan') && <DrugEditor prescription={prescription} value={medication}
        disabled={action.locked} change={value => { setMedication(value); setLocal(undefined); action.clear(); }} />}
      {local && <Notice tone="error" text={local} />}
      <Button icon="alarm-outline" title={t('track.submit')} loading={action.busy} disabled={action.locked}
        onPress={submit} />
      {action.error instanceof ApiError && action.error.status === 409 ?
        <Notice tone="error" text={t('track.conflict')} /> : <ActionResult action={action} />}
    </View>
  );
}

const styles = StyleSheet.create({
  line: { borderTopWidth: 1, borderColor: colors.border },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, paddingVertical: 12, minHeight: 48 },
  pressed: { backgroundColor: colors.tint, borderRadius: radius.md },
  text: { flex: 1, gap: spacing.xs },
  form: { gap: spacing.md, paddingBottom: spacing.md },
  label: { fontWeight: '600' },
  columns: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  column: { flexGrow: 1, flexBasis: 140 },
  switch: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, minHeight: 48 },
});
