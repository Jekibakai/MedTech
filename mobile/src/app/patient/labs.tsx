import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useCallback, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { PATIENT_DEMO } from '@/config';
import { formatDate, formatMoney } from '@/domain/format';
import { clinicsWith, contextHeaders, scopeOf, usePatient, type Slot } from '@/patient/data';
import { demoOrder } from '@/patient/extra/demo';
import { priced } from '@/patient/extra/guards';
import { providers } from '@/patient/extra/schedule';
import { SlotPicker } from '@/patient/SlotPicker';
import { LinkCard, QueryState } from '@/patient/ui';
import type { ContextOption } from '@/session/store';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';

type Lab = Awaited<ReturnType<typeof providers>>[number];

async function visitedLabs(options: ContextOption[]) {
  const visited = await Promise.all(clinicsWith(options, 'visits').map(async clinic => {
    const visits = await unwrap(api.GET('/api/v1/patient/visits', {
      params: { header: contextHeaders(clinic), query: { status: 'completed' } },
    }));
    return visits.some(v => v.status === 'completed' && v.slot.clinic_id === clinic.clinicId)
      ? clinic.clinicId : null;
  }));
  const branches = options.filter(o => visited.includes(o.clinicId) && o.branch.features.includes('booking'));
  const labs = await Promise.all(branches.map(o => providers(o, 'анализ')));
  return labs.flat().sort((a, b) => Number(a.service.price ?? Infinity) - Number(b.service.price ?? Infinity));
}

function labId({ option, service, doctor }: Lab) {
  return [option.clinicId, option.branchId, service.id, doctor.id].join('/');
}

export default function Labs() {
  const { t } = useTranslation();
  const patient = usePatient();
  const [selected, setSelected] = useState('');
  const allowed = PATIENT_DEMO && patient.has('analyses');
  const labs = useQuery({
    queryKey: ['patient', patient.scope, 'visited-labs'],
    queryFn: () => visitedLabs(patient.options),
    enabled: allowed,
  });
  if (!allowed) return <Notice text={t('patient.noAccess')} />;
  return (
    <Screen>
      <Notice text={t('extra.realBooking')} />
      <AppText>{t('extra.due', { date: formatDate(demoOrder.due) })}</AppText>
      <AppText variant="subtitle">{t('extra.visited')}</AppText>
      <QueryState query={labs} empty={t('extra.noLabs')} isEmpty={items => !items.length}>
        {items => {
          const lab = items.find(l => labId(l) === selected);
          if (lab) return <ChooseTime key={selected} lab={lab} back={() => setSelected('')} />;
          return items.map(l => (
            <LinkCard key={labId(l)} title={l.option.clinicName + ' · ' + l.option.branch.name}
              onPress={() => setSelected(labId(l))}>
              <AppText>{l.service.name} · {formatMoney(l.service.price) ?? t('booking.priceUnknown')}</AppText>
              <AppText muted>{l.option.branch.address}</AppText>
            </LinkCard>
          ));
        }}
      </QueryState>
    </Screen>
  );
}

function ChooseTime({ lab, back }: { lab: Lab; back: () => void }) {
  const { t } = useTranslation();
  const { service, doctor, option } = lab;
  const [slot, setSlot] = useState<Slot | null>(null);
  const onSelect = useCallback((s: Slot | null) => setSlot(s), []);
  return (
    <>
      <Card>
        <AppText variant="subtitle">{option.clinicName} · {option.branch.name}</AppText>
        <AppText>{service.name} · {doctor.name}</AppText>
        <AppText>{formatMoney(slot ? slot.price : service.price) ?? t('booking.priceUnknown')}</AppText>
      </Card>
      <SlotPicker patient={scopeOf(option)} serviceId={service.id} doctorId={doctor.id}
        slotId={slot?.id ?? null} onSelect={onSelect} />
      {slot && slot.start.slice(0, 10) > demoOrder.due && <Notice text={t('extra.afterDue')} />}
      {slot && !priced(slot.price) && <Notice text={t('extra.verify')} />}
      <Button title={t('booking.next')} disabled={!slot || !priced(slot.price)} onPress={() => slot && router.push({
        pathname: '/patient/booking/confirm',
        params: { slotId: slot.id, clinicId: option.clinicId, branchId: option.branchId, source: 'labs' },
      })} />
      <Button variant="secondary" title={t('common.back')} onPress={back} />
    </>
  );
}
