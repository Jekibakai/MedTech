import { useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
import { Platform, Alert } from 'react-native';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import { formatDateTime, formatMoney } from '@/domain/format';
import {
  type PatientScope,
  type Slot,
  type Visit,
  fetchVisit,
  isUpcoming,
  scopeOf,
  usePatient,
  usePayments,
  useVisit,
} from '@/patient/data';
import { PayVisit } from '@/patient/PayVisit';
import { type SafeOperation, alternativesOf, useSafeSubmit } from '@/patient/safeSubmit';
import { SlotPicker } from '@/patient/SlotPicker';
import { Badge, QueryState, visitStatusKey } from '@/patient/ui';
import { AppText, Button, Card, InfoRow, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';

/** Операция ещё не применилась в МИС — submitSafely повторит её с тем же ключом. */
const NOT_APPLIED = new ApiError(404, 'not_found', 'not applied');

/** 3.4 Детали визита: врач, адрес, филиал, услуга, статус; отмена и перенос — по флагам МИС. */
export default function VisitDetails() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const patient = usePatient();
  const visit = useVisit(patient, id);

  return (
    <Screen>
      <QueryState query={visit}>
        {(data) => (
          <>
            <Card>
              <AppText variant="subtitle">{data.service}</AppText>
              <Badge text={t(`visits.status.${visitStatusKey(data.status)}`)} />
              <InfoRow label={t('visits.when')} value={formatDateTime(data.slot.start)} />
              <InfoRow label={t('visits.doctor')} value={data.doctor} />
              <InfoRow label={t('visits.clinic')} value={data.clinic} />
              <InfoRow label={t('visits.branch')} value={data.branch} />
              <InfoRow label={t('visits.address')} value={data.address} />
              <InfoRow label={t('visits.price')} value={formatMoney(data.slot.price)} />
            </Card>

            {data.status === 'completed' && patient.has('history') && (
              <Button
                variant="secondary"
                title={t('history.open')}
                onPress={() =>
                  router.push({ pathname: '/patient/history/[visitId]', params: { visitId: data.id } })
                }
              />
            )}

            {data.status !== 'cancelled' && patient.has('payments') && (
              <Payment visit={data} patient={patient} />
            )}

            {isUpcoming(data) && (
              <>
                <Button title={t('extra.intake')} onPress={() => router.push({
                  pathname: '/patient/intake', params: { id: data.id },
                })} />
                {data.can_reschedule && (
                  <Button variant="secondary" title={t('extra.wait')} onPress={() => router.push({
                    pathname: '/patient/earlier', params: { id: data.id },
                  })} />
                )}
                <Manage visit={data} patient={patient} />
              </>
            )}
          </>
        )}
      </QueryState>
    </Screen>
  );
}

/** Статус оплаты визита из МИС; если платежа нет — кнопка получения ссылки (3.10). */
function Payment({ visit, patient }: { visit: Visit; patient: PatientScope }) {
  const { t } = useTranslation();
  const payments = usePayments(patient);
  const payment = payments.data?.find((p) => p.visit_id === visit.id);
  if (!payments.isSuccess) return null;
  if (visit.slot.clinic_id === 'md') return <Button title={t('payments.open')} onPress={() => router.push('/patient/payments')} />;
  return (
    <Card>
      <AppText variant="subtitle">{t('payments.title')}</AppText>
      {payment ? (
        <>
          <Badge text={t(`payments.status.${payment.status}`)} />
          <InfoRow label={t('payments.amount')} value={formatMoney(payment.amount)} />
          <InfoRow label={t('payments.prepaid')} value={formatMoney(payment.prepaid)} />
          <Button
            variant="secondary"
            title={t('payments.open')}
            onPress={() => router.push('/patient/payments')}
          />
        </>
      ) : (
        <PayVisit patient={patient} visitId={visit.id} />
      )}
    </Card>
  );
}

function Manage({ visit, patient }: { visit: Visit; patient: PatientScope }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [rescheduling, setRescheduling] = useState(false);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const onSelect = useCallback((s: Slot | null) => setSlot(s), []);
  // Перенос — в том же филиале, что и визит: его расписание, его правила (права проверяет сервер).
  const branch = patient.options.find(
    (o) => o.clinicId === visit.slot.clinic_id && o.branchId === visit.slot.branch_id,
  );
  const visitScope = useMemo(() => (branch ? scopeOf(branch) : patient), [branch, patient]);

  const done = (message: string) => {
    void queryClient.invalidateQueries({ queryKey: ['patient'] });
    if(Platform.OS==='web')window.alert(message);else Alert.alert(message);
    router.back();
  };

  // После обрыва связи состояние берём из МИС: изменения нет — повтор с тем же ключом.
  const cancel = useSafeSubmit(
    useMemo<SafeOperation<Visit>>(
      () => ({
        create: (key) =>
          unwrap(
            api.POST('/api/v1/patient/visits/{visit_id}/cancel', {
              params: { header: { ...visitScope.headers, 'Idempotency-Key': key }, path: { visit_id: visit.id } },
            }),
          ),
        status: async () => {
          const current = await fetchVisit(visitScope, visit.id);
          if (current.status !== 'cancelled') throw NOT_APPLIED;
          return current;
        },
      }),
      [visitScope, visit.id],
    ),
  );

  const reschedule = useSafeSubmit(
    useMemo<SafeOperation<Visit>>(
      () => ({
        create: (key) =>
          unwrap(
            api.POST('/api/v1/patient/visits/{visit_id}/reschedule', {
              params: { header: { ...visitScope.headers, 'Idempotency-Key': key }, path: { visit_id: visit.id } },
              body: { slot_id: slot!.id },
            }),
          ),
        status: async () => {
          const current = await fetchVisit(visitScope, visit.id);
          if (current.slot.id !== slot!.id) throw NOT_APPLIED;
          return current;
        },
      }),
      [visitScope, visit.id, slot],
    ),
  );

  if (!visit.can_cancel && !visit.can_reschedule) {
    return (
      <Card>
        <AppText muted>{t('visits.changeByPhone')}</AppText>
      </Card>
    );
  }

  const confirmCancel = () => {
    const submit = async () => {
      if (await cancel.submit()) done(t('visits.cancelled'));
    };
    if (Platform.OS === 'web') {
      if (window.confirm(t('visits.cancelText'))) void submit();
      return;
    }
    Alert.alert(t('visits.cancelTitle'), t('visits.cancelText'), [
      { text: t('common.back'), style: 'cancel' },
      { text: t('visits.cancel'), style: 'destructive', onPress: submit },
    ]);
  };

  const submitReschedule = async () => {
    if (await reschedule.submit()) {
      done(t('visits.rescheduled'));
      return;
    }
    if (alternativesOf(reschedule.error) !== null) setRefreshKey((k) => k + 1);
  };

  const taken = alternativesOf(reschedule.error) !== null;

  return (
    <>
      {visit.can_reschedule && !rescheduling && (
        <Button variant="secondary" title={t('visits.reschedule')} onPress={() => setRescheduling(true)} />
      )}
      {rescheduling && (
        <Card>
          <AppText variant="subtitle">{t('visits.newTime')}</AppText>
          <SlotPicker
            patient={visitScope}
            serviceId={visit.slot.service_id}
            doctorId={visit.slot.doctor_id}
            slotId={slot?.id ?? null}
            onSelect={(s) => {
              // Новый слот — новое намерение, новый ключ.
              if (s?.id !== slot?.id) reschedule.renewKey();
              onSelect(s);
            }}
            refreshKey={refreshKey}
          />
          {taken && <Notice tone="error" text={t('booking.slotTaken')} />}
          {reschedule.error !== null && !taken && (
            <Notice
              tone="error"
              text={reschedule.uncertain ? t('safe.uncertain') : errorText(reschedule.error, t)}
            />
          )}
          <Button
            title={reschedule.uncertain ? t('safe.checkAndRetry') : t('visits.confirmReschedule')}
            disabled={!slot}
            loading={reschedule.pending}
            onPress={submitReschedule}
          />
        </Card>
      )}

      {visit.can_cancel && (
        <>
          {cancel.error !== null && (
            <Notice tone="error" text={cancel.uncertain ? t('safe.uncertain') : errorText(cancel.error, t)} />
          )}
          <Button
            variant="secondary"
            title={cancel.uncertain ? t('safe.checkAndRetry') : t('visits.cancel')}
            loading={cancel.pending}
            onPress={cancel.uncertain ? () => void cancel.submit().then((r) => r && done(t('visits.cancelled'))) : confirmCancel}
          />
        </>
      )}
    </>
  );
}
