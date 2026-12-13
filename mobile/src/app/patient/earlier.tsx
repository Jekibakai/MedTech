import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import { formatDateTime, formatMoney } from '@/domain/format';
import { fetchVisit, isUpcoming, scopeOf, usePatient, useVisit, type Visit } from '@/patient/data';
import { earlier, sameTerms } from '@/patient/extra/guards';
import { preview, type Preview } from '@/patient/extra/schedule';
import { alternativesOf, useSafeSubmit } from '@/patient/safeSubmit';
import { QueryState } from '@/patient/ui';
import type { ContextOption } from '@/session/store';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors } from '@/ui/theme';

const waitPath = '/api/v1/patient/visits/{visit_id}/waitlist';
function waitParams(option: ContextOption, visit: Visit) {
  return { header: scopeOf(option).headers, path: { visit_id: visit.id } };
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
  const params = waitParams(option, visit);
  const query = useQuery({
    queryKey: ['patient', scopeOf(option).scope, 'earlier', visit.id, visit.slot.id],
    queryFn: async () => {
      const status = await unwrap(api.GET(waitPath, { params }));
      const offer = status.slot_id ? await preview(option, status.slot_id) : null;
      return { ...status, offer };
    },
    refetchInterval: q => q.state.data?.joined && !q.state.data.offer ? 30000 : false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    gcTime: 0,
  });
  const choice = useMutation({
    mutationFn: (join: boolean) => unwrap(api.PUT(waitPath, {
      params, body: { join, original_slot_id: visit.slot.id },
    })),
    onSuccess: async status => {
      if (status.joined) await query.refetch();
      else router.back();
    },
  });
  return (
    <>
      <AppText variant="subtitle">{t('extra.present')}</AppText>
      <Details data={visit} />
      <Notice text={t('extra.preserve')} />
      {choice.error && <Notice tone="error" text={errorText(choice.error, t)} />}
      <QueryState query={query}>
        {status => !status.joined ?
          <Button title={t('extra.join')} loading={choice.isPending} onPress={() => choice.mutate(true)} /> :
          status.offer ? (
            <>
              <Notice text={t('extra.offerTime', { minutes: Math.ceil(status.seconds_left / 60) })} />
              <Transfer {...props} key={status.offer.slot.id} offer={status.offer}
                refresh={() => query.refetch()} leave={() => choice.mutate(false)} leaving={choice.isPending} />
            </>
          ) : (
            <>
              <AppText muted>{t('extra.waiting')}</AppText>
              <Button title={t('extra.refresh')} loading={query.isFetching} onPress={() => query.refetch()} />
              <Button variant="secondary" title={t('extra.leave')} loading={choice.isPending} onPress={() => choice.mutate(false)} />
            </>
          )}
      </QueryState>
    </>
  );
}

function Transfer({ visit, option, offer, onMoved, refresh, leave, leaving }: Props & {
  offer: Preview; refresh: () => void; leave: () => void; leaving: boolean;
}) {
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
      const proposal = await unwrap(api.GET(waitPath, { params: waitParams(option, visit) }));
      if (proposal.slot_id !== offer.slot.id) throw new Error('changed');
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
      {taken || changed ? (
        <Button title={t('extra.refresh')} onPress={refresh} />
      ) : (
        <Button title={transfer.uncertain ? t('safe.checkAndRetry') : t('extra.move')} loading={transfer.pending} disabled={leaving} onPress={move} />
      )}
      <Button variant="secondary" title={t('extra.leave')} loading={leaving} disabled={transfer.pending || transfer.uncertain} onPress={leave} />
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
