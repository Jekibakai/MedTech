import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { PATIENT_DEMO } from '@/config';
import { formatDateTime } from '@/domain/format';
import { isUpcoming, usePatient, useVisit, type Visit } from '@/patient/data';
import { Attachments, type Attachment } from '@/patient/extra/Attachments';
import { useDemoState } from '@/patient/extra/demo';
import { Chips, QueryState } from '@/patient/ui';
import { AppText, Button, Card, Field, InfoRow, Notice, Screen } from '@/ui/components';

export default function Intake() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const { t } = useTranslation();
  const patient = usePatient();
  if (!patient.has('visits') || typeof id !== 'string' || !id.trim()) return <Notice text={t('patient.noAccess')} />;
  return <VisitForm key={id} id={id} />;
}

function VisitForm({ id }: { id: string }) {
  const { t } = useTranslation();
  const query = useVisit(usePatient(), id);
  return (
    <Screen>
      <QueryState query={query}>
        {visit => visit.id === id && isUpcoming(visit)
          ? <Form visit={visit} />
          : <Notice text={t('extra.closed')} />}
      </QueryState>
    </Screen>
  );
}

const fields = ['goal', 'complaints', 'allergies', 'medicines'] as const;

function Form({ visit }: { visit: Visit }) {
  const { t } = useTranslation();
  const empty = { goal: '', complaints: '', allergies: '', medicines: '' };
  const [submitted, submit] = useDemoState<{ values: typeof empty; files: Attachment[] } | null>(
    'intake/' + visit.id, null,
  );
  const [values, setValues] = useState(submitted?.values ?? empty);
  const [files, setFiles] = useState<Attachment[]>(submitted?.files ?? []);
  const [review, setReview] = useState(!!submitted);
  return (
    <>
      <Card>
        <AppText variant="subtitle">{visit.doctor}</AppText>
        <AppText>{visit.clinic} · {visit.branch} · {formatDateTime(visit.slot.start)}</AppText>
      </Card>
      <Notice text={t('extra.localOnly')} />
      {review ? (
        <>
          <Card>
            {fields.map(k => <InfoRow key={k} label={t(`extra.${k}`)} value={values[k].trim()} />)}
            <InfoRow label={t('files.attached')} value={files.map(f => f.name).join('\n')} />
          </Card>
          {submitted && <Notice text={t('extra.demoSaved')} />}
          {!PATIENT_DEMO && <Notice text={t('extra.noUpload')} />}
          <Button title={t('extra.edit')} variant="secondary" onPress={() => { setReview(false); submit(null); }} />
          <Button title={t('extra.toDoctor')} disabled={!!submitted || !PATIENT_DEMO}
            onPress={() => submit({ values, files })} />
        </>
      ) : (
        <>
          <Chips label={t('extra.goal')} value={values.goal} onChange={goal => setValues({ ...values, goal })}
            options={[t('extra.consult'), t('extra.testReview'), t('extra.followUp')].map(label => ({ label, value: label }))} />
          {fields.map(k => (
            <Field key={k} label={t(`extra.${k}`)} value={values[k]} multiline
              onChangeText={text => setValues({ ...values, [k]: text })} />
          ))}
          <Attachments files={files} onChange={setFiles} />
          <Button title={t('extra.review')} disabled={!values.goal.trim()} onPress={() => setReview(true)} />
        </>
      )}
    </>
  );
}
