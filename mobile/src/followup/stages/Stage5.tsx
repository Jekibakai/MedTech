import React, { useEffect, useRef, useState } from "react";
import { Platform, Switch, View } from "react-native";
import {
  RecordingPresets, createAudioPlayer, requestRecordingPermissionsAsync, setAudioModeAsync,
  useAudioRecorder, useAudioRecorderState, type AudioPlayer,
} from "expo-audio";
import { File, Paths } from "expo-file-system";
import type { components } from "../../api/schema";
import { newKey } from "../api";
import { feedback, useAction, useApp, useLoad } from "../context";
import { ApiError } from "../http";
import { when } from "../format";
import { Badge, Button, Card, Choice, ErrorLine, Field, Heading, Hint, Label, Row, Small, State, Title } from "../ui";

type M = components["schemas"];
type Consent = M["ConsentState"];
type Draft = M["Draft"];
type DraftField = M["DraftField"];
type Receipt = M["AudioReceipt"];
type Visit = M["Visit"];
type Appointment = M["Appointment"];

const CONSENT_ITEMS = [
  ["recording", "Запись приёма", "Қабылдауды жазу", "Врач может включить диктофон на этом визите.", "Дәрігер осы қабылдауда диктофонды қоса алады."],
  ["store_audio", "Хранение аудио", "Аудионы сақтау", "Запись временно хранится на сервере приложения. Доступ по правам.", "Жазба қолданба серверінде уақытша сақталады."],
  ["transcript", "Черновик протокола", "Хаттама жобасы", "Врач готовит черновик по расшифровке и сам проверяет каждое поле.", "Дәрігер әр өрісті өзі тексереді."],
  ["external", "Внешняя обработка", "Сыртқы өңдеу", "Расшифровка и подсказки сервисом ИИ. Можно отказаться — врач заполнит вручную.", "ЖИ қызметі арқылы өңдеу. Бас тартуға болады."],
] as const;

const seconds = (value: number) => {
  const s = Math.max(0, Math.floor(value));
  return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
};

/** POST тела-аудио с ключом. При неизвестном итоге повтор с тем же ключом — сервер не дублирует. */
function useAudioSend() {
  const { raw } = useApp();
  const pending = useRef(new Map<string, string>());
  return async (path: string, bytes: Uint8Array, id: string): Promise<Receipt> => {
    const key = pending.current.get(id) ?? newKey();
    pending.current.set(id, key);
    try {
      const response = await raw(path, {
        method: "POST", body: bytes as BodyInit,
        headers: { "Content-Type": "application/octet-stream", "Idempotency-Key": key },
      });
      pending.current.delete(id);
      return await response.json() as Receipt;
    } catch (error) {
      if (!(error instanceof ApiError && error.uncertain)) pending.current.delete(id);
      throw error;
    }
  };
}

async function recordedBytes(uri: string): Promise<Uint8Array> {
  if (Platform.OS === "web") return new Uint8Array(await (await fetch(uri)).arrayBuffer());
  return await new File(uri).bytes();
}

export function Recorder({ onDone, disabled }: { onDone: (bytes: Uint8Array) => Promise<void>; disabled?: boolean }) {
  const { t } = useApp();
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY);
  const state = useAudioRecorderState(recorder, 500);
  const [error, setError] = useState("");
  async function start() {
    setError("");
    const permission = await requestRecordingPermissionsAsync();
    if (!permission.granted) { setError(t("Разрешите доступ к микрофону в настройках.", "Баптауларда микрофонға рұқсат беріңіз.")); return; }
    await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
    await recorder.prepareToRecordAsync();
    recorder.record();
  }
  async function stop() {
    await recorder.stop();
    await setAudioModeAsync({ allowsRecording: false });
    if (recorder.uri) await onDone(await recordedBytes(recorder.uri));
  }
  return <View style={{ gap: 8 }}>
    {state.isRecording
      ? <Row><Badge tone="red">{t("Запись", "Жазу")} {seconds(state.durationMillis / 1000)}</Badge>
        <Button label={t("Остановить", "Тоқтату")} icon="square" onPress={() => void stop()} /></Row>
      : <Button label={t("Записать", "Жазу")} icon="mic" tone="secondary" disabled={disabled} onPress={() => void start().catch(() => setError(t("Микрофон недоступен.", "Микрофон қолжетімсіз.")))} />}
    <ErrorLine text={error} />
  </View>;
}

/** Воспроизведение голосового сообщения обращения. Файл не остаётся в кэше после закрытия. */
export function VoiceNote({ caseId, audioId }: { caseId: string; audioId?: string }) {
  const { raw, role, t } = useApp();
  const player = useRef<AudioPlayer | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => () => { player.current?.remove(); }, []);
  if (!audioId) return <Small>{t("Голосовое сообщение", "Дауыстық хабарлама")}</Small>;
  async function play() {
    setBusy(true); setError("");
    try {
      if (!player.current) {
        const response = await raw(`/${role}/cases/${caseId}/voice/audio/${audioId}`);
        const type = response.headers.get("content-type") || "audio/mp4";
        const buffer = await response.arrayBuffer();
        let uri: string;
        if (Platform.OS === "web") uri = URL.createObjectURL(new Blob([buffer], { type }));
        else {
          const file = new File(Paths.cache, `voice-${audioId}.${type.includes("webm") ? "webm" : type.includes("wav") ? "wav" : "m4a"}`);
          file.write(new Uint8Array(buffer));
          uri = file.uri;
        }
        player.current = createAudioPlayer({ uri });
      }
      await setAudioModeAsync({ playsInSilentMode: true });
      player.current.seekTo(0);
      player.current.play();
    } catch (err) { setError(feedback(err, t)); }
    finally { setBusy(false); }
  }
  return <View style={{ gap: 4 }}>
    <Button label={t("Прослушать", "Тыңдау")} icon="play" tone="quiet" disabled={busy} onPress={() => void play()} />
    <ErrorLine text={error} />
  </View>;
}

/** Голосовое сообщение в обращение. До отправки можно прослушать и удалить черновик. */
export function VoiceRecorder({ caseId, onSent }: { caseId: string; onSent?: (receipt: Receipt) => void }) {
  const { role, t } = useApp();
  const send = useAudioSend();
  const [draft, setDraft] = useState<Uint8Array | null>(null);
  const { run, busy, error } = useAction();
  return <View style={{ gap: 8 }}>
    {!draft && <Recorder onDone={async bytes => setDraft(bytes)} disabled={busy} />}
    {draft && <Row>
      <Small>{t("Голосовое готово", "Дауыстық дайын")} · {Math.ceil(draft.length / 1024)} КБ</Small>
      <Button label={t("Удалить", "Жою")} tone="quiet" onPress={() => setDraft(null)} />
      <Button label={busy ? t("Отправляем…", "Жіберілуде…") : t("Отправить", "Жіберу")} icon="send" disabled={busy}
        onPress={() => void run(async () => {
          const receipt = await send(`/${role}/cases/${caseId}/voice`, draft, "case-" + caseId);
          setDraft(null); onSent?.(receipt);
        })} />
    </Row>}
    <ErrorLine text={error} />
  </View>;
}

function PatientConsent({ visit }: { visit: Visit }) {
  const { t, post, refresh } = useApp();
  const path = `/patient/visits/${visit.id}/voice/consent`;
  const { value, error } = useLoad<Consent>(path);
  const [form, setForm] = useState<Record<string, boolean> | null>(null);
  const action = useAction();
  useEffect(() => { if (value) setForm({ recording: value.recording, store_audio: value.store_audio, transcript: value.transcript, external: value.external }); }, [value]);
  if (!form) return <State error={error} />;
  const change = (id: string, on: boolean) => {
    const next = { ...form, [id]: on };
    if (id === "recording" && !on) next.store_audio = false;
    if (id === "store_audio" && on) next.recording = true;
    setForm(next);
  };
  return <Card>
    <Heading>{visit.service} · {when(visit.slot.start)}</Heading>
    <Small>{visit.doctor} · {visit.clinic}</Small>
    {CONSENT_ITEMS.map(([id, ru, kk, hintRu, hintKk]) => <View key={id} style={{ gap: 2 }}>
      <Row style={{ justifyContent: "space-between" }}>
        <Label>{t(ru, kk)}</Label>
        <Switch value={!!form[id]} onValueChange={on => change(id, on)} />
      </Row>
      <Small>{t(hintRu, hintKk)}</Small>
    </View>)}
    {value?.updated_at && <Small>{t("Изменено", "Өзгертілді")} {when(value.updated_at)}</Small>}
    <Button label={t("Сохранить согласие", "Келісімді сақтау")} disabled={action.busy}
      onPress={() => void action.run(async () => { await post(path, form); refresh(); })} />
    <ErrorLine text={action.error} />
  </Card>;
}

function FieldCard({ field, value, onChange }: { field: DraftField; value: string; onChange: (v: string) => void }) {
  const { t } = useApp();
  const tone = field.origin === "conflict" ? "amber" : field.origin === "missing" ? "grey" : field.origin === "doctor" ? "purple" : "green";
  const label = {
    missing: t("Нет данных — уточните", "Дерек жоқ — нақтылаңыз"),
    transcript: t("Из расшифровки", "Транскрипциядан"),
    summary: t("Из записи · ИИ — проверьте", "Жазбадан · ЖИ — тексеріңіз"),
    conflict: t("Противоречие — выберите", "Қайшылық — таңдаңыз"),
    doctor: t("Правка врача", "Дәрігер түзетуі"),
  }[field.origin ?? "missing"];
  return <Card>
    <Row style={{ justifyContent: "space-between" }}>
      <Label>{field.label}{field.required ? " *" : ""}</Label>
      <Badge tone={tone}>{label}</Badge>
    </Row>
    {(field.sources ?? []).map((s, i) => <Row key={i}>
      <Small>{seconds(s.start)}–{seconds(s.end)} · «{s.text}»</Small>
      {field.origin === "conflict" && <Choice label={t("Выбрать", "Таңдау")} onPress={() => onChange(s.text.split(":").slice(1).join(":").trim() || s.text)} />}
    </Row>)}
    <Field multiline value={value} onChangeText={onChange} placeholder={t("Заполните вручную", "Қолмен толтырыңыз")} />
  </Card>;
}

function DoctorVisit({ visitId }: { visitId: string }) {
  const { t, post, get } = useApp();
  const consent = useLoad<Consent>(`/doctor/visits/${visitId}/voice/consent`);
  const send = useAudioSend();
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [text, setText] = useState("");
  const [useAi, setUseAi] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const action = useAction();
  useEffect(() => {
    let live = true;
    get<Draft>(`/doctor/visits/${visitId}/voice/draft`).then(d => { if (live) open(d); }).catch(() => undefined);
    return () => { live = false; };
  }, [visitId]);
  function open(d: Draft) {
    setDraft(d);
    setValues(Object.fromEntries(d.fields.map(f => [f.id, f.value ?? ""])));
  }
  const c = consent.value;
  if (!c) return <State error={consent.error} />;
  if (!c.transcript && !c.recording) return <Hint>{t("Пациент не дал согласия на запись. Заполните протокол обычным способом.", "Пациент жазуға келісім бермеді. Хаттаманы әдеттегідей толтырыңыз.")}</Hint>;
  const segments = () => text.split("\n").map(s => s.trim()).filter(Boolean)
    .map((line, i) => ({ start: i * 10, end: i * 10 + 9, text: line }));
  return <>
    <Card>
      <Heading>{t("Разрешено пациентом", "Пациент рұқсат берді")}</Heading>
      <Row style={{ flexWrap: "wrap" }}>{CONSENT_ITEMS.map(([id, ru, kk]) => <Badge key={id} tone={c[id] ? "green" : "grey"}>{t(ru, kk)}</Badge>)}</Row>
    </Card>
    {c.recording && c.store_audio && <Card>
      <Heading>{t("Запись приёма", "Қабылдау жазбасы")}</Heading>
      <Recorder disabled={action.busy} onDone={bytes => action.run(async () => setReceipt(await send(`/doctor/visits/${visitId}/voice`, bytes, "visit-" + visitId)))} />
      {receipt && <Small>{t("Сохранено на сервере приложения", "Қолданба серверінде сақталды")} · {Math.ceil(receipt.size / 1024)} КБ</Small>}
    </Card>}
    {c.transcript && <Card>
      <Heading>{t("Черновик протокола", "Хаттама жобасы")}</Heading>
      <Small>{t("По строке на реплику, например «Жалобы: кашель три дня».", "Әр жолға бір сөйлем, мысалы «Шағымдар: ...».")}</Small>
      <Field multiline value={text} onChangeText={setText} placeholder={t("Расшифровка", "Транскрипция")} />
      {c.external && <Row style={{ justifyContent: "space-between" }}>
        <Label>{t("Подсказки ИИ (дословные фрагменты)", "ЖИ кеңестері")}</Label>
        <Switch value={useAi} onValueChange={setUseAi} />
      </Row>}
      <Row>
        <Button style={{ flex: 1 }} label={t("По тексту", "Мәтін бойынша")} disabled={action.busy || !text.trim()}
          onPress={() => void action.run(async () => open(await post<Draft>(`/doctor/visits/${visitId}/voice/draft`, { segments: segments(), use_ai: useAi })))} />
        {receipt && c.external && <Button style={{ flex: 1 }} tone="secondary" label={t("По записи", "Жазба бойынша")} disabled={action.busy}
          onPress={() => void action.run(async () => open(await post<Draft>(`/doctor/visits/${visitId}/voice/draft`, { audio_id: receipt.audio_id, use_ai: useAi })))} />}
      </Row>
    </Card>}
    <ErrorLine text={action.error} />
    {draft && <>
      {draft.fields.map(f => <FieldCard key={f.id} field={f} value={values[f.id] ?? ""} onChange={v => setValues({ ...values, [f.id]: v })} />)}
      <Hint>{t("Сохранение не публикует протокол. Публикация — отдельной кнопкой в протоколе визита.", "Сақтау хаттаманы жарияламайды.")}</Hint>
      <Button label={draft.reviewed ? t("Проверено", "Тексерілді") : t("Проверил и сохраняю", "Тексердім, сақтаймын")}
        disabled={action.busy || !!draft.reviewed || draft.fields.some(f => f.origin === "conflict" && !values[f.id]?.trim())}
        onPress={() => void action.run(async () => {
          const fields = Object.fromEntries(Object.entries(values).filter(([, v]) => v.trim()));
          open(await post<Draft>(`/doctor/visits/${visitId}/voice/draft/review`, { draft_id: draft.id, fields, confirmed: true }));
        })} />
    </>}
  </>;
}

function DoctorPicker() {
  const { t, today } = useApp();
  const [day, setDay] = useState(today);
  const [visit, setVisit] = useState<string | null>(null);
  const valid = /^\d{4}-\d{2}-\d{2}$/.test(day);
  const { value, error } = useLoad<Appointment[]>(valid ? `/doctor/schedule?date=${day}` : undefined);
  const booked = (value ?? []).filter(a => a.visit_id);
  return <>
    <Card>
      <Label>{t("Дата приёма", "Қабылдау күні")}</Label>
      <Field value={day} onChangeText={v => { setDay(v); setVisit(null); }} placeholder="2026-12-10" />
      <State error={error} empty={value && !booked.length ? t("Записей нет", "Жазба жоқ") : undefined} />
      {booked.map(a => <Choice key={a.visit_id!} active={visit === a.visit_id} label={`${a.slot.start.slice(11, 16)} · ${a.patient_name} · ${a.service}`} onPress={() => setVisit(a.visit_id)} />)}
    </Card>
    {visit && <DoctorVisit key={visit} visitId={visit} />}
  </>;
}

function PatientPicker() {
  const { t } = useApp();
  const { value, error } = useLoad<Visit[]>("/patient/visits");
  const [visit, setVisit] = useState<string | null>(null);
  const list = (value ?? []).filter(v => !["cancelled", "no_show"].includes(v.status));
  const chosen = list.find(v => v.id === visit);
  return <>
    <Hint>{t("Запись приёма и обработка — только с вашего согласия. Отказ не влияет на приём.", "Қабылдауды жазу тек сіздің келісіміңізбен.")}</Hint>
    <Card>
      <State error={error} empty={value && !list.length ? t("Визитов нет", "Қабылдау жоқ") : undefined} />
      {list.map(v => <Choice key={v.id} active={visit === v.id} label={`${when(v.slot.start)} · ${v.service}`} onPress={() => setVisit(v.id)} />)}
    </Card>
    {chosen && <PatientConsent key={chosen.id} visit={chosen} />}
  </>;
}

export default function Stage5() {
  const { t, role } = useApp();
  return <>
    <Title>{t("Голос и черновик протокола", "Дауыс және хаттама жобасы")}</Title>
    {role === "patient" ? <PatientPicker /> : <DoctorPicker />}
  </>;
}
