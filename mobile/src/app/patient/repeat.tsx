import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { PATIENT_DEMO } from '@/config';
import { formatDate } from '@/domain/format';
import { usePatient } from '@/patient/data';
import { Attachments, type Attachment } from '@/patient/extra/Attachments';
import { demoOrder, useDemoState } from '@/patient/extra/demo';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';

export default function Repeat() {
  const { t } = useTranslation();
  const patient = usePatient();
  const [details, setDetails] = useState(false);
  const [attaching, setAttaching] = useState(false);
  const [files, setFiles] = useState<Attachment[]>([]);
  const [result, setResult] = useDemoState<Attachment | null>('repeat-result', null);

  if (!patient.has('analyses')) return <Notice text={t('patient.noAccess')} />;
  if (!PATIENT_DEMO) return <Screen><Notice text={t('extra.noOrder')} /></Screen>;
  return (
    <Screen>
      <Notice text={t('extra.sampleData')} />
      <Card>
        <AppText variant="title">{t('extra.due', { date: formatDate(demoOrder.due) })}</AppText>
        <AppText>{t('extra.doctorA')} · {t('extra.ordered', { date: formatDate(demoOrder.date) })}</AppText>
        <Button variant="secondary" title={t('extra.order')} onPress={() => setDetails(!details)} />
        {details && <AppText>{t('extra.orderText')}</AppText>}
      </Card>
      {result ? (
        <Card>
          <AppText>{result.name}</AppText>
          <Notice text={t('extra.demoAttached')} />
        </Card>
      ) : attaching ? (
        <>
          <Notice text={t('extra.localOnly')} />
          <Attachments files={files} onChange={setFiles} multiple={false} />
          <Button title={t('extra.result')} disabled={!files.length} onPress={() => setResult(files[0])} />
          <Button variant="secondary" title={t('common.back')} onPress={() => setAttaching(false)} />
        </>
      ) : (
        <>
          <Notice text={t('extra.missing')} />
          <Button title={t('extra.chooseTime')} onPress={() => router.push('/patient/labs')} />
          <Button variant="secondary" title={t('extra.result')} onPress={() => setAttaching(true)} />
        </>
      )}
    </Screen>
  );
}
