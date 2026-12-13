import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { formatTime } from '@/domain/format';
import { isUpcoming, usePatient, useVisits } from '@/patient/data';
import { Badge, LinkCard, PlaceLine, QueryState, visitStatusKey } from '@/patient/ui';
import { AppText, Screen, Segmented } from '@/ui/components';

type Tab = 'upcoming' | 'past';

/** 3.4 Визиты: предстоящие и прошедшие, у каждого — клиника, филиал, дата. */
export default function VisitsScreen() {
  const { t } = useTranslation();
  const patient = usePatient();
  const visits = useVisits(patient);
  const [tab, setTab] = useState<Tab>('upcoming');
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(timer);
  }, []);

  return (
    <Screen>
      <Segmented
        label={t('visits.title')}
        value={tab}
        onChange={setTab}
        options={[
          { value: 'upcoming', label: t('visits.upcoming') },
          { value: 'past', label: t('visits.past') },
        ]}
      />
      <QueryState query={visits}>
        {(items) => {
          const direction = tab === 'upcoming' ? 1 : -1;
          const shown = items
            .filter((v) => isUpcoming(v, now) === (tab === 'upcoming'))
            .sort((a, b) => direction * a.slot.start.localeCompare(b.slot.start));
          if (shown.length === 0) {
            return <AppText muted>{t(tab === 'upcoming' ? 'visits.noUpcoming' : 'visits.noPast')}</AppText>;
          }
          return shown.map((visit) => (
            <LinkCard
              key={visit.id}
              title={`${formatTime(visit.slot.start)} · ${visit.doctor}`}
              href={{ pathname: '/patient/visits/[id]', params: { id: visit.id } }}>
              <AppText>{visit.service}</AppText>
              <PlaceLine place={visit} date={visit.slot.start} />
              <Badge
                text={t(`visits.status.${visitStatusKey(visit.status)}`)}
                tone={visit.status === 'cancelled' ? 'muted' : 'info'}
              />
            </LinkCard>
          ));
        }}
      </QueryState>
    </Screen>
  );
}
