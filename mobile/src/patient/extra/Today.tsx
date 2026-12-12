import { Ionicons } from '@expo/vector-icons';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, StyleSheet, Switch, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { PATIENT_DEMO } from '@/config';
import { formatDate, formatDateTime, isoDate } from '@/domain/format';
import { usePatient } from '@/patient/data';
import { LinkCard } from '@/patient/ui';
import { AppText, Button, Card, Field, Notice, Screen } from '@/ui/components';
import { colors, radius, spacing } from '@/ui/theme';

import { useDemoState } from './demo';
import { dailyPlans, samplePlans, validTime } from './plans';

type Times = Record<string, string>;
type Task = ReturnType<typeof dailyPlans>['tasks'][number];

function open(id: string) {
  router.push({ pathname: '/patient/plan', params: { id } });
}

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
  return (
    <Screen>
      <View style={styles.heading}>
        <AppText variant="title">{t('extra.today')}</AppText>
        <AppText muted variant="subtitle">{formatDate(day)}</AppText>
      </View>
      {PATIENT_DEMO && patient.has('history')
        ? <Timeline key={day} day={day} />
        : <Notice text={t('extra.noPlans')} />}
      {patient.has('analyses') && <LinkCard icon="repeat-outline" title={t('extra.repeat')} href="/patient/repeat" />}
    </Screen>
  );
}

function Timeline({ day }: { day: string }) {
  const { t } = useTranslation();
  const { tasks, next } = dailyPlans(day, samplePlans(day));
  const [done, setDone] = useDemoState<string[]>('tasks/' + day, ['central/morning']);
  const [times, setTimes] = useDemoState<Times>('reminders', {});
  const [edit, setEdit] = useState(false);
  const [saved, setSaved] = useState(false);
  const count = tasks.filter(task => done.includes(task.key)).length;
  const progress = t('extra.progress', { done: count, total: tasks.length });
  return (
    <>
      <Notice text={t('extra.sampleData')} />
      {!!tasks.length && (
        <Card glow>
          <AppText variant="subtitle">{progress}</AppText>
          <View style={styles.track} accessibilityRole="progressbar" accessibilityLabel={progress}
            aria-valuemin={0} aria-valuenow={count} aria-valuemax={tasks.length}
            accessibilityValue={{ min: 0, now: count, max: tasks.length }}>
            <View style={[styles.fill, { width: `${100 * count / tasks.length}%` }]} />
          </View>
          {tasks.map(task => {
            const checked = done.includes(task.key);
            const time = times[task.key];
            return (
              <View key={task.key} style={[styles.task, styles.entry]}>
                <Pressable accessibilityRole="checkbox" accessibilityState={{ checked }} aria-checked={checked}
                  accessibilityLabel={t(`extra.${task.title}`)} style={styles.check}
                  onPress={() => setDone(checked ? done.filter(k => k !== task.key) : [...done, task.key])}>
                  <Ionicons name={checked ? 'checkmark-circle' : 'ellipse-outline'} size={28} color={colors.primary} />
                </Pressable>
                <Pressable accessibilityRole="link" style={styles.description} onPress={() => open(task.plan.id)}>
                  <AppText variant="caption" style={styles.time}>{task.time}{time ? '  ·  ' + t('extra.reminder') + ' ' + time : ''}</AppText>
                  <AppText variant="subtitle" style={checked && styles.done}>{t(`extra.${task.title}`)}</AppText>
                  <AppText variant="caption" muted>{t(`extra.${task.plan.doctor}`)} · {t('extra.protocol')} ›</AppText>
                </Pressable>
              </View>
            );
          })}
        </Card>
      )}
      <AppText muted variant="caption">{t('extra.session')}</AppText>
      {saved && <Notice text={t('extra.saved')} />}
      {edit ? (
        <Settings tasks={tasks} times={times} close={() => setEdit(false)}
          save={value => { setTimes(value); setEdit(false); setSaved(true); }} />
      ) : (
        <Button icon="notifications-outline" variant="secondary" title={t('extra.remind')} onPress={() => { setSaved(false); setEdit(true); }} />
      )}
      <AppText variant="subtitle">{t('extra.next')}</AppText>
      {next.map(plan => (
        <LinkCard key={plan.id} icon="calendar-outline" title={formatDateTime(plan.followUp)} onPress={() => open(plan.id)}>
          <AppText>{t('extra.followUp')} · {t(`extra.${plan.doctor}`)}</AppText>
          <AppText muted>{t(`extra.${plan.clinic}`)}</AppText>
        </LinkCard>
      ))}
    </>
  );
}

function Settings({ tasks, times, save, close }: {
  tasks: Task[]; times: Times; save: (times: Times) => void; close: () => void;
}) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState(times);
  return (
    <Card>
      {tasks.map(task => {
        const label = t(`extra.${task.title}`);
        const time = draft[task.key];
        return (
          <View key={task.key}>
            <View style={styles.task}>
              <AppText style={styles.description}>{label}</AppText>
              <Switch trackColor={{ true: colors.primary, false: colors.border }}
                accessibilityLabel={label} value={time !== undefined} onValueChange={enabled => {
                const next = { ...draft };
                if (enabled) next[task.key] = task.time;
                else delete next[task.key];
                setDraft(next);
              }} />
            </View>
            {time !== undefined && <Field label={t('extra.reminder')} value={time} maxLength={5}
              error={validTime(time) ? undefined : t('extra.hours')}
              onChangeText={value => setDraft({ ...draft, [task.key]: value })} />}
          </View>
        );
      })}
      <Button title={t('common.save')} disabled={!Object.values(draft).every(validTime)} onPress={() => save(draft)} />
      <Button title={t('common.back')} variant="secondary" onPress={close} />
    </Card>
  );
}

const styles = StyleSheet.create({
  heading: { flexDirection: 'row', flexWrap: 'wrap', gap: 12, alignItems: 'baseline' },
  track: { height: 7, backgroundColor: colors.tint, borderRadius: radius.pill },
  fill: { height: 7, backgroundColor: colors.primary, borderRadius: radius.pill },
  entry: { borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.border, paddingTop: spacing.md },
  task: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  check: { width: 44, minHeight: 48, alignItems: 'center', justifyContent: 'center' },
  description: { flex: 1, gap: spacing.xs },
  time: { color: colors.primary, fontWeight: '700' },
  done: { textDecorationLine: 'line-through', color: colors.textMuted },
});
