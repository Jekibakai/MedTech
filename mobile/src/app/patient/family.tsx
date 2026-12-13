import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import type { components } from '@/api/schema';
import { formatDate, formatDateTime, formatMoney } from '@/domain/format';
import { usePatient, type PatientScope, type Visit } from '@/patient/data';
import { allowedChild, type Child } from '@/patient/extra/family';
import { sameTerms } from '@/patient/extra/guards';
import type { Preview } from '@/patient/extra/schedule';
import { useSafeSubmit } from '@/patient/safeSubmit';
import { Badge, Chips, LinkCard, QueryState } from '@/patient/ui';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';

const childPath = '/api/v1/patient/family/{child_id}';
const bookingPath = '/api/v1/patient/family/{child_id}/booking';

export default function Family() {
  const patient = usePatient();
  const { t } = useTranslation();
  const profiles = useQuery({
    queryKey: ['patient', patient.scope, 'family'],
    queryFn: () => unwrap(api.GET('/api/v1/patient/family', { params: { header: patient.headers } })),
    enabled: patient.has('visits'),
    gcTime: 0,
  });
  if (!patient.has('visits')) return <Notice text={t('patient.noAccess')} />;
  return <Screen>
    <QueryState query={profiles}>{items =>
      <Profiles key={patient.scope} items={items} patient={patient} />}
    </QueryState>
  </Screen>;
}

function Profiles({ items, patient }: { items: Child[]; patient: PatientScope }) {
  const { t } = useTranslation();
  const [selected, setSelected] = useState('self');
  const child = allowedChild(items, selected);
  return <>
    <AppText variant="subtitle">{t('extra.switch')}</AppText>
    <Chips label={t('extra.switch')} value={selected} onChange={setSelected}
      options={[{ value: 'self', label: t('extra.self') }, ...items.filter(p => p.verified)
        .map(p => ({ value: p.id, label: p.name }))]} />
    {child ? <>
      <Card glow>
        <AppText variant="title">{child.name}</AppText>
        <AppText>{patient.current?.clinicName} · {patient.current?.branch.name}</AppText>
        <Badge text={t('extra.granted')} />
      </Card>
      <ChildProfile key={child.id} child={child} patient={patient} />
      <Button title={t('extra.backSelf')} onPress={() => setSelected('self')} />
    </> : <>
      <LinkCard icon="calendar-outline" title={t('extra.bookSelf')} href="/patient/booking" />
      <LinkCard icon="document-text-outline" title={t('extra.recordsSelf')} href="/patient/records" />
      {!items.length && <Notice text={t('extra.familyUnavailable')} />}
      {items.filter(p => !p.verified).map(p => <Card key={p.id}>
        <AppText>{p.name}</AppText>
        <AppText muted>{t('extra.pendingRights')}</AppText>
      </Card>)}
    </>}
  </>;
}

function ChildProfile({ child, patient }: { child: Child; patient: PatientScope }) {
  const { t } = useTranslation();
  const cache = useQueryClient();
  const [selected, select] = useState<Preview>();
  const [document, open] = useState<string>();
  const [booked, setBooked] = useState<Visit>();
  const params = { header: patient.headers, path: { child_id: child.id } };
  const read = () => unwrap(api.GET(childPath, { params }));
  const queryKey = ['patient', patient.scope, 'family', child.id];
  const summary = useQuery({ queryKey, queryFn: read, gcTime: 0, refetchInterval: 30000 });
  const action = useSafeSubmit<Visit>({
    status: key => unwrap(api.GET(bookingPath, {
      params: { ...params, header: { ...params.header, 'Idempotency-Key': key } },
    })),
    create: async key => {
      const current = await read();
      const fresh = current.slots.find(p => p.slot.id === selected?.slot.id);
      if (!fresh || !selected || !sameTerms(fresh, selected)) {
        cache.setQueryData(queryKey, current);
        throw Error('changed');
      }
      return unwrap(api.POST(bookingPath, {
        params: { ...params, header: { ...params.header, 'Idempotency-Key': key } },
        body: { slot_id: fresh.slot.id },
      }));
    },
  });
  async function submit() {
    const result = await action.submit();
    if (!result) return;
    setBooked(result);
    select(undefined);
    action.renewKey();
    void cache.invalidateQueries({ queryKey: ['patient'] });
  }
  return <QueryState query={summary}>{data => <>
    <AppText variant="subtitle">{t('extra.childRecords', { name: child.name })}</AppText>
    {data.documents.map(doc => <Card key={doc.id}>
      <LinkCard title={doc.name} icon="document-outline" onPress={() => open(document === doc.id ? undefined : doc.id)}>
        <AppText muted>{formatDate(doc.date)}</AppText>
      </LinkCard>
      {document === doc.id && <ChildDocument patient={patient} child={child} doc={doc} />}
    </Card>)}
    <AppText variant="subtitle">{t('extra.childBooking', { name: child.name })}</AppText>
    {booked && <Notice text={t('booking.done') + ' · ' + child.name + ' · ' + formatDateTime(booked.slot.start)} />}
    {data.appointments.map(v => <Card key={v.id}>
      <AppText>{formatDateTime(v.slot.start)} · {v.service}</AppText>
      <AppText>{v.doctor} · {v.branch}</AppText>
    </Card>)}
    {!action.uncertain && !action.pending && <Chips label={t('booking.time')} value={selected?.slot.id ?? null}
      onChange={id => { action.renewKey(); select(data.slots.find(p => p.slot.id === id)); setBooked(undefined); }}
      options={data.slots.map(p => ({ value: p.slot.id, label: formatDateTime(p.slot.start),
        detail: [p.service, p.doctor, formatMoney(p.slot.price)].join(' · ') }))} />}
    {selected && <Card>
      <AppText variant="subtitle">{child.name} · {formatDateTime(selected.slot.start)}</AppText>
      <AppText>{selected.doctor} · {selected.service} · {formatMoney(selected.slot.price)}</AppText>
      <AppText muted>{selected.clinic} · {selected.branch} · {selected.address}</AppText>
      {action.error != null && <Notice tone="error" text={action.uncertain ? t('safe.uncertain') :
        action.error instanceof Error && action.error.message === 'changed' ? t('extra.changed') : errorText(action.error, t)} />}
      <Button title={action.uncertain ? t('safe.checkAndRetry') : t('booking.confirm')} loading={action.pending} onPress={submit} />
    </Card>}
  </>}</QueryState>;
}

function ChildDocument({ patient, child, doc }: {
  patient: PatientScope; child: Child; doc: components['schemas']['Document'];
}) {
  const query = useQuery({
    queryKey: ['patient', patient.scope, 'family', child.id, 'document', doc.id],
    queryFn: () => unwrap(api.GET('/api/v1/patient/family/{child_id}/documents/{document_id}', {
      params: { header: patient.headers, path: { child_id: child.id, document_id: doc.id } },
    })),
    gcTime: 0,
  });
  return <QueryState query={query}>{text => <AppText>{text}</AppText>}</QueryState>;
}
