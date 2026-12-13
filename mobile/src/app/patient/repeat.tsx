import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { formatDate } from '@/domain/format';
import { pageHref } from '@/followup/Provider';
import { clinicsWith, contextHeaders, usePatient } from '@/patient/data';
import type { CareTask } from '@/patient/extra/care';
import { QueryState } from '@/patient/ui';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';

/**
 * Контрольный анализ (6.6): назначения с результатом из всех клиник пациента. Напоминания
 * идут, пока результата нет; после подачи результата сервер их прекращает.
 */
export default function Repeat() {
  const { t } = useTranslation();
  const patient = usePatient();
  const clinics = clinicsWith(patient.options, 'care');
  const tasks = useQuery({
    queryKey: ['patient', patient.scope, 'control-tasks', clinics.map(c => c.clinicId).join(',')],
    queryFn: async () => {
      const lists = await Promise.all(clinics.map(c =>
        unwrap(api.GET('/api/v1/patient/tasks', { params: { header: contextHeaders(c) } }))));
      return lists.flat().filter(task => task.is_current && task.requires_result);
    },
    enabled: clinics.length > 0,
  });
  if (!clinics.length) return <Notice text={t('extra.noOrder')} />;
  return (
    <Screen>
      <QueryState query={tasks} empty={t('extra.noOrder')} isEmpty={items => !items.length}>
        {items => items.map(task => <ControlTask key={task.id} task={task} />)}
      </QueryState>
    </Screen>
  );
}

/** Текст статуса: «результат получен» — только когда он действительно у врача. */
function statusText(status: CareTask['status']) {
  switch (status) {
    case 'awaiting_result': return 'extra.markedNoResult';
    case 'clarification': return 'extra.doctorAsks';
    default: return 'extra.resultReceived';
  }
}

function ControlTask({ task }: { task: CareTask }) {
  const { t } = useTranslation();
  const patient = usePatient();
  const waiting = task.status === 'active';
  const self = !patient.context.child;
  return (
    <Card>
      <AppText variant="title">{t('extra.due', { date: formatDate(task.due_date) })}</AppText>
      <AppText>{task.prescription}</AppText>
      <AppText muted>{task.doctor_name} · {task.clinic_name} · {t('extra.ordered', { date: formatDate(task.published_at) })}</AppText>
      {waiting ? (
        <>
          <Notice text={t('extra.missing')} />
          {task.service_id && (
            <Button title={t('extra.chooseTime')}
              onPress={() => router.push({ pathname: '/patient/labs', params: { task: task.id, due: task.due_date } })} />
          )}
          {self && (
            <Button variant="secondary" title={t('extra.result')}
              onPress={() => router.push(pageHref('patient', { name: 'task', id: task.id }))} />
          )}
        </>
      ) : (
        <Notice text={t(statusText(task.status))} />
      )}
    </Card>
  );
}
