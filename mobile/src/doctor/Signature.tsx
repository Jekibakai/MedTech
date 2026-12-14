import * as DocumentPicker from 'expo-document-picker';
import { File, Paths } from 'expo-file-system';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Image, StyleSheet, View } from 'react-native';

import { Button, Card, Notice, AppText } from '@/ui/components';
import { colors, radius, spacing } from '@/ui/theme';

import { type Images, isPng } from './model';

export function Signature({ locked, onSign }: { locked: boolean; onSign: (images: Images) => void }) {
  const { t } = useTranslation();
  const [images, setImages] = useState({ signature_png: '', stamp_png: '' });
  const [failed, setFailed] = useState(false);
  const [picking, setPicking] = useState(false);
  async function pick(key: keyof Images) {
    setPicking(true);
    setFailed(false);
    try {
      const result = await DocumentPicker.getDocumentAsync({ type: 'image/png', copyToCacheDirectory: true });
      if (result.canceled) return;
      const browserFile=result.assets[0].file;
      if(browserFile){
        if(browserFile.size>1024*1024||!isPng(new Uint8Array(await browserFile.arrayBuffer())))throw Error('invalid_png');
        const value=await new Promise<string>((resolve,reject)=>{
          const reader=new FileReader();
          reader.onload=()=>resolve(String(reader.result).split(',')[1]);
          reader.onerror=()=>reject(reader.error);
          reader.readAsDataURL(browserFile);
        });
        setImages(previous=>({...previous,[key]:value}));
        return;
      }
      const file = new File(result.assets[0].uri);
      try {
        if (file.size > 1024 * 1024 || !isPng(await file.bytes())) throw Error('invalid_png');
        const value = await file.base64();
        setImages(previous => ({ ...previous, [key]: value }));
      } finally {
        if (file.uri.startsWith(Paths.cache.uri.replace(/\/?$/, '/DocumentPicker/')) && file.exists) file.delete();
      }
    } catch {
      setFailed(true);
      setImages(previous => ({ ...previous, [key]: '' }));
    } finally {
      setPicking(false);
    }
  }
  return (
    <Card>
      <AppText variant="subtitle">{t('doctor.sign')}</AppText>
      <AppText muted>{t('doctor.png')}</AppText>
      <View style={styles.files}>
        {(['signature_png', 'stamp_png'] as const).map(key => (
          <View key={key} style={styles.file}>
            {images[key] && <Image accessibilityLabel={t(`doctor.${key}`)} resizeMode="contain"
              style={styles.preview} source={{ uri: 'data:image/png;base64,' + images[key] }} />}
            <Button icon="image-outline" variant="secondary" disabled={locked || picking} title={t(`doctor.${key}`)} onPress={() => pick(key)} />
          </View>
        ))}
      </View>
      {failed && <Notice text={t('doctor.badPng')} tone="error" />}
      <Button disabled={locked || picking || !images.signature_png || !images.stamp_png}
        title={t('doctor.sign')} onPress={() => onSign(images)} />
    </Card>
  );
}

const styles = StyleSheet.create({
  files: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md, alignItems: 'flex-end' },
  file: { flexBasis: 230, flexGrow: 1, gap: spacing.sm },
  // Preview transparent signature ink against a paper-colored background.
  preview: { height: 96, backgroundColor: colors.text, borderRadius: radius.md },
});
