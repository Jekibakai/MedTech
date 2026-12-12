import { useTranslation } from 'react-i18next';

import { formatDate } from '@/domain/format';
import { type Doc, isMedia, useDocuments, usePatient } from '@/patient/data';
import { LinkCard, PlaceLine, QueryState, docKindKey } from '@/patient/ui';
import { AppText, Screen } from '@/ui/components';

/**
 * 3.7 Документы: заключения, договоры, согласия, оферты, справки, чеки — просмотр и скачивание.
 * Подписи в контракте MyDoc нет — кнопку не показываем (подписание только там, где МИС его поддерживает).
 * 3.8 Медиа без привязки к приёму тоже попадают сюда.
 */
export default function DocumentsScreen() {
  const { t } = useTranslation();
  const patient = usePatient();
  const documents = useDocuments(patient);

  return (
    <Screen>
      <AppText variant="caption" muted>
        {t('documents.signHint')}
      </AppText>
      <QueryState query={documents} empty={t('documents.empty')} isEmpty={(items) => items.length === 0}>
        {(items) =>
          [...items]
            // Медиа, привязанные к приёму, живут в протоколе этого приёма (3.8).
            .filter((doc) => !(isMedia(doc) && doc.visit_id))
            .sort((a, b) => b.date.localeCompare(a.date))
            .map((doc) => <DocumentCard key={doc.id} doc={doc} />)
        }
      </QueryState>
    </Screen>
  );
}

export function DocumentCard({ doc }: { doc: Doc }) {
  const { t } = useTranslation();
  const patient = usePatient();
  return (
    <LinkCard icon={isMedia(doc) ? 'images-outline' : 'document-text-outline'} title={doc.name}
      href={{ pathname: '/patient/file/[id]', params: { id: doc.id } }}>
      <AppText variant="caption">{t(`documents.kind.${docKindKey(doc)}`)}</AppText>
      <PlaceLine place={patient.place(doc.clinic_id, doc.branch_id)} date={doc.date} />
      {doc.visit_id && (
        <AppText variant="caption" muted>
          {t('documents.fromVisit', { date: formatDate(doc.date) })}
        </AppText>
      )}
    </LinkCard>
  );
}
