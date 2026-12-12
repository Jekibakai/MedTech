import { useQuery } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';
import { useEffect } from 'react';
import { Alert, Image, StyleSheet } from 'react-native';
import { useTranslation } from 'react-i18next';

import { useDocuments, usePatient } from '@/patient/data';
import { downloadDocument, shareFile } from '@/patient/files';
import { PlaceLine, QueryState, docKindKey } from '@/patient/ui';
import { AppText, Button, Card, Screen } from '@/ui/components';
import { radius } from '@/ui/theme';

/**
 * Просмотр и скачивание файла МИС (документы, анализы, чеки, медиа).
 * Текст и изображения показываются в приложении; PDF, видео и прочее — системным просмотрщиком
 * через «Открыть / Сохранить» (то же окно сохраняет файл в «Файлы»/«Загрузки»).
 */
export default function FileScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const patient = usePatient();
  const documents = useDocuments(patient);
  const doc = documents.data?.find((d) => d.id === id);
  const mediaType = doc?.media_type ?? 'application/octet-stream';

  const file = useQuery({
    queryKey: ['patient', patient.scope, 'file', id],
    queryFn: async () => {
      const local = await downloadDocument(patient.context, id, mediaType);
      const text = mediaType.startsWith('text/') ? await local.file.text() : null;
      return { local, text };
    },
    enabled: Boolean(doc),
    // Медданные не держим дольше экрана.
    gcTime: 0,
    staleTime: Infinity,
  });

  const local = file.data?.local;
  useEffect(
    () => () => {
      if (local?.file.exists) local.file.delete();
    },
    [local],
  );

  const open = async () => {
    if (!local) return;
    if (!(await shareFile(local, doc?.name ?? t('files.title')))) {
      Alert.alert(t('files.shareUnavailable'));
    }
  };

  return (
    <Screen>
      <QueryState query={documents}>
        {() =>
          doc ? (
            <>
              <Card>
                <AppText variant="subtitle">{doc.name}</AppText>
                <AppText variant="caption">{t(`documents.kind.${docKindKey(doc)}`)}</AppText>
                <PlaceLine place={patient.place(doc.clinic_id, doc.branch_id)} date={doc.date} />
              </Card>
              <QueryState query={file}>
                {({ local: downloaded, text }) => (
                  <>
                    {text !== null && (
                      <Card>
                        <AppText selectable>{text}</AppText>
                      </Card>
                    )}
                    {mediaType.startsWith('image/') && (
                      <Image
                        source={{ uri: downloaded.uri }}
                        style={styles.image}
                        resizeMode="contain"
                        accessibilityLabel={doc.name}
                      />
                    )}
                    <Button title={t('files.openOrSave')} onPress={open} />
                  </>
                )}
              </QueryState>
            </>
          ) : (
            <AppText muted>{t('files.notFound')}</AppText>
          )
        }
      </QueryState>
    </Screen>
  );
}

const styles = StyleSheet.create({
  image: { width: '100%', aspectRatio: 1, borderRadius: radius.md },
});
