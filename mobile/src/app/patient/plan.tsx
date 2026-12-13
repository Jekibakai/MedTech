import { useQuery } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { formatDate } from '@/domain/format';
import { pageHref } from '@/followup/Provider';
import { contextHeaders, usePatient } from '@/patient/data';
import { LinkCard, QueryState } from '@/patient/ui';
import { AppText, Card, Notice, Screen } from '@/ui/components';

/**
 * План по одному визиту (6.2): назначения конкретного врача и ссылка на его протокол.
 * Только опубликованные назначения текущей редакции — так отдаёт сервер.
 */
export default function PlanScreen() {
  const { t } = useTranslation();
  const { visitId, clinicId, branchId } = useLocalSearchParams<{ visitId?: string; clinicId?: string; branchId?: string }>();
  const patient = usePatient();
  const option = patient.options.find(o => o.clinicId === clinicId && o.branchId === branchId && o.branch.features.includes('care'));
  const plans = useQuery({
    queryKey: ['patient', patient.scope, 'plan', clinicId, visitId],
    queryFn: () => unwrap(api.GET('/api/v1/patient/plans', {
      params: { header: contextHeaders(option!), query: { visit_id: visitId } },
    })),
    enabled: option !== undefined && typeof visitId === 'string',
  });
  if (!option || typeof visitId !== 'string') return <Notice text={t('patient.noAccess')} />;
  return (
    <Screen>
      <QueryState query={plans} empty={t('extra.noPlans')} isEmpty={items => !items[0]?.tasks.length}>
        {([plan]) => {
          const first = plan.tasks[0];
          return (
            <>
              <Card>
                <AppText variant="title">{first.doctor_name}</AppText>
                <AppText>{first.clinic_name}</AppText>
                <AppText muted>{t('extra.ordered', { date: formatDate(first.published_at) })}</AppText>
              </Card>
              {patient.has('history') && (
                <LinkCard icon="document-text-outline" title={t('extra.protocol')}
                  onPress={() => router.push({ pathname: '/patient/history/[visitId]', params: { visitId } })} />
              )}
              {plan.tasks.map(task => (
                <LinkCard key={task.id} icon="checkbox-outline" title={task.prescription}
                  onPress={() => router.push(pageHref('patient', { name: 'task', id: task.id }))}>
                  <AppText muted>{t('extra.due', { date: formatDate(task.due_date) })}</AppText>
                </LinkCard>
              ))}
            </>
          );
        }}
      </QueryState>
    </Screen>
  );
}
