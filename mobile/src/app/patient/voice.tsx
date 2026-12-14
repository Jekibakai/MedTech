import Ionicons from '@expo/vector-icons/Ionicons';
import {
  createAudioPlayer,
  RecordingPresets,
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
  useAudioRecorderState,
  type AudioPlayer,
} from 'expo-audio';
import { randomUUID } from 'expo-crypto';
import { File, Paths } from 'expo-file-system';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, AppState, Platform, Pressable, StyleSheet, View } from 'react-native';

import { mediaRequest } from '@/api/media';
import type { components } from '@/api/schema';
import { raw, ApiError } from '@/followup/api';
import { useLanguage } from '@/followup/Provider';
import { VerifiedOffer } from '@/patient/ChatOffer';
import { usePatient } from '@/patient/data';
import { voiceChoice } from '@/patient/voiceChoice';
import { AppText, Button, Card, LanguageSwitch, Notice, Screen } from '@/ui/components';
import { colors } from '@/ui/theme';

type Reply = components['schemas']['ChatReply'];
type Message = components['schemas']['ChatMessage'];
type Transcript = components['schemas']['ChatTranscript'];
type Phase = 'idle' | 'starting' | 'recording' | 'thinking';
const recording = {
  ...RecordingPresets.HIGH_QUALITY,
  numberOfChannels: 1,
  bitRate: 64000,
  isMeteringEnabled: true,
};
const web = Platform.OS === 'web';
const checking = {
  kk: require('../../../assets/audio/check-kk.mp3'),
  ru: require('../../../assets/audio/check-ru.mp3'),
};

function discard(uri?: string | null) {
  if (!uri) return;
  if (web) URL.revokeObjectURL(uri);
  else {
    const file = new File(uri);
    if (file.exists) file.delete();
  }
}

function playbackUrl(bytes: ArrayBuffer) {
  if (web) return URL.createObjectURL(new Blob([bytes], { type: 'audio/mpeg' }));
  const file = new File(Paths.cache, randomUUID() + '.mp3');
  file.write(new Uint8Array(bytes));
  return file.uri;
}

export default function Voice() {
  const { has, scope } = usePatient();
  const { t } = useLanguage();
  return has('voice_angime') && has('chat') ? (
    <Call key={scope} />
  ) : (
    <Notice text={t('Голосовой чат недоступен в этом филиале.', 'Бұл бөлімшеде дауыстық чат қолжетімсіз.')} />
  );
}

function StaffReplies() {
  const { t } = useLanguage();
  const [staff, setStaff] = useState<components['schemas']['StaffMessages']>();
  useFocusEffect(
    useCallback(() => {
      let active = true;
      async function load() {
        try {
          const result = await (await raw('/chat/inbox')).json();
          if (active) setStaff(result);
        } catch {
          /* Retry on the next poll. */
        }
      }
      void load();
      const timer = setInterval(() => void load(), 8000);
      return () => {
        active = false;
        clearInterval(timer);
      };
    }, []),
  );
  return (
    <>
      {staff?.messages.map((message, i) => (
        <Card key={i}>
          <AppText variant="caption" muted>
            {t('Администратор клиники', 'Емхана әкімшісі')} · {message.at.slice(11, 16)}
          </AppText>
          <AppText>{message.text}</AppText>
        </Card>
      ))}
    </>
  );
}

function Call() {
  const { kk, t } = useLanguage();
  const recorder = useAudioRecorder(recording);
  const meter = useAudioRecorderState(recorder, 100);
  const [phase, update] = useState<Phase>('idle');
  const step = useRef<Phase>('idle');
  const setPhase = (next: Phase) => {
    step.current = next;
    update(next);
  };
  const [error, fail] = useState('');
  const [said, setSaid] = useState('');
  const [reply, setReply] = useState<Reply>();
  const [selected, pick] = useState<number | null>(null);
  const [noAudio, setNoAudio] = useState(false);
  const [canReplay, replay] = useState(false);
  const history = useRef<Message[]>([]);
  const held = useRef(false);
  const generation = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const player = useRef<AudioPlayer | null>(null);
  const mp3 = useRef<string | null>(null);

  const stopSound = useCallback(() => {
    player.current?.remove();
    player.current = null;
  }, []);
  function play(source: string | number, rate = 1) {
    stopSound();
    try {
      const sound = createAudioPlayer(source);
      player.current = sound;
      sound.setPlaybackRate(rate);
      sound.play();
    } catch {
      if (source === mp3.current) setNoAudio(true);
      stopSound();
    }
  }
  const clearSound = useCallback(() => {
    stopSound();
    discard(mp3.current);
    mp3.current = null;
    replay(false);
  }, [stopSound]);

  useFocusEffect(
    useCallback(() => {
      const cancel = () => {
        held.current = false;
        generation.current++;
        clearTimeout(timer.current);
        if (step.current === 'recording') {
          void recorder
            .stop()
            .then(() => discard(recorder.uri))
            .catch(() => {});
        }
        clearSound();
        history.current = [];
        setReply(undefined);
        setSaid('');
        pick(null);
        setPhase('idle');
        void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
      };
      const sub = AppState.addEventListener('change', (next) => {
        if (next === 'background') cancel();
      });
      return () => {
        sub.remove();
        cancel();
      };
    }, [recorder, clearSound]),
  );

  async function answer(bytes: Uint8Array, id: number) {
    const current = () => generation.current === id;
    const audio = mediaRequest('audio', bytes, web ? 'audio/webm' : 'audio/mp4', kk ? 'kk' : undefined);
    const transcript: Transcript = await (await raw('/chat/transcribe', audio)).json();
    if (!current()) return;
    const { text, language } = transcript;
    setSaid(text);
    const index = voiceChoice(text, reply?.offers.length ?? 0);
    if (index !== null) {
      pick(index);
      stopSound();
      return;
    }
    pick(null);
    setReply(undefined);
    const messages: Message[] = [...history.current.slice(-16), { sender_type: 'patient', text }];
    const result: Reply = await (
      await raw('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Angime-Voice': '1' },
        body: JSON.stringify({ language, messages }),
      })
    ).json();
    if (!current()) return;
    history.current = [...messages, { sender_type: 'ai', text: result.reply.slice(0, 1000) }];
    setReply(result);
    setPhase('idle');
    try {
      const response = await raw('/chat/speak', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ language, text: result.reply }),
      });
      const bytes = await response.arrayBuffer();
      if (!current()) return;
      mp3.current = playbackUrl(bytes);
      replay(true);
      play(mp3.current);
    } catch {
      // Subtitles and verified offers remain available when synthesis is disabled.
      if (current()) {
        stopSound();
        setNoAudio(true);
      }
    }
  }

  async function finish() {
    held.current = false;
    if (step.current !== 'recording') return;
    clearTimeout(timer.current);
    const id = generation.current;
    setPhase('thinking');
    try {
      await recorder.stop();
      const uri = recorder.uri;
      if (!uri) throw Error();
      let bytes: Uint8Array;
      try {
        await setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true });
        if (generation.current !== id) return;
        play(kk ? checking.kk : checking.ru);
        bytes = web ? new Uint8Array(await (await fetch(uri)).arrayBuffer()) : await new File(uri).bytes();
      } finally {
        discard(uri);
      }
      if (generation.current === id) await answer(bytes, id);
    } catch (e) {
      if (generation.current !== id) return;
      stopSound();
      const code = e instanceof ApiError ? e.status : 0;
      fail(
        code === 422
          ? t('Не удалось разобрать речь. Скажите ещё раз.', 'Сөз анық естілмеді. Қайталаңыз.')
          : code === 413
            ? t('Запишите до 30 секунд.', '30 секундқа дейін жазыңыз.')
            : code === 429
              ? t('Повторите через минуту.', 'Бір минуттан кейін қайталаңыз.')
              : t(
                  'Голосовой запрос не прошёл. Попробуйте текстовый чат.',
                  'Дауыстық сұрау өтпеді. Мәтіндік чатты қолданып көріңіз.',
                ),
      );
    } finally {
      if (generation.current === id) setPhase('idle');
    }
  }

  async function start() {
    if (step.current !== 'idle') return;
    const id = ++generation.current;
    held.current = true;
    clearSound();
    setNoAudio(false);
    fail('');
    setPhase('starting');
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (id !== generation.current) return;
      if (!permission.granted) throw Error();
      if (!held.current) {
        setPhase('idle');
        return;
      }
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await recorder.prepareToRecordAsync();
      recorder.record();
      if (!held.current || generation.current !== id) {
        await recorder.stop();
        discard(recorder.uri);
        await setAudioModeAsync({ allowsRecording: false });
        if (id === generation.current) setPhase('idle');
        return;
      }
      setPhase('recording');
      timer.current = setTimeout(() => void finish(), 29500);
    } catch {
      if (id !== generation.current) return;
      void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
      setPhase('idle');
      fail(
        t(
          'Разрешите доступ к микрофону в настройках устройства или браузера.',
          'Құрылғы немесе браузер баптауларында микрофонға рұқсат беріңіз.',
        ),
      );
    }
  }

  const speaking = phase === 'recording';
  const level = Math.min(1, Math.max(0, ((meter.metering ?? -60) + 60) / 60));
  const hint = t('Удерживайте, чтобы говорить', 'Сөйлеу үшін басып тұрыңыз');
  return (
    <Screen>
      <LanguageSwitch />
      {!router.canGoBack() && (
        <Button
          variant="secondary"
          icon="arrow-back"
          title={t('На главную', 'Басты бетке')}
          onPress={() => router.replace('/patient')}
        />
      )}
      <Card>
        <View style={styles.center}>
          <AppText variant="subtitle">Angime</AppText>
          <AppText style={styles.centerText}>
            {t('«Хочу к терапевту завтра утром»', '«Ертең таңертең терапевтке жазылғым келеді»')}
          </AppText>
          <Pressable
            accessibilityLabel={hint}
            accessibilityRole="button"
            disabled={phase === 'thinking'}
            onPressIn={() => void start()}
            onPressOut={() => void finish()}
            style={[styles.mic, speaking && styles.recording]}
          >
            {phase === 'thinking' ? (
              <ActivityIndicator size="large" color="white" />
            ) : (
              <Ionicons name="mic" size={54} color="white" />
            )}
          </Pressable>
          {speaking && (
            <View style={styles.wave}>
              {[1, 2, 3, 4, 2, 3, 4, 3, 2, 1].map((n, i) => (
                <View
                  key={i}
                  style={{
                    width: 5,
                    height: 4 + level * n * 8,
                    borderRadius: 3,
                    backgroundColor: colors.primary,
                  }}
                />
              ))}
            </View>
          )}
          <AppText variant="subtitle" style={styles.centerText}>
            {speaking
              ? Math.floor(meter.durationMillis / 1000) + ' / 30 ' + t('с', 'с')
              : phase === 'thinking'
                ? t('Angime думает…', 'Angime ойлануда…')
                : phase === 'starting'
                  ? t('Включаем микрофон…', 'Микрофон қосылуда…')
                  : hint}
          </AppText>
          <AppText muted variant="caption" style={styles.centerText}>
            {t(
              'Ответ озвучивает ИИ. Удерживая кнопку, вы разрешаете запись до 30 секунд. Отпустите, чтобы отправить голос в сервис распознавания речи.',
              'Жауапты жасанды интеллект дыбыстайды. Түймені басып тұрып, 30 секундқа дейін жазуға келісесіз. Дауысты тану қызметіне жіберу үшін түймені жіберіңіз.',
            )}
          </AppText>
        </View>
      </Card>
      {!!error && <Notice tone="error" text={error} />}
      {!!said && (
        <AppText muted>
          {t('Вы', 'Сіз')} · {said}
        </AppText>
      )}
      {reply && (
        <Card>
          <AppText variant="subtitle">{reply.reply}</AppText>
          {noAudio && <Notice text={t('Озвучка недоступна. Ответ можно прочитать выше.',
            'Дыбыстау қолжетімсіз. Жауапты жоғарыдан оқыңыз.')} />}
          {canReplay && (
            <>
              <Button
                icon="play-outline"
                title={t('Повторить ответ', 'Жауапты қайталау')}
                onPress={() => mp3.current && play(mp3.current)}
              />
              <Button
                variant="secondary"
                title={t('Медленнее', 'Баяуырақ') + ' · 0,85×'}
                onPress={() => mp3.current && play(mp3.current, 0.85)}
              />
            </>
          )}
        </Card>
      )}
      {reply && !reply.offers.length && <StaffReplies />}
      {!!reply?.offers.length && (
        <Notice
          text={t(
            'Скажите «первый» или выберите время. Запись создаётся только после подтверждения.',
            '«Біріншісі» деп айтыңыз немесе уақытты таңдаңыз. Жазылу тек растағаннан кейін жасалады.',
          )}
        />
      )}
      {reply?.offers.map((offer, i) => (
        <VerifiedOffer
          key={offer.slot_id}
          offer={offer}
          selection={{ index: i, selected: selected === i, choose: () => pick(i) }}
        />
      ))}
      <Button
        icon="chatbubble-outline"
        variant="secondary"
        title={t('Текстовый чат', 'Мәтіндік чат')}
        onPress={() => router.navigate('/patient/chat')}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  center: { alignItems: 'center', gap: 14, paddingVertical: 12 },
  centerText: { textAlign: 'center' },
  mic: {
    height: 132,
    width: 132,
    borderRadius: 66,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 9,
    borderColor: colors.tint,
    backgroundColor: colors.primary,
  },
  recording: { backgroundColor: colors.danger, borderColor: colors.dangerBackground },
  wave: { height: 36, flexDirection: 'row', alignItems: 'center', gap: 4 },
});
