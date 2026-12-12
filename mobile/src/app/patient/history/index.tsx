import { useTranslation } from 'react-i18next';

import { useHistory, usePatient } from '@/patient/data';
import { LinkCard, PlaceLine, QueryState } from '@/patient/ui';
import { AppText, Screen } from '@/ui/components';

/** 3.5 История: прошедшие приёмы с клиникой, филиалом и датой. */
export default function HistoryScreen() {
  const { t } = useTranslation();
  const patient = usePatient();
  const history = useHistory(patient);

  return (
    <Screen>
      <QueryState query={history} empty={t('history.empty')} isEmpty={(items) => items.length === 0}>
        {(items) =>
          [...items]
            .sort((a, b) => b.date.localeCompare(a.date))
            .map((entry) => (
              <LinkCard
                key={entry.visit_id}
                title={entry.doctor}
                href={{ pathname: '/patient/history/[visitId]', params: { visitId: entry.visit_id } }}>
                <PlaceLine place={patient.place(entry.clinic_id, entry.branch_id)} date={entry.date} />
                <AppText muted={!entry.conclusion} numberOfLines={2}>
                  {entry.conclusion ?? t('history.notPublished')}
                </AppText>
              </LinkCard>
            ))
        }
      </QueryState>
    </Screen>
  );
}
