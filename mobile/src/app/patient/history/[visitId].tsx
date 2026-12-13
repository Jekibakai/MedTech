import { useLocalSearchParams } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { isMedia, useDocuments, useHistory, usePatient } from '@/patient/data';
import { FileLinks, PlaceLine, QueryState } from '@/patient/ui';
import { AppText, Card, Screen } from '@/ui/components';

/**
 * 3.5 Протокол прошедшего приёма: заключение, рекомендации, назначения — только опубликованные врачом.
 * 3.8 Фото/видео исследований, привязанные к этому приёму, показываются здесь же.
 */
export default function HistoryDetails() {
  const { t } = useTranslation();
  const { visitId } = useLocalSearchParams<{ visitId: string }>();
  const patient = usePatient();
  const history = useHistory(patient, visitId);
  const documents = useDocuments(patient);

  return (
    <Screen>
      <QueryState query={history}>
        {(items) => {
          const entry = items.find((e) => e.visit_id === visitId);
          if (!entry) return <AppText muted>{t('history.notFound')}</AppText>;
          const docs = documents.data ?? [];
          const media = docs.filter((d) => d.visit_id === visitId && isMedia(d)).map((d) => d.id);
          const files = entry.document_ids.filter((id) => !media.includes(id));
          return (
            <>
              <Card>
                <AppText variant="subtitle">{entry.doctor}</AppText>
                <PlaceLine place={patient.place(entry.clinic_id, entry.branch_id)} date={entry.date} />
              </Card>
              {entry.conclusion === null ? (
                <Card>
                  <AppText muted>{t('history.notPublished')}</AppText>
                </Card>
              ) : (
                <>
                  <Section title={t('history.conclusion')} items={[entry.conclusion]} />
                  <Section title={t('history.recommendations')} items={entry.recommendations} />
                  <Section title={t('history.prescriptions')} items={entry.prescriptions} />
                </>
              )}
              {files.length > 0 && (
                <Card>
                  <FileLinks ids={files} documents={docs} />
                </Card>
              )}
              {media.length > 0 && (
                <Card>
                  <AppText variant="subtitle">{t('media.title')}</AppText>
                  <FileLinks ids={media} documents={docs} />
                </Card>
              )}
            </>
          );
        }}
      </QueryState>
    </Screen>
  );
}

/** Пустой раздел явно помечается — ИИ и приложение не додумывают медданные. */
function Section({ title, items }: { title: string; items: string[] }) {
  const { t } = useTranslation();
  return (
    <Card>
      <AppText variant="subtitle">{title}</AppText>
      {items.length === 0 ? (
        <AppText muted>{t('common.noData')}</AppText>
      ) : (
        items.map((item, index) => <AppText key={index}>{items.length > 1 ? `• ${item}` : item}</AppText>)
      )}
    </Card>
  );
}
