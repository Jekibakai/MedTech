import { useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { formatDateTime, formatMoney } from '@/domain/format';
import { type Visit, scopeOf, usePatient } from '@/patient/data';
import { DuplicateCheck, useDuplicateCheck } from '@/patient/DuplicateCheck';
import { priced, sameTerms } from '@/patient/extra/guards';
import { type SafeOperation, alternativesOf, useSafeSubmit } from '@/patient/safeSubmit';
import { pageHref } from '@/followup/Provider';
import { switchContext } from '@/session/actions';
import { Chips, QueryState } from '@/patient/ui';
import { AppText, Button, Card, InfoRow, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';

/**
 * 3.3 Подтверждение записи. Слот перепроверяется прямо перед подтверждением;
 * 409 — свежие альтернативы в том же филиале; обрыв связи — повтор только после проверки
 * статуса в МИС с тем же Idempotency-Key (без дублей).
 */
export default function ConfirmBooking() {
  const { t } = useTranslation();
  const params = useLocalSearchParams<{ slotId: string; clinicId: string; branchId: string; source?: string }>();
  const patient = usePatient();
  const queryClient = useQueryClient();
  const option = patient.options.find(
    (o) => o.clinicId === params.clinicId && o.branchId === params.branchId && o.branch.features.includes('booking'),
  );
  const scope = useMemo(() => (option ? scopeOf(option) : null), [option]);
  const [slotId, setSlotId] = useState(params.slotId);
  const [switchFailed, setSwitchFailed] = useState(false);
  const [booked, setBooked] = useState<Visit | null>(null);

  const previewQuery = useMemo(
    () => ({
      queryKey: ['patient', scope?.scope, 'preview', slotId],
      queryFn: () =>
        unwrap(
          api.GET('/api/v1/patient/slots/{slot_id}', {
            params: { header: scope!.headers, path: { slot_id: slotId } },
          }),
        ),
    }),
    [scope, slotId],
  );
  const preview = useQuery({
    ...previewQuery,
    enabled: !!scope && typeof slotId === 'string' && !!slotId.trim() && !booked,
  });
  const quoted = preview.data;
  const needsPrice = params.source === 'chat' || params.source === 'labs';
  const missingPrice = needsPrice && !!quoted && !priced(quoted.slot.price);

  const operation = useMemo<SafeOperation<Visit>>(
    () => ({
      create: async (key) => {
        // Перепроверка слота прямо перед подтверждением: занят — 409 с альтернативами.
        const fresh = await queryClient.fetchQuery({ ...previewQuery, staleTime: 0 });
        if (!quoted || !sameTerms(quoted, fresh) || fresh.slot.id !== slotId ||
          fresh.slot.clinic_id !== option?.clinicId || fresh.slot.branch_id !== option.branchId ||
          (needsPrice && !priced(fresh.slot.price))) throw new Error('changed_terms');
        return unwrap(
          api.POST('/api/v1/patient/bookings/confirm', {
            params: { header: { ...scope!.headers, 'Idempotency-Key': key } },
            body: { slot_id: slotId },
          }),
        );
      },
      status: (key) =>
        unwrap(
          api.GET('/api/v1/patient/bookings/status', {
            params: { header: { ...scope!.headers, 'Idempotency-Key': key } },
          }),
        ),
    }),
    [queryClient, previewQuery, scope, slotId, quoted, option, needsPrice],
  );
  const booking = useSafeSubmit(operation);
  const check = useDuplicateCheck(scope, slotId, !!option?.branch.features.includes('compare_visits'),
    !!quoted && !booked && !booking.uncertain);
  const alternatives = booking.uncertain ? null : alternativesOf(booking.error) ?? alternativesOf(preview.error);

  if (!scope || typeof slotId !== 'string' || !slotId.trim()) {
    return (
      <Screen>
        <Notice tone="error" text={t('patient.noAccess')} />
      </Screen>
    );
  }

  if (booked) {
    return (
      <Screen>
        <AppText variant="title">{t('booking.done')}</AppText>
        <Card>
          <InfoRow label={t('visits.doctor')} value={booked.doctor} />
          <InfoRow label={t('visits.service')} value={booked.service} />
          <InfoRow label={t('visits.when')} value={formatDateTime(booked.slot.start)} />
          <InfoRow label={t('visits.clinic')} value={`${booked.clinic} · ${booked.branch}`} />
          <InfoRow label={t('visits.address')} value={booked.address} />
        </Card>
        {patient.context.clinicId === booked.slot.clinic_id ? (
          <Button title={t('visits.title')} onPress={() => router.replace('/patient/visits')} />
        ) : (
          <Button title={t('common.back')} onPress={() => router.back()} />
        )}
      </Screen>
    );
  }

  const chooseAlternative = (id: string) => {
    // Другой слот — новое намерение и новый ключ идемпотентности; расписание перечитываем.
    booking.renewKey();
    setSlotId(id);
    void queryClient.invalidateQueries({ queryKey: ['patient', scope.scope] });
  };

  const confirm = async () => {
    const visit = await booking.submit();
    if (!visit) return;
    setBooked(visit);
    // После записи слот уже занят. Его повторная проверка вернула бы ложный 409.
    void queryClient.invalidateQueries({
      queryKey: ['patient'],
      predicate: ({ queryKey }) => queryKey[2] !== 'preview',
    });
    void queryClient.invalidateQueries({ queryKey: previewQuery.queryKey, refetchType: 'none' });
  };

  return (
    <Screen>
      <Notice text={t('extra.bookSelf')} />
      {missingPrice && <Notice tone="error" text={t('extra.verify')} />}
      {alternatives ? (
        <Card>
          <Notice tone="error" text={t('booking.slotTaken')} />
          {alternatives.length > 0 ? (
            <Chips
              label={t('booking.alternatives')}
              options={alternatives.map((s) => ({ value: s.id, label: formatDateTime(s.start) }))}
              value={null}
              onChange={chooseAlternative}
            />
          ) : (
            <AppText muted>{t('booking.noAlternatives')}</AppText>
          )}
          <Button variant="secondary" title={t('booking.backToSchedule')} onPress={() => router.back()} />
        </Card>
      ) : (
        <QueryState query={preview}>
          {(data) => (
            <Card>
              <AppText variant="subtitle">{t('booking.checkDetails')}</AppText>
              <InfoRow label={t('visits.clinic')} value={data.clinic} />
              <InfoRow label={t('visits.branch')} value={data.branch} />
              <InfoRow label={t('visits.address')} value={data.address} />
              <InfoRow label={t('visits.doctor')} value={data.doctor} />
              <InfoRow label={t('visits.service')} value={data.service} />
              <InfoRow label={t('visits.when')} value={formatDateTime(data.slot.start)} />
              <InfoRow
                label={t('visits.duration')}
                value={t('visits.minutes', { count: data.slot.duration_minutes })}
              />
              <InfoRow label={t('visits.price')} value={formatMoney(data.slot.price)} />
            </Card>
          )}
        </QueryState>
      )}

      {quoted && !alternatives && !booking.uncertain && <DuplicateCheck check={check}
        dismiss={() => router.back()} move={async id => {
          if (!option) return;
          const { clinicId, branchId } = option;
          try {
            if (clinicId !== patient.context.clinicId || branchId !== patient.context.branchId)
              await switchContext({ role: 'patient', clinicId, branchId });
            router.push(pageHref('patient', { name: 'confirm', slotId, reschedule: id }));
          } catch {
            setSwitchFailed(true);
          }
        }} />}
      {switchFailed && <Notice tone="error" text={t('patient.noAccess')} />}
      {booking.error !== null && !alternatives && (
        <Notice tone="error" text={booking.uncertain ? t('safe.uncertain') :
          booking.error instanceof Error && booking.error.message === 'changed_terms'
            ? t('extra.changed') : errorText(booking.error, t)} />
      )}

      {!alternatives && (
        <Button
          title={booking.uncertain ? t('safe.checkAndRetry') : t('booking.confirm')}
          loading={booking.pending}
          disabled={!booking.uncertain && (!preview.isSuccess || missingPrice || !check.ready)}
          onPress={confirm}
        />
      )}
    </Screen>
  );
}
