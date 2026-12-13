import { Ionicons } from '@expo/vector-icons';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { randomUUID } from 'expo-crypto';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { formatDate, isoDate } from '@/domain/format';
import { pageHref } from '@/followup/Provider';
import { clinicsWith, contextHeaders, usePatient } from '@/patient/data';
import { LinkCard, QueryState } from '@/patient/ui';
import type { ContextOption } from '@/session/store';
import { AppText, Button, Card, Field, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors, spacing } from '@/ui/theme';

import { type CareTask, todayGroups } from './care';
import { validTime } from './plans';

/** Задача и контекст её клиники: отметка и напоминание уходят в клинику назначения. */
type Located = CareTask & { option: ContextOption };

/**
 * «Сегодня» (6.2): задачи всех действующих планов из всех клиник пациента, по врачам.
 * Отметка выполнения и время напоминания сохраняются в МИС; нажатие на задачу открывает
 * врача и исходное назначение. Напоминания приходят баннером, пока приложение открыто.
 */
export default function Today() {
  const { t } = useTranslation();
  const patient = usePatient();
  const [day, setDay] = useState(() => isoDate(new Date()));
  useFocusEffect(useCallback(() => {
    const update = () => setDay(isoDate(new Date()));
    update();
    const timer = setInterval(update, 60000);
    return () => clearInterval(timer);
  }, []));
  const clinics = clinicsWith(patient.options, 'care');
  return (
    <Screen>
      <View style={styles.heading}>
        <AppText variant="title">{t('extra.today')}</AppText>
        <AppText muted variant="subtitle">{formatDate(day)}</AppText>
      </View>
      {clinics.length ? <Timeline day={day} clinics={clinics} /> : <Notice text={t('extra.noPlans')} />}
      {patient.has('analyses') && <LinkCard icon="repeat-outline" title={t('extra.repeat')} href="/patient/repeat" />}
    </Screen>
  );
}

function useCare(clinics: ContextOption[]) {
  const patient = usePatient();
  return useQuery({
    queryKey: ['patient', patient.scope, 'care', clinics.map(c => c.clinicId).join(',')],
    queryFn: async () => {
      const [tasks, plans] = await Promise.all([
        Promise.all(clinics.map(async option =>
          (await unwrap(api.GET('/api/v1/patient/tasks', { params: { header: contextHeaders(option) } })))
            .map(task => ({ ...task, option })))),
        Promise.all(clinics.map(async option =>
          (await unwrap(api.GET('/api/v1/patient/plans', { params: { header: contextHeaders(option) } })))
            .map(plan => ({ ...plan, option })))),
      ]);
      return { tasks: tasks.flat(), plans: plans.flat() };
    },
  });
}

function Timeline({ day, clinics }: { day: string; clinics: ContextOption[] }) {
  const { t } = useTranslation();
  const care = useCare(clinics);
  return (
    <QueryState query={care}>
      {({ tasks, plans }) => {
        const groups = todayGroups(tasks, day);
        return (
          <>
            {!groups.length && <AppText muted>{t('extra.nothingToday')}</AppText>}
            {groups.map(group => (
              <Card key={group.key}>
                <AppText variant="subtitle">{group.doctor}</AppText>
                <AppText muted variant="caption">{group.clinic}</AppText>
                {group.tasks.map(task => <TaskRow key={task.id} task={task as Located} day={day} />)}
              </Card>
            ))}
            <AppText variant="subtitle">{t('extra.plans')}</AppText>
            {plans.filter(plan => plan.tasks.length).map(plan => {
              const first = plan.tasks[0];
              return (
                <LinkCard key={plan.visit_id} icon="document-text-outline"
                  title={`${first.doctor_name} · ${first.clinic_name}`}
                  onPress={() => router.push({
                    pathname: '/patient/plan',
                    params: { visitId: plan.visit_id, clinicId: plan.option.clinicId, branchId: plan.option.branchId },
                  })}>
                  <AppText muted>{t('extra.planTasks', { count: plan.tasks.length })}</AppText>
                </LinkCard>
              );
            })}
          </>
        );
      }}
    </QueryState>
  );
}

function TaskRow({ task, day }: { task: Located; day: string }) {
  const { t } = useTranslation();
  const client = useQueryClient();
  const patient = usePatient();
  const [editing, setEditing] = useState(false);
  const [time, setTime] = useState(task.reminder_time.slice(0, 5));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const headers = contextHeaders(task.option);
  // Отметка пациента — ещё не результат: зачёркиваем только закрытое врачом.
  const checked = task.status === 'completed' || task.status === 'pending_review';
  const marked = !checked && task.marked_at !== null;
  const overdue = task.queue === 'overdue';

  async function run(call: (key: string) => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await call(randomUUID());
      await client.invalidateQueries({ queryKey: ['patient', patient.scope, 'care'] });
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy(false);
    }
  }
  const complete = () => run(key => unwrap(api.POST('/api/v1/patient/tasks/{task_id}/completion', {
    params: { header: { ...headers, 'Idempotency-Key': key }, path: { task_id: task.id } },
  })));
  const saveTime = async (enabled: boolean) => {
    const done = await run(key => unwrap(api.POST('/api/v1/patient/tasks/{task_id}/reminders', {
      params: { header: { ...headers, 'Idempotency-Key': key }, path: { task_id: task.id } },
      body: { enabled, at: time },
    })));
    if (done) setEditing(false);
  };
  const label = task.prescription;
  return (
    <View style={styles.entry}>
      <View style={styles.task}>
        <Pressable accessibilityRole="checkbox" accessibilityState={{ checked, disabled: !task.can_complete || busy }}
          aria-checked={checked} accessibilityLabel={label} style={styles.check}
          disabled={!task.can_complete || busy} onPress={() => void complete()}>
          <Ionicons name={checked ? 'checkmark-circle' : marked ? 'time-outline' : 'ellipse-outline'} size={28} color={colors.primary} />
        </Pressable>
        <Pressable accessibilityRole="link" style={styles.description}
          onPress={() => router.push(pageHref('patient', { name: 'task', id: task.id }))}>
          <AppText variant="subtitle" style={checked && styles.done}>{label}</AppText>
          <AppText variant="caption" style={overdue ? styles.overdue : undefined}>
            {task.due_date === day ? t('extra.dueToday') : t('extra.due', { date: formatDate(task.due_date) })}
            {task.reminders_enabled ? '  ·  ' + t('extra.reminder') + ' ' + task.reminder_time.slice(0, 5) : ''}
          </AppText>
          {marked && <AppText variant="caption">{t('extra.markedNoResult')}</AppText>}
          <AppText variant="caption" muted>{t('extra.protocol')} ›</AppText>
        </Pressable>
        {!patient.context.child && (
          <Pressable accessibilityRole="button" accessibilityLabel={t('extra.remind')} style={styles.check}
            onPress={() => setEditing(!editing)}>
            <Ionicons name="notifications-outline" size={22} color={colors.primary} />
          </Pressable>
        )}
      </View>
      {editing && (
        <>
          <Field label={t('extra.reminder')} value={time} maxLength={5}
            error={validTime(time) ? undefined : t('extra.hours')} onChangeText={setTime} />
          <Button title={t('common.save')} loading={busy} disabled={!validTime(time)} onPress={() => void saveTime(true)} />
          {task.reminders_enabled && (
            <Button variant="secondary" title={t('extra.remindOff')} disabled={busy} onPress={() => void saveTime(false)} />
          )}
        </>
      )}
      {error != null && <Notice tone="error" text={errorText(error, t)} />}
    </View>
  );
}

const styles = StyleSheet.create({
  heading: { flexDirection: 'row', flexWrap: 'wrap', gap: 12, alignItems: 'baseline' },
  entry: { borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.border, paddingTop: spacing.md, gap: spacing.sm },
  task: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  check: { width: 44, minHeight: 48, alignItems: 'center', justifyContent: 'center' },
  description: { flex: 1, gap: spacing.xs },
  done: { textDecorationLine: 'line-through', color: colors.textMuted },
  overdue: { color: colors.danger, fontWeight: '700' },
});
