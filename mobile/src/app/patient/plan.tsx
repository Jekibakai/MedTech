import { useLocalSearchParams } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { PATIENT_DEMO } from '@/config';
import { formatDate, isoDate } from '@/domain/format';
import { usePatient } from '@/patient/data';
import { samplePlans } from '@/patient/extra/plans';
import { AppText, Card, InfoRow, Notice, Screen } from '@/ui/components';

export default function PlanScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const patient = usePatient();
  const plan = samplePlans(isoDate(new Date())).find(p => p.id === id && p.active && p.published);
  if (!PATIENT_DEMO || !plan || !patient.has('history')) return <Notice text={t('patient.noAccess')} />;
  return (
    <Screen>
      <Notice text={t('extra.sampleData')} />
      <Card>
        <AppText variant="title">{t(`extra.${plan.doctor}`)}</AppText>
        <AppText>{t(`extra.${plan.clinic}`)}</AppText>
        <InfoRow label={t('extra.ordered', { date: formatDate(plan.date) })} value={t(`extra.${plan.source}`)} />
      </Card>
      {plan.tasks.map(task => <AppText key={task.id}>{task.time} · {t(`extra.${task.title}`)}</AppText>)}
    </Screen>
  );
}
