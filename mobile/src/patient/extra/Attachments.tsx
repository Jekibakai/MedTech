import { getDocumentAsync, type DocumentPickerAsset } from 'expo-document-picker';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { AppText, Button, Card, Notice } from '@/ui/components';

export type Attachment = DocumentPickerAsset;

export function Attachments({ files, onChange, multiple = true }: {
  files: Attachment[];
  onChange: (files: Attachment[]) => void;
  multiple?: boolean;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  async function pick() {
    setBusy(true);
    setFailed(false);
    try {
      const result = await getDocumentAsync({
        type: ['application/pdf', 'image/*'], multiple, copyToCacheDirectory: false,
      });
      if (result.canceled) return;
      const valid = result.assets.every(a => a.mimeType
        ? a.mimeType === 'application/pdf' || a.mimeType.startsWith('image/')
        : /\.(pdf|png|jpe?g|heic|webp)$/i.test(a.name));
      if (!valid) return setFailed(true);
      const all = multiple ? [...files, ...result.assets] : result.assets;
      onChange([...new Map(all.map(a => [a.uri, a])).values()]);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {files.map(a => (
        <Card key={a.uri}>
          <AppText>{a.name}</AppText>
          <Button title={t('extra.remove')} variant="secondary" disabled={busy}
            onPress={() => onChange(files.filter(f => f.uri !== a.uri))} />
        </Card>
      ))}
      {failed && <Notice tone="error" text={t('extra.badFile')} />}
      <Button variant="secondary" title={t('extra.attach')} loading={busy} onPress={pick} />
    </>
  );
}
