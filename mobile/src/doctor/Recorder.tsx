import Ionicons from '@expo/vector-icons/Ionicons';
import { useQuery } from '@tanstack/react-query';
import {
  RecordingPresets, requestRecordingPermissionsAsync, setAudioModeAsync,
  useAudioRecorder,
} from 'expo-audio';
import { randomUUID } from 'expo-crypto';
import { File } from 'expo-file-system';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Platform, AppState, Modal, Pressable, StyleSheet, View } from 'react-native';

import { AppText, Button, Card, Notice, Screen } from '@/ui/components';
import { colors, radius, spacing } from '@/ui/theme';

import { ApiError } from '@/api/errors';

import { canTranscribe, readConsent, requestDraft, type Step } from './audio';
import { useDoctor } from './data';
import type { Draft, Template } from './model';

type Props = {
  visitId: string; template: Template; target?: string;
  onClose: () => void; onDraft: (draft: Draft) => void;
};
type Phase = 'idle' | 'recording' | 'paused' | 'finished';
// Speech only: mono 16 kHz AAC ~48 kbit/s keeps a 20-minute visit under the 10 MiB limit.
const options = {
  ...RecordingPresets.HIGH_QUALITY, sampleRate: 16000, numberOfChannels: 1, bitRate: 48000,
  isMeteringEnabled: true,
};
const KNOWN = ['empty_transcript', 'external_ai_disabled', 'ai_unavailable', 'file_too_large', 'access_denied'] as const;
type Known = (typeof KNOWN)[number];

function failure(e: unknown): `doctor.voiceError.${Known}` | 'doctor.uploadFailed' {
  const code = e instanceof ApiError ? KNOWN.find(k => k === e.code) : undefined;
  return code ? `doctor.voiceError.${code}` : 'doctor.uploadFailed';
}

function discard(uri: string | null) {
  if (!uri) return;
  if(Platform.OS==='web'){URL.revokeObjectURL(uri);return;}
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
  const consentQuery = useQuery({
    queryKey: [...d.key, 'voice-consent', visitId],
    queryFn: () => readConsent(d, visitId),
    // The patient may revoke consent at any moment: never start from a cached answer.
    staleTime: 0, refetchOnMount: 'always',
  });
  const consent = !!consentQuery.data && canTranscribe(consentQuery.data);
  const [step, setStep] = useState<Step>();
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
      const fresh = await consentQuery.refetch();
      if (!fresh.data || !canTranscribe(fresh.data)) return;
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
      if (!uri.current || (Platform.OS!=='web'&&!new File(uri.current).size)) throw Error('missing_audio');
      if (!mounted.current) return;
      uploading = true;
      controller.current = new AbortController();
      const draft = await requestDraft(d, {
        visitId, template, target, uri: uri.current, key, signal: controller.current.signal,
        onStep: setStep,
      });
      if (mounted.current) onDraft(draft);
    } catch (e) {
      if (mounted.current) setError(t(uploading ? failure(e) : 'doctor.audioFailed'));
    } finally {
      if (mounted.current) {
        setBusy(false);
        setStep(undefined);
      }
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
        <Notice text={t('doctor.processing')} />
        <Card glow>
          <View style={styles.consent}>
            <AppText variant="subtitle" accessibilityRole="header">{t('doctor.consentTitle')}</AppText>
            {consentQuery.data ? (
              <>
                {(['recording', 'external'] as const).map(name => {
                  const ok = name === 'recording' ? consentQuery.data.recording : canTranscribe(consentQuery.data);
                  return (
                    <View key={name} style={styles.consentRow}>
                      <Ionicons aria-hidden name={ok ? 'checkmark-circle' : 'close-circle'} size={22}
                        color={ok ? colors.primary : colors.textMuted} />
                      <AppText style={{ flex: 1 }}>{t(`doctor.consent_${name}`)}: {t(ok ? 'doctor.allowed' : 'doctor.notAllowed')}</AppText>
                    </View>
                  );
                })}
                {!consent && <Notice tone="error" text={t('doctor.noConsent')} />}
              </>
            ) : consentQuery.isError ? <Notice tone="error" text={t('doctor.consentFailed')} /> : null}
            {phase === 'idle' && <Button variant="secondary" title={t('doctor.refreshConsent')}
              loading={consentQuery.isFetching} onPress={() => void consentQuery.refetch()} />}
          </View>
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
          {step && (
            <View accessibilityLiveRegion="polite" style={styles.steps}>
              {(['upload', 'draft'] as const).map((name, i) => (
                <AppText key={name} muted={step !== name}>
                  {i + 1}. {t(`doctor.step_${name}`)}{step === name ? '…' : step === 'draft' && i === 0 ? ` — ${t('doctor.stepDone')}` : ''}
                </AppText>
              ))}
            </View>
          )}
          {finished && !busy && <Button title={t('common.retry')} onPress={finish} />}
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
    gap: spacing.sm, paddingBottom: spacing.sm,
    borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.border,
  },
  consentRow: { minHeight: 32, flexDirection: 'row', gap: spacing.sm, alignItems: 'center' },
  steps: { gap: spacing.xs },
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
