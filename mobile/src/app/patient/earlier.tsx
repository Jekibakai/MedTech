import { useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import { formatDateTime, formatMoney, isoDate } from '@/domain/format';
import { fetchVisit, isUpcoming, scopeOf, usePatient, useVisit, type Visit } from '@/patient/data';
import { earlier, sameTerms } from '@/patient/extra/guards';
import { dates, preview, times, type Preview } from '@/patient/extra/schedule';
import { alternativesOf, useSafeSubmit } from '@/patient/safeSubmit';
import { QueryState } from '@/patient/ui';
import type { ContextOption } from '@/session/store';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors } from '@/ui/theme';

async function findEarlier(visit: Visit, option: ContextOption) {
  const { doctor_id, service_id, start } = visit.slot;
  const available = await dates(option, service_id, doctor_id, isoDate(new Date()), start.slice(0, 10));
  for (const date of [...available].sort()) {
    const slots = await times(option, service_id, doctor_id, date);
    const first = slots.filter(s => earlier(visit, s, Date.now())).sort((a, b) => a.start.localeCompare(b.start))[0];
    if (first) return preview(option, first.id);
  }
  return null;
}

export default function Earlier() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const patient = usePatient();
  if (!patient.has('visits') || typeof id !== 'string' || !id.trim()) return <Notice text={t('patient.noAccess')} />;
  return <VisitOffer key={id} id={id} />;
}

function VisitOffer({ id }: { id: string }) {
  const { t } = useTranslation();
  const patient = usePatient();
  const visit = useVisit(patient, id);
  const [moved, setMoved] = useState<Visit>();
  return (
    <Screen>
      {moved ? (
        <>
          <Notice text={t('visits.rescheduled')} />
          <Details data={moved} />
          <Button title={t('visits.open')} onPress={() => router.back()} />
        </>
      ) : (
        <QueryState query={visit}>
          {data => {
            const option = patient.options.find(o => o.branchId === data.slot.branch_id &&
              o.clinicId === data.slot.clinic_id && o.branch.features.includes('booking'));
            if (!option || data.id !== id || !data.can_reschedule || !isUpcoming(data)) {
              return <Notice text={t('extra.expired')} />;
            }
            return <Search key={data.slot.id} visit={data} option={option} onMoved={setMoved} />;
          }}
        </QueryState>
      )}
    </Screen>
  );
}

type Props = { visit: Visit; option: ContextOption; onMoved: (v: Visit) => void };

function Search(props: Props) {
  const { t } = useTranslation();
  const { visit, option } = props;
  const [looking, setLooking] = useState(false);
  const query = useQuery({
    queryKey: ['patient', scopeOf(option).scope, 'earlier', visit.id, visit.slot.id],
    queryFn: () => findEarlier(visit, option),
    enabled: looking,
    refetchInterval: q => q.state.data === null ? 60000 : false,
    refetchOnReconnect: false,
    refetchOnWindowFocus: false,
    gcTime: 0,
  });
  return (
    <>
      <AppText variant="subtitle">{t('extra.present')}</AppText>
      <Details data={visit} />
      <Notice text={t('extra.preserve')} />
      {!looking ? <Button title={t('extra.join')} onPress={() => setLooking(true)} /> : (
        <QueryState query={query}>
          {offer => offer ? (
            <Transfer {...props} key={offer.slot.id} offer={offer} refresh={() => query.refetch()} />
          ) : (
            <>
              <AppText muted>{t('extra.waiting')}</AppText>
              <Button title={t('extra.refresh')} loading={query.isFetching} onPress={() => query.refetch()} />
              <Button variant="secondary" title={t('extra.keep')} onPress={() => router.back()} />
            </>
          )}
        </QueryState>
      )}
    </>
  );
}

function Transfer({ visit, option, offer, onMoved, refresh }: Props & { offer: Preview; refresh: () => void }) {
  const { t } = useTranslation();
  const client = useQueryClient();
  const scope = scopeOf(option);
  const read = () => fetchVisit(scope, visit.id);
  const transfer = useSafeSubmit<Visit>({
    status: async () => {
      const current = await read();
      if (current.slot.id === offer.slot.id && isUpcoming(current)) return current;
      if (current.slot.id !== visit.slot.id) throw new Error('changed');
      throw new ApiError(404, 'not_found', 'not applied');
    },
    create: async key => {
      const current = await read();
      if (current.slot.id !== visit.slot.id || !earlier(current, offer.slot, Date.now())) throw new Error('changed');
      const fresh = await preview(option, offer.slot.id);
      if (!sameTerms(fresh, offer)) throw new Error('changed');
      return unwrap(api.POST('/api/v1/patient/visits/{visit_id}/reschedule', {
        params: { header: { ...scope.headers, 'Idempotency-Key': key }, path: { visit_id: visit.id } },
        body: { slot_id: fresh.slot.id },
      }));
    },
  });

  const taken = alternativesOf(transfer.error) !== null;
  const changed = transfer.error instanceof Error && transfer.error.message === 'changed';
  async function move() {
    const result = await transfer.submit();
    if (!result) return;
    onMoved(result);
    void client.invalidateQueries({ queryKey: ['patient'] });
  }
  return (
    <>
      {!taken && !changed && (
        <>
          <AppText variant="title" style={{ color: colors.primary }}>{t('extra.earlier')}</AppText>
          <Details data={offer} />
        </>
      )}
      {transfer.error != null && <Notice tone="error" text={taken ? t('booking.slotTaken') : changed ? t('extra.expired') :
        transfer.uncertain ? t('safe.uncertain') : errorText(transfer.error, t)} />}
      {taken ? (
        <Button title={t('extra.refresh')} onPress={refresh} />
      ) : !changed && (
        <Button title={transfer.uncertain ? t('safe.checkAndRetry') : t('extra.move')} loading={transfer.pending} onPress={move} />
      )}
      <Button variant="secondary" title={t('extra.keep')} disabled={transfer.pending || transfer.uncertain} onPress={() => router.back()} />
    </>
  );
}

function Details({ data }: { data: Preview }) {
  const { t } = useTranslation();
  return (
    <Card>
      <AppText variant="subtitle">{formatDateTime(data.slot.start)} · {formatMoney(data.slot.price) ?? t('booking.priceUnknown')}</AppText>
      <AppText>{data.clinic} · {data.branch}</AppText>
      <AppText muted>{data.doctor} · {data.service}</AppText>
    </Card>
  );
}
