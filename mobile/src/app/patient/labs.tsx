import { useQuery } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { formatDate, formatDateTime, formatMoney } from '@/domain/format';
import { clinicsWith, contextHeaders, usePatient } from '@/patient/data';
import { compareOptions, type ServiceOption } from '@/patient/extra/care';
import { QueryState } from '@/patient/ui';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';

const TIMES_SHOWN = 3;

/**
 * Где сдать контрольный анализ (6.6): клиники, где пациент уже был и может записаться.
 * Каждая клиника — отдельный запрос в её контексте: права проверяются по клинике,
 * цены разных клиник только показываются рядом, не складываются. Время перепроверяется
 * на экране подтверждения записи.
 */
export default function Labs() {
  const { t } = useTranslation();
  const { task, due } = useLocalSearchParams<{ task?: string; due?: string }>();
  const patient = usePatient();
  const clinics = clinicsWith(patient.options, 'booking');
  const options = useQuery({
    queryKey: ['patient', patient.scope, 'task-options', task],
    queryFn: async () => {
      const taskId = task as string;
      const lists = await Promise.allSettled(clinics.map(c =>
        unwrap(api.GET('/api/v1/patient/tasks/{task_id}/options', {
          params: { header: contextHeaders(c), path: { task_id: taskId } },
        }))));
      // Клиника без нужной услуги или прав отвечает отказом — показываем остальные.
      const found = lists.flatMap(r => (r.status === 'fulfilled' ? r.value : []));
      if (!found.length && lists.every(r => r.status === 'rejected')) throw (lists[0] as PromiseRejectedResult).reason;
      return compareOptions(found);
    },
    enabled: typeof task === 'string' && clinics.length > 0,
  });
  if (typeof task !== 'string' || !clinics.length) return <Notice text={t('patient.noAccess')} />;
  return (
    <Screen>
      {due && <AppText>{t('extra.due', { date: formatDate(due) })}</AppText>}
      <AppText variant="subtitle">{t('extra.visited')}</AppText>
      <QueryState query={options} empty={t('extra.noLabs')} isEmpty={items => !items.length}>
        {items => items.map(option => (
          <Choice key={`${option.branch_id}/${option.service_id}/${option.price}`} option={option} due={due} />
        ))}
      </QueryState>
    </Screen>
  );
}

function Choice({ option, due }: { option: ServiceOption; due?: string }) {
  const { t } = useTranslation();
  const price = formatMoney(option.price);
  return (
    <Card>
      <AppText variant="subtitle">{option.clinic} · {option.branch}</AppText>
      <AppText muted>{option.address}</AppText>
      <AppText>{price ?? t('extra.verify')}</AppText>
      {option.slot_ids.slice(0, TIMES_SHOWN).map((slotId, index) => {
        const start = option.starts[index];
        if (start === undefined) return null;
        const late = due !== undefined && start.slice(0, 10) > due;
        return (
          <Button key={slotId} variant="secondary"
            title={formatDateTime(start) + (late ? ' · ' + t('extra.afterDue') : '')}
            // Без цены из МИС записываться нельзя — только через администратора.
            disabled={price === null}
            onPress={() => router.push({
              pathname: '/patient/booking/confirm',
              params: { slotId, clinicId: option.clinic_id, branchId: option.branch_id, source: 'labs' },
            })} />
        );
      })}
    </Card>
  );
}
