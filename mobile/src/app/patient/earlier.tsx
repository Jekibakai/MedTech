import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { randomUUID } from 'expo-crypto';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, Switch, View } from 'react-native';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import { formatDateTime, formatTime } from '@/domain/format';
import { fetchVisit, isUpcoming, usePatient, useVisit, type Visit } from '@/patient/data';
import { activeOffer, type WaitlistEntry } from '@/patient/extra/care';
import { useSafeSubmit } from '@/patient/safeSubmit';
import { QueryState } from '@/patient/ui';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors } from '@/ui/theme';

/** Лист ожидания (6.3): очередь и предложения — на шлюзе, перенос — в МИС по ключу. */
export default function Earlier() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const patient = usePatient();
  if (!patient.has('booking') || typeof id !== 'string' || !id.trim()) {
    return <Notice text={t('patient.noAccess')} />;
  }
  return <VisitQueue key={id} id={id} />;
}

function waitlistKey(scope: string) {
  return ['patient', scope, 'waitlist'];
}

function VisitQueue({ id }: { id: string }) {
  const { t } = useTranslation();
  const patient = usePatient();
  const visit = useVisit(patient, id);
  const [moved, setMoved] = useState<Visit>();
  return (
    <Screen>
      {moved ? (
        <>
          <Notice text={t('visits.rescheduled')} />
          <VisitCard visit={moved} />
          <Button title={t('visits.open')} onPress={() => router.back()} />
        </>
      ) : (
        <QueryState query={visit}>
          {data => (data.id !== id || !data.can_reschedule || !isUpcoming(data)
            ? <Notice text={t('extra.expired')} />
            : <Queue visit={data} onMoved={setMoved} />)}
        </QueryState>
      )}
    </Screen>
  );
}

function Queue({ visit, onMoved }: { visit: Visit; onMoved: (v: Visit) => void }) {
  const { t } = useTranslation();
  const patient = usePatient();
  const client = useQueryClient();
  // Новый ключ — на каждую новую постановку: после выхода или смены условий старый не повторяем.
  const [joinKey, setJoinKey] = useState(() => randomUUID());
  const [notice, setNotice] = useState<string | null>(null);
  const [anyDoctor, setAnyDoctorValue] = useState(false);
  const setAnyDoctor = (value: boolean) => { setAnyDoctorValue(value); setJoinKey(randomUUID()); };
  const queue = useQuery({
    queryKey: waitlistKey(patient.scope),
    queryFn: () => unwrap(api.GET('/api/v1/patient/waitlist', { params: { header: patient.headers } })),
    // Предложение появляется, когда освободится время: шлюз проверяет МИС при каждом запросе.
    refetchInterval: 60000,
  });
  const entry = queue.data?.find(e => e.visit_id === visit.id && (e.status === 'waiting' || e.status === 'offered'));
  const join = useMutation({
    mutationFn: () => unwrap(api.POST('/api/v1/patient/waitlist', {
      params: { header: { ...patient.headers, 'Idempotency-Key': joinKey } },
      body: { visit_id: visit.id, any_doctor: anyDoctor },
    })),
    onSuccess: () => {
      setJoinKey(randomUUID());
      setNotice(null);
      return client.invalidateQueries({ queryKey: waitlistKey(patient.scope) });
    },
  });
  const leave = useMutation({
    mutationFn: (entryId: string) => unwrap(api.DELETE('/api/v1/patient/waitlist/{entry_id}', {
      params: { header: patient.headers, path: { entry_id: entryId } },
    })),
    onSuccess: () => {
      setJoinKey(randomUUID());
      return client.invalidateQueries({ queryKey: waitlistKey(patient.scope) });
    },
  });
  return (
    <>
      <AppText variant="subtitle">{t('extra.present')}</AppText>
      <VisitCard visit={visit} />
      <Notice text={t('extra.preserve')} />
      {notice && <Notice tone="error" text={notice} />}
      <QueryState query={queue}>
        {() => entry ? (
          <>
            {activeOffer(entry, queue.dataUpdatedAt)
              ? <Offer key={entry.offer!.id} entry={entry} visit={visit} onMoved={onMoved} onGone={setNotice} />
              : <AppText muted>{t('extra.waiting')}</AppText>}
            <Button variant="secondary" title={t('extra.leave')} loading={leave.isPending}
              onPress={() => leave.mutate(entry.id)} />
          </>
        ) : (
          <>
            <View style={styles.row}>
              <AppText style={styles.grow}>{t('extra.anyDoctor')}</AppText>
              <Switch accessibilityLabel={t('extra.anyDoctor')} value={anyDoctor} onValueChange={setAnyDoctor}
                trackColor={{ true: colors.primary, false: colors.border }} />
            </View>
            {join.error != null && <Notice tone="error" text={errorText(join.error, t)} />}
            <Button title={t('extra.join')} loading={join.isPending} onPress={() => join.mutate()} />
          </>
        )}
      </QueryState>
      <Button variant="secondary" title={t('extra.keep')} onPress={() => router.back()} />
    </>
  );
}

type OfferProps = {
  entry: WaitlistEntry;
  visit: Visit;
  onMoved: (v: Visit) => void;
  /** Предложение закрылось (время заняли, срок истёк): сообщение остаётся на экране очереди. */
  onGone: (message: string) => void;
};

function Offer({ entry, visit, onMoved, onGone }: OfferProps) {
  const { t } = useTranslation();
  const patient = usePatient();
  const client = useQueryClient();
  const offer = entry.offer!;
  const transfer = useSafeSubmit<Visit>({
    // После обрыва: перенос уже прошёл в МИС — визит стоит на предложенном времени.
    status: async () => {
      const current = await fetchVisit(patient, visit.id);
      if (current.slot.id === offer.slot_id) return current;
      throw new ApiError(404, 'not_found', 'not applied');
    },
    create: key => unwrap(api.POST('/api/v1/patient/waitlist/offers/{offer_id}/accept', {
      params: { header: { ...patient.headers, 'Idempotency-Key': key }, path: { offer_id: offer.id } },
    })),
  });
  const decline = useMutation({
    mutationFn: () => unwrap(api.POST('/api/v1/patient/waitlist/offers/{offer_id}/decline', {
      params: { header: patient.headers, path: { offer_id: offer.id } },
    })),
    onSuccess: () => client.invalidateQueries({ queryKey: waitlistKey(patient.scope) }),
  });
  const failed = transfer.error instanceof ApiError ? transfer.error : null;
  // 409 без slot_taken — срок предложения истёк или оно уже закрыто (state_conflict).
  const code = failed?.code === 'slot_taken' ? 'slot_taken' : failed?.status === 409 ? 'expired' : null;
  const kept = formatDateTime(entry.current_start);
  async function move() {
    const result = await transfer.submit();
    if (result) {
      onMoved(result);
      void client.invalidateQueries({ queryKey: ['patient'] });
    }
  }
  useEffect(() => {
    if (code === null) return;
    // Очередь сама предложит следующее время; прежняя запись не менялась.
    onGone(code === 'slot_taken' ? t('extra.takenKept', { date: kept }) : t('extra.offerExpired'));
    void client.invalidateQueries({ queryKey: waitlistKey(patient.scope) });
  }, [code, kept, onGone, t, client, patient.scope]);
  return (
    <Card glow>
      <AppText variant="title" style={{ color: colors.primary }}>{t('extra.earlier')}</AppText>
      <AppText>{t('extra.was')}: {formatDateTime(entry.current_start)}</AppText>
      <AppText variant="subtitle">{t('extra.becomes')}: {formatDateTime(offer.start)} · {offer.doctor}</AppText>
      <AppText muted variant="caption">{t('extra.answerUntil', { time: formatTime(offer.expires_at) })}</AppText>
      {transfer.error != null && (
        <Notice tone="error" text={code === 'slot_taken' ? t('extra.takenKept', { date: formatDateTime(entry.current_start) })
          : code === 'expired' ? t('extra.offerExpired')
            : transfer.uncertain ? t('safe.uncertain') : errorText(transfer.error, t)} />
      )}
      <Button title={transfer.uncertain ? t('safe.checkAndRetry') : t('extra.move')} loading={transfer.pending}
        disabled={decline.isPending} onPress={move} />
      <Button variant="secondary" title={t('extra.keepDate', { date: formatDateTime(entry.current_start) })}
        disabled={transfer.pending || transfer.uncertain} loading={decline.isPending} onPress={() => decline.mutate()} />
    </Card>
  );
}

function VisitCard({ visit }: { visit: Visit }) {
  return (
    <Card>
      <AppText variant="subtitle">{formatDateTime(visit.slot.start)}</AppText>
      <AppText>{visit.clinic} · {visit.branch}</AppText>
      <AppText muted>{visit.doctor} · {visit.service}</AppText>
    </Card>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  grow: { flex: 1 },
});
