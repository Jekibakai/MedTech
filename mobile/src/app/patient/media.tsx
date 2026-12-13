import { useTranslation } from 'react-i18next';

import { isMedia, useDocuments, usePatient } from '@/patient/data';
import { QueryState } from '@/patient/ui';
import { Screen } from '@/ui/components';

import { DocumentCard } from './documents';

/** 3.8 Медиа исследований: фото и видео (например, УЗИ) из МИС — со ссылкой на приём, клинику и дату. */
export default function MediaScreen() {
  const { t } = useTranslation();
  const patient = usePatient();
  const documents = useDocuments(patient);

  return (
    <Screen>
      <QueryState
        query={documents}
        empty={t('media.empty')}
        isEmpty={(items) => !items.some(isMedia)}>
        {(items) =>
          items
            .filter(isMedia)
            .sort((a, b) => b.date.localeCompare(a.date))
            .map((doc) => <DocumentCard key={doc.id} doc={doc} />)
        }
      </QueryState>
    </Screen>
  );
}
