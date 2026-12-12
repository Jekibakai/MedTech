import Ionicons from '@expo/vector-icons/Ionicons';
import {
  RecordingPresets, requestRecordingPermissionsAsync, setAudioModeAsync,
  useAudioRecorder,
} from 'expo-audio';
import { randomUUID } from 'expo-crypto';
import { File } from 'expo-file-system';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AppState, Modal, Pressable, StyleSheet, View } from 'react-native';

import { AppText, Button, Card, Notice, Screen } from '@/ui/components';
import { colors, radius, spacing } from '@/ui/theme';

import { canUpload, uploadAudio } from './audio';
import { useDoctor } from './data';
import type { Fields, Template } from './model';

type Props = {
  visitId: string; template: Template; target?: string;
  onClose: () => void; onDraft: (values: Fields) => void;
};
type Phase = 'idle' | 'recording' | 'paused' | 'finished';
const options = { ...RecordingPresets.HIGH_QUALITY, isMeteringEnabled: true };

function discard(uri: string | null) {
  if (!uri) return;
  const file = new File(uri);
  if (file.exists) file.delete();
}

function timer(ms: number) {
  const seconds = Math.floor(ms / 1000);
  return [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2, '0')).join(':');
}

export function Recorder({ visitId, template, target, onClose, onDraft }: Props) {
  const { t } = useTranslation();
  const d = useDoctor();
  const [consent, setConsent] = useState(false);
  const [phase, setPhase] = useState<Phase>('idle');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [levels, setLevels] = useState<number[]>(() => Array(32).fill(0));
  const [duration, setDuration] = useState(0);
  const [key] = useState(() => randomUUID());
  const recorder = useAudioRecorder(options, event => {
    if (event.hasError) setError(t('doctor.audioFailed'));
  });
  const uri = useRef<string | null>(null);
  const active = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const running = phase === 'recording';
  const finished = phase === 'finished';

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      controller.current?.abort();
      if (active.current) {
        void recorder.stop().catch(() => undefined).finally(() => discard(uri.current));
      } else discard(uri.current);
      void setAudioModeAsync({ allowsRecording: false }).catch(() => undefined);
    };
  }, [recorder]);

  useEffect(() => {
    if (!running) return;
    const listener = AppState.addEventListener('change', next => {
      if (next !== 'active' && active.current && recorder.getStatus().isRecording) {
        try {
          recorder.pause();
        } catch {
          setError(t('doctor.interrupted'));
        }
        setPhase('paused');
      }
    });
    return () => listener.remove();
  }, [running, recorder, t]);

  useEffect(() => {
    if (!running || busy) return;
    const interval = setInterval(() => {
      const state = recorder.getStatus();
      if (!state.isRecording) {
        setError(t('doctor.interrupted'));
        setPhase('paused');
        return;
      }
      setDuration(state.durationMillis);
      const level = Math.min(1, Math.max(0, ((state.metering ?? -60) + 60) / 60));
      setLevels(old => [...old.slice(1), level]);
    }, 120);
    return () => clearInterval(interval);
  }, [running, busy, recorder, t]);

  async function start() {
    if (!consent || busy || phase !== 'idle') return;
    setError('');
    setBusy(true);
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (!permission.granted) return setError(t('doctor.permission'));
      if (!mounted.current) return;
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await recorder.prepareToRecordAsync();
      uri.current = recorder.uri;
      active.current = true;
      if (!mounted.current || AppState.currentState !== 'active') {
        await recorder.stop();
        active.current = false;
        discard(recorder.uri);
        return;
      }
      recorder.record();
      setPhase('recording');
    } catch {
      setError(t('doctor.audioFailed'));
    } finally {
      setBusy(false);
    }
  }

  function pauseOrResume() {
    if (!consent || !active.current || busy) return;
    try {
      setError('');
      if (running) recorder.pause();
      else recorder.record();
      setPhase(running ? 'paused' : 'recording');
    } catch {
      setError(t('doctor.audioFailed'));
    }
  }

  async function finish() {
    if (!consent || busy || (!active.current && !finished)) return;
    setBusy(true);
    setError('');
    let uploading = finished;
    try {
      if (!finished) {
        setDuration(recorder.getStatus().durationMillis);
        await recorder.stop();
        active.current = false;
        uri.current = recorder.uri ?? uri.current;
        setPhase('finished');
        await setAudioModeAsync({ allowsRecording: false });
      }
      if (!uri.current || !new File(uri.current).size) throw Error('missing_audio');
      if (!mounted.current || !canUpload) return;
      uploading = true;
      controller.current = new AbortController();
      const fields = await uploadAudio(d, {
        visitId, template, target, consent, uri: uri.current, key, signal: controller.current.signal,
      });
      if (mounted.current) onDraft(fields);
    } catch {
      setError(t(uploading ? 'doctor.uploadFailed' : 'doctor.audioFailed'));
    } finally {
      setBusy(false);
    }
  }

  const close = () => {
    if (busy && !controller.current) return;
    controller.current?.abort();
    onClose();
  };

  return (
    <Modal visible animationType="slide" onRequestClose={close}>
      <Screen>
        <AppText variant="title">{t(target ? 'doctor.dictate' : 'doctor.record')}</AppText>
        <AppText muted>{template.name}</AppText>
        <Notice text={t(canUpload ? 'doctor.processing' : 'doctor.noUpload')} />
        <Card glow>
          <Pressable accessibilityRole="checkbox" aria-checked={consent} accessibilityState={{ checked: consent, disabled: busy || phase !== 'idle' }}
            disabled={busy || phase !== 'idle'} onPress={() => setConsent(!consent)}
            style={styles.consent}>
            <Ionicons aria-hidden name={consent ? 'checkbox' : 'square-outline'} size={26} color={colors.primary} />
            <AppText style={{ flex: 1 }}>{t('doctor.consent')}</AppText>
          </Pressable>
          <View style={styles.meter}>
            <AppText variant="title" style={styles.timer}>
              {timer(duration)}
            </AppText>
            <View style={styles.wave}>
              {levels.map((level, i) => (
                <View key={i} style={[styles.bar, { height: 4 + level * 60,
                  backgroundColor: running ? colors.primary : colors.textMuted }]} />
              ))}
            </View>
            {phase === 'idle' ? (
              <Pressable accessibilityRole="button" accessibilityLabel={t('doctor.mic')}
                accessibilityState={{ disabled: !consent || busy }} disabled={!consent || busy} onPress={start}
                style={({ pressed }) => [styles.mic, consent && styles.ready, pressed && { backgroundColor: colors.primaryPressed }]}>
                <Ionicons name="mic" size={36} color={consent ? colors.onPrimary : colors.textMuted} />
              </Pressable>
            ) : <AppText style={running && styles.recording}>{t(`doctor.${phase}`)}</AppText>}
          </View>
          {(running || phase === 'paused') && (
            <>
              <Button icon={running ? 'pause' : 'play'} title={t(running ? 'doctor.pause' : 'doctor.resume')} variant="secondary" disabled={busy} onPress={pauseOrResume} />
              <Button icon="stop" title={t('doctor.finish')} loading={busy} onPress={finish} />
            </>
          )}
          {finished && canUpload && <Button title={t('common.retry')} loading={busy} onPress={finish} />}
          {!!error && <Notice tone="error" text={error} />}
          <Button variant="secondary" title={t(phase === 'idle' ? 'common.back' : 'doctor.deleteAudio')}
            disabled={busy && !finished} onPress={close} />
        </Card>
      </Screen>
    </Modal>
  );
}

const styles = StyleSheet.create({
  consent: {
    minHeight: 48, flexDirection: 'row', gap: spacing.sm, alignItems: 'center',
    paddingBottom: spacing.sm, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.border,
  },
  meter: { alignItems: 'center', gap: spacing.md, paddingVertical: spacing.lg },
  timer: { fontSize: 52, lineHeight: 62, letterSpacing: -2, fontWeight: '500', fontVariant: ['tabular-nums'] },
  wave: {
    width: '100%', maxWidth: 312, height: 64, alignItems: 'center', justifyContent: 'center',
    flexDirection: 'row', gap: 3,
  },
  bar: { flex: 1, maxWidth: 6, borderRadius: radius.pill },
  mic: { padding: 22, backgroundColor: colors.raised, borderRadius: radius.pill },
  ready: { backgroundColor: colors.primary },
  recording: { color: colors.primary, fontWeight: '600' },
});
