import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { useAnalyses, useDocuments, usePatient } from '@/patient/data';
import { FileLinks, PlaceLine, QueryState } from '@/patient/ui';
import { AppText, Button, Card, Screen } from '@/ui/components';

/** 3.6 Анализы: результат, дата исследования, клиника и филиал, приложенные файлы. */
export default function AnalysesScreen() {
  const { t } = useTranslation();
  const patient = usePatient();
  const analyses = useAnalyses(patient);
  const documents = useDocuments(patient);

  return (
    <Screen>
      <Button icon="analytics-outline" title={t('extra.trends')} onPress={() => router.push('/patient/trends')} />
      <Button icon="repeat-outline" variant="secondary" title={t('extra.repeat')} onPress={() => router.push('/patient/repeat')} />
      <QueryState query={analyses} empty={t('analyses.empty')} isEmpty={(items) => items.length === 0}>
        {(items) =>
          [...items]
            .sort((a, b) => b.date.localeCompare(a.date))
            .map((analysis) => (
              <Card key={analysis.id}>
                <AppText variant="subtitle">{analysis.name}</AppText>
                <PlaceLine place={patient.place(analysis.clinic_id, analysis.branch_id)} date={analysis.date} />
                <AppText variant="caption" muted>
                  {t('analyses.result')}
                </AppText>
                <AppText muted={!analysis.result}>{analysis.result || t('common.noData')}</AppText>
                <FileLinks ids={analysis.document_ids} documents={documents.data} />
              </Card>
            ))
        }
      </QueryState>
    </Screen>
  );
}
