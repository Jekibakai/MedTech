import { Platform } from 'react-native';
import { randomUUID } from 'expo-crypto';
import { Directory, File, Paths } from 'expo-file-system';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { fileNameFrom, shareFile } from '@/patient/files';
import { getContext } from '@/session/store';
import { Button, Notice } from '@/ui/components';
import { errorText } from '@/ui/errorText';

import { useDoctor } from './data';
import type { Document } from './model';

export function Download({ patientId, doc }: { patientId: string; doc: Document }) {
  const { t } = useTranslation();
  const d = useDoctor();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function open() {
    const context = getContext();
    let dir:Directory|undefined;
    setError('');
    setBusy(true);
    try {
      const result = await api.GET('/api/v1/doctor/patients/{patient_id}/documents/{document_id}/download', {
        params: { header: d.header, path: { patient_id: patientId, document_id: doc.id } },
        parseAs: 'arrayBuffer',
      });
      const bytes = await unwrap(Promise.resolve(result));
      if (getContext() !== context) return;
      const name = fileNameFrom(result.response.headers.get('Content-Disposition'), 'document');
      if (name === '.' || name === '..') throw Error('invalid_filename');
      if(Platform.OS==='web'){
        const a=document.createElement('a');
        a.href=URL.createObjectURL(new Blob([bytes as ArrayBuffer],{type:'application/octet-stream'}));
        a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
        return;
      }
      dir=new Directory(Paths.cache,'mydoc-files',randomUUID());
      dir.create({ intermediates: true });
      const file = new File(dir, name);
      file.create();
      await file.write(new Uint8Array(bytes as ArrayBuffer));
      if (getContext() !== context) return;
      const shared = await shareFile({ file, name, uri: file.uri, mediaType: doc.media_type }, t('files.openOrSave'));
      if (!shared) setError(t('files.shareUnavailable'));
    } catch (e) {
      setError(errorText(e, t));
    } finally {
      setBusy(false);
      if (dir?.exists) dir.delete();
    }
  }
  return (
    <>
      <Button icon="download-outline" variant="secondary" loading={busy} title={t('doctor.download', { name: doc.name })} onPress={open} />
      {!!error && <Notice tone="error" text={error} />}
    </>
  );
}
