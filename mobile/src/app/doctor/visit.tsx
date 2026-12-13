import { useQuery } from '@tanstack/react-query';
import { router, useFocusEffect } from 'expo-router';
import { useCallback } from 'react';
import { pageHref, useLanguage } from '@/followup/Provider';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import { useDoctor, useDoctorAction, useVisit } from '@/doctor/data';
import { ActionResult, AppointmentInfo, Loading, Page, useStatus } from '@/doctor/ui';
import { AppText, Button, Card, Notice } from '@/ui/components';
import { spacing } from '@/ui/theme';

export default function VisitScreen() {
  const { t } = useTranslation();
  const d = useDoctor();
  const { schedule, visit, date } = useVisit(d);
  const action = useDoctorAction();
  const statusLabel = useStatus();
  const { t: tr } = useLanguage();
  const enabled = !!visit && d.can('chart') && d.can('schedule');
  const { data, refetch } = useQuery({
    queryKey: ['doctor', d.scope, 'support', visit?.visit_id],
    enabled,
    queryFn: () => unwrap(api.GET('/api/v1/doctor/visits/{visit_id}/support', {
      params: { header: d.header, path: { visit_id: visit!.visit_id } },
    })),
  });
  useFocusEffect(useCallback(() => { if (enabled) void refetch(); }, [enabled, refetch]));
  const pending = data?.questions.filter(q => q.outcome === 'open').length ?? 0;
  if (!d.can('schedule')) return <Page><Notice text={t('common.accessDenied')} /></Page>;
  if (!schedule.isSuccess) return <Page><Loading query={schedule} /></Page>;
  if (!visit) return <Page><Notice text={t('doctor.changed')} /></Page>;

  const visitId = visit.visit_id;
  const change = (status: string) => action.execute(async (key, checking) => {
    if (checking) {
      const current = await schedule.refetch({ throwOnError: true });
      const latest = current.data?.find(a => a.visit_id === visitId);
      if (!latest?.allowed_statuses.includes(status)) return;
    }
    try {
      await unwrap(api.PATCH('/api/v1/doctor/visits/{visit_id}/status', {
        params: { header: { ...d.header, 'Idempotency-Key': key }, path: { visit_id: visitId } },
        body: { status },
      }));
    } finally {
      await schedule.refetch();
      if (enabled) await refetch();
    }
  });
  return (
    <Page>
      <Card glow>
        <AppText muted>{[d.place.clinicName, d.place.branch.name].join(' · ')}</AppText>
        <AppointmentInfo item={visit} details />
      </Card>
      {enabled && <>
        {!!pending && <Notice text={tr(`До завершения приёма разберите вопросы пациента (${pending}).`,
          `Қабылдауды аяқтағанға дейін пациенттің сұрақтарын қараңыз (${pending}).`)} />}
        <Button variant="secondary" title={tr('Вопросы, самочувствие и задержка', 'Сұрақтар, көңіл-күй және кешігу')}
          onPress={() => router.push(pageHref('doctor', { name: 'stage6', visitId }))} />
      </>}
      {d.can('visit_status') && visit.allowed_statuses.length > 0 && (
        <View style={styles.actions}>
          <AppText variant="subtitle">{t('doctor.change')}</AppText>
          <View style={styles.options}>
            {visit.allowed_statuses.map(s => (
              <View key={s} style={styles.option}>
                <Button title={statusLabel(s)} variant="secondary" disabled={action.locked || (s === "completed" && pending > 0)} onPress={() => change(s)} />
              </View>
            ))}
          </View>
        </View>
      )}
      {action.error instanceof ApiError && action.error.status === 422 ?
        <Notice tone="error" text={t('doctor.changed')} /> : <ActionResult action={action} />}
      {d.can('chart') && <Button icon="folder-open-outline" title={t('doctor.chart')} disabled={action.locked}
        onPress={() => router.push({ pathname: '/doctor/chart', params: { date, visitId } })} />}
      {!d.can('chart') && d.can('protocols') && <Button icon="create-outline" title={t('doctor.start')} disabled={action.locked}
        onPress={() => router.push({ pathname: '/doctor/protocol', params: { date, visitId } })} />}
    </Page>
  );
}

const styles = StyleSheet.create({
  actions: { gap: spacing.md, paddingVertical: spacing.sm },
  options: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  option: { flexGrow: 1, flexBasis: 160 },
});
