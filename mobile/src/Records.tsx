import React, { useState } from "react";
import { Platform, View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import * as Sharing from "expo-sharing";
import { File as DeviceFile, Paths } from "expo-file-system";
import { ApiError, newKey } from "./api";
import { useAction, useApp, useLoad } from "./context";
import { date, dayOffset, money, taskLabel, when } from "./format";
import type { components } from "./api/schema";
import type { Analysis, Appointment, Chart, Document, Entry, Language, Task, Visit } from "./types";
import { Badge, Button, Card, Choice, ErrorLine, Group, Heading, Hint, Label, ListLink, Row, Small, State, Title, colors } from "./ui";

type Plan = components["schemas"]["Plan"];
type Protocol = components["schemas"]["Protocol"];

const LIMIT = 10 * 1024 * 1024;
const id = (value: string) => encodeURIComponent(value);

/* ───────────── Files shared by tasks, messages and records ───────────── */

export type Picked = { name: string; bytes: Uint8Array; key: string };

/** Pick one PDF / JPEG / PNG / HEIC up to 10 MiB. A new key is created per chosen file. */
export async function pickFile(): Promise<Picked | null> {
  const result = await DocumentPicker.getDocumentAsync({
    type: ["application/pdf", "image/jpeg", "image/png", "image/heic", "image/heif"],
    copyToCacheDirectory: true,
    multiple: false,
  });
  if (result.canceled || !result.assets?.length) return null;
  const asset = result.assets[0];
  if (asset.size != null && asset.size > LIMIT) throw new ApiError(413, "file_too_large");
  const bytes = Platform.OS === "web" && asset.file
    ? new Uint8Array(await asset.file.arrayBuffer())
    : await new DeviceFile(asset.uri).bytes();
  if (!bytes.length) throw new ApiError(415, "unsupported_file_type");
  if (bytes.length > LIMIT) throw new ApiError(413, "file_too_large");
  return { name: asset.name || "file", bytes, key: newKey() };
}

function extension(bytes: Uint8Array, disposition: string | null) {
  const named = disposition?.match(/filename="[^"]*\.([A-Za-z0-9]{1,5})"/)?.[1];
  if (named) return named.toLowerCase();
  if (bytes[0] === 0x25 && bytes[1] === 0x50 && bytes[2] === 0x44 && bytes[3] === 0x46) return "pdf";
  if (bytes[0] === 0xff && bytes[1] === 0xd8) return "jpg";
  if (bytes[0] === 0x89 && bytes[1] === 0x50) return "png";
  if (String.fromCharCode(...bytes.slice(4, 12)).startsWith("ftyphei")) return "heic";
  return "txt";
}
const mime: Record<string, string> = { pdf: "application/pdf", jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", heic: "image/heic", txt: "text/plain" };

/** Download through the authorised session and hand the file to the system viewer. */
export function useOpenDocument() {
  const { raw, role } = useApp();
  const action = useAction();
  const open = (documentId: string, patientId?: string) => action.run(async () => {
    const path = role === "doctor"
      ? `/doctor/patients/${id(patientId ?? "")}/documents/${id(documentId)}/download`
      : `/patient/documents/${id(documentId)}/download`;
    const response = await raw(path);
    const bytes = new Uint8Array(await response.arrayBuffer());
    const ext = extension(bytes, response.headers.get("Content-Disposition"));
    const type = mime[ext] ?? "application/octet-stream";
    if (Platform.OS === "web") {
      const url = URL.createObjectURL(new Blob([bytes], { type }));
      window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      return;
    }
    // Neutral file name: no patient data in the cache path.
    const file = new DeviceFile(Paths.cache, `mydoc-${Date.now()}.${ext}`);
    file.create({ overwrite: true });
    file.write(bytes);
    if (await Sharing.isAvailableAsync()) await Sharing.shareAsync(file.uri, { mimeType: type });
  }, false);
  return { open, busy: action.busy, error: action.error };
}

export function DocButton({ documentId, label, patientId }: { documentId: string; label?: string; patientId?: string }) {
  const { t } = useApp();
  const { open, busy, error } = useOpenDocument();
  return <View style={{ gap: 4 }}>
    <Button tone="secondary" icon="file" label={busy ? t("Открываем…", "Ашылуда…") : label || t("Открыть файл", "Файлды ашу")} disabled={busy} onPress={() => void open(documentId, patientId)} />
    <ErrorLine text={error} />
  </View>;
}

/** Choose existing documents of a branch or upload a new one. Removing from the draft keeps the file in MyDoc. */
export function Attachments({ value, onChange, branchId, clinicId, max = 5, single = false }:
  { value: Document[]; onChange: (docs: Document[]) => void; branchId: string; clinicId: string; max?: number; single?: boolean }) {
  const { t, upload, branchId: current, clinicId: currentClinic, features, branch } = useApp();
  const [browse, setBrowse] = useState(false);
  const [pending, setPending] = useState<Picked | null>(null);
  const docs = useLoad<Document[]>(browse && features.includes("documents") ? "/patient/documents" : undefined);
  const { run, busy, error } = useAction();
  const here = current === branchId && currentClinic === clinicId;
  const full = value.length >= (single ? 1 : max);
  const add = (doc: Document) => onChange(single ? [doc] : [...value.filter(d => d.id !== doc.id), doc]);
  const send = (file: Picked) => run(async () => {
    const doc = await upload<Document>(file.bytes, file.key);
    setPending(null);
    add(doc);
  });
  const choose = () => run(async () => {
    const file = await pickFile();
    if (!file) return;
    setPending(file);
    const doc = await upload<Document>(file.bytes, file.key);
    setPending(null);
    add(doc);
  });
  const available = (docs.value ?? []).filter(d => d.branch_id === branchId && d.clinic_id === clinicId && !value.some(v => v.id === d.id));
  return <View style={{ gap: 10 }}>
    {value.map(doc => <Row key={doc.id} style={{ justifyContent: "space-between" }}>
      <View style={{ flex: 1 }}><Label style={{ fontWeight: "600" }}>{doc.name}</Label><Small>{date(doc.date)}</Small></View>
      <Button tone="quiet" icon="x" label={t("Убрать", "Алып тастау")} onPress={() => onChange(value.filter(d => d.id !== doc.id))} />
    </Row>)}
    {value.length > 0 && <Small>{t("Если убрать вложение, документ останется в медкарте.", "Тіркемені алып тастасаңыз, құжат медкартада қалады.")}</Small>}
    {pending && <Card style={{ backgroundColor: colors.bg }}>
      <Label>{busy ? t("Загружаем файл…", "Файл жүктелуде…") : t("Файл не загружен", "Файл жүктелмеді")}</Label>
      {!busy && <Row><Button style={{ flex: 1 }} label={t("Повторить загрузку", "Қайта жүктеу")} onPress={() => void send(pending)} />
        <Button tone="quiet" label={t("Отменить", "Болдырмау")} onPress={() => setPending(null)} /></Row>}
    </Card>}
    <ErrorLine text={error} />
    {!full && !pending && <>
      <Group>
        {features.includes("documents") && <Button tone="secondary" icon="folder" label={t("Из медкарты", "Медкартадан")} onPress={() => setBrowse(v => !v)} />}
        {here && features.includes("documents") && <Button tone="secondary" icon="upload" disabled={busy} label={t("Загрузить файл", "Файл жүктеу")} onPress={() => void choose()} />}
      </Group>
      {here
        ? <Hint>{t(`Файл сохранится в медкарте филиала «${branch}» и будет доступен лечащему врачу. PDF, JPEG, PNG или HEIC до 10 МиБ.`,
          `Файл «${branch}» филиалының медкартасында сақталады және емдеуші дәрігерге қолжетімді болады. 10 МиБ дейін PDF, JPEG, PNG немесе HEIC.`)}</Hint>
        : <Hint>{t("Загрузка доступна в филиале визита. Смените филиал, чтобы загрузить файл.", "Жүктеу қабылдау филиалында қолжетімді. Файлды жүктеу үшін филиалды ауыстырыңыз.")}</Hint>}
      {browse && (docs.value ? available.length
        ? <Card style={{ backgroundColor: colors.bg }}>{available.map(doc =>
          <ListLink key={doc.id} icon="file-text" label={doc.name} sub={date(doc.date)} onPress={() => { add(doc); setBrowse(false) }} />)}</Card>
        : <Small>{t("Подходящих документов нет.", "Сәйкес құжаттар жоқ.")}</Small>
        : <State error={docs.error} />)}
    </>}
  </View>;
}

/* ───────────── Labels ───────────── */

export const visitStatus = (status: string, t: Language) => ({
  created: t("Создана", "Жасалды"), confirmed: t("Подтверждена", "Расталды"), arrived: t("Пациент пришёл", "Пациент келді"),
  in_progress: t("Идёт приём", "Қабылдау жүріп жатыр"), completed: t("Завершён", "Аяқталды"), cancelled: t("Отменена", "Болдырылмады"),
  no_show: t("Неявка", "Келмеді"), free: t("Свободно", "Бос"),
}[status] ?? status);

function Strings({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return <View style={{ gap: 4 }}><Small style={{ fontWeight: "700" }}>{title}</Small>{items.map((v, i) => <Label key={i}>• {v}</Label>)}</View>;
}

function EntryCard({ entry, highlight, onPress }: { entry: Entry; highlight?: boolean; onPress?: () => void }) {
  const { t } = useApp();
  return <Card style={highlight ? { borderColor: colors.primary, borderWidth: 2 } : undefined}>
    <Row style={{ justifyContent: "space-between" }}><Heading style={{ fontSize: 17 }}>{date(entry.date)} · {entry.doctor}</Heading></Row>
    <Label>{entry.conclusion || <Small>{t("Заключение не заполнено", "Қорытынды толтырылмаған")}</Small>}</Label>
    <Strings title={t("Рекомендации", "Ұсыныстар")} items={entry.recommendations} />
    <Strings title={t("Назначения", "Тағайындаулар")} items={entry.prescriptions} />
    {onPress && <Button tone="secondary" label={t("Подробнее", "Толығырақ")} onPress={onPress} />}
  </Card>;
}

/* ───────────── Patient: medical record ───────────── */

type Section = "visits" | "history" | "analyses" | "documents";

export function Records() {
  const { t, role, features } = useApp();
  const all: { key: Section; label: string }[] = [
    { key: "visits", label: t("Визиты", "Қабылдаулар") },
    { key: "history", label: t("История", "Тарих") },
    { key: "analyses", label: t("Анализы", "Талдаулар") },
    { key: "documents", label: t("Документы", "Құжаттар") },
  ];
  const sections = all.filter(s => features.includes(s.key));
  const [section, setSection] = useState<Section | undefined>(sections[0]?.key);
  if (role === "doctor") return <Schedule />;
  return <>
    <Title>{t("Медкарта", "Медкарта")}</Title>
    {!sections.length ? <State empty={t("В этом филиале медкарта недоступна.", "Бұл филиалда медкарта қолжетімсіз.")} /> : <>
      <Group>{sections.map(s => <Choice key={s.key} label={s.label} active={section === s.key} onPress={() => setSection(s.key)} />)}</Group>
      {section === "visits" && <Visits />}
      {section === "history" && <HistoryList />}
      {section === "analyses" && <Analyses />}
      {section === "documents" && <Documents />}
    </>}
  </>;
}

function Visits() {
  const { t, go, features } = useApp();
  const upcoming = useLoad<Visit[]>("/patient/visits?status=upcoming");
  const past = useLoad<Visit[]>("/patient/visits?status=past");
  const row = (v: Visit) => <ListLink key={v.id} icon={v.status === "cancelled" ? "x-circle" : "calendar"} label={v.service}
    sub={`${when(v.slot.start)} · ${v.doctor} · ${v.branch} · ${visitStatus(v.status, t)}`} onPress={() => go({ name: "visit", id: v.id })} />;
  return <>
    {features.includes("booking") && <Button icon="plus" label={t("Записаться", "Жазылу")} onPress={() => go({ name: "slots" })} />}
    <Heading>{t("Предстоящие", "Алдағы")}</Heading>
    {upcoming.value ? upcoming.value.length ? <Card>{upcoming.value.map(row)}</Card>
      : <State empty={t("Предстоящих визитов нет.", "Алдағы қабылдаулар жоқ.")} /> : <State error={upcoming.error} />}
    <Heading>{t("Прошедшие", "Өткен")}</Heading>
    {past.value ? past.value.length ? <Card>{past.value.map(row)}</Card>
      : <State empty={t("Прошедших визитов нет.", "Өткен қабылдаулар жоқ.")} /> : <State error={past.error} />}
  </>;
}

function HistoryList() {
  const { t, go } = useApp();
  const history = useLoad<Entry[]>("/patient/history");
  if (!history.value) return <State error={history.error} />;
  if (!history.value.length) return <State empty={t("Опубликованных заключений пока нет.", "Жарияланған қорытындылар әзірге жоқ.")} />;
  return <>{history.value.map(e => <EntryCard key={e.visit_id} entry={e} onPress={() => go({ name: "history", visitId: e.visit_id })} />)}</>;
}

function Analyses() {
  const { t, go, features } = useApp();
  const analyses = useLoad<Analysis[]>("/patient/analyses");
  if (!analyses.value) return <State error={analyses.error} />;
  if (!analyses.value.length) return <State empty={t("Результатов анализов нет.", "Талдау нәтижелері жоқ.")} />;
  return <>{analyses.value.map(a => <Card key={a.id}>
    <Heading style={{ fontSize: 17 }}>{a.name}</Heading>
    <Small>{date(a.date)}</Small>
    <Label>{a.result}</Label>
    {features.includes("documents") && a.document_ids.map(d => <DocButton key={d} documentId={d} />)}
    {features.includes("messages") && <Button tone="quiet" icon="message-circle" label={t("Задать вопрос врачу", "Дәрігерге сұрақ қою")}
      onPress={() => go({ name: "ask", source: { analysisId: a.id, topic: "result" } })} />}
  </Card>)}</>;
}

const kindName = (kind: string, t: Language) => ({
  study: t("Анализ", "Талдау"), upload: t("Ваш файл", "Сіздің файлыңыз"), protocol: t("Протокол", "Хаттама"), contract: t("Договор", "Шарт"),
  consent: t("Согласие", "Келісім"), certificate: t("Справка", "Анықтама"), receipt: t("Чек", "Чек"), photo: t("Фото", "Фото"),
  video: t("Видео", "Бейне"), ultrasound: t("УЗИ", "УДЗ"),
}[kind] ?? kind);

function Documents() {
  const { t } = useApp();
  const docs = useLoad<Document[]>("/patient/documents");
  const { open, busy, error } = useOpenDocument();
  if (!docs.value) return <State error={docs.error} />;
  if (!docs.value.length) return <State empty={t("Документов нет.", "Құжаттар жоқ.")} />;
  return <Card>
    <ErrorLine text={error} />
    {docs.value.map(d => <ListLink key={d.id} icon="file-text" label={d.name} sub={`${kindName(d.kind, t)} · ${date(d.date)}`}
      onPress={() => { if (!busy) void open(d.id) }} />)}
  </Card>;
}

/* ───────────── Patient: one visit ───────────── */

export function History({ id: visitId }: { id: string }) {
  const { t, go, features } = useApp();
  const entries = useLoad<Entry[]>(`/patient/history?visit_id=${id(visitId)}`);
  const docs = useLoad<Document[]>(features.includes("documents") ? `/patient/documents?visit_id=${id(visitId)}` : undefined);
  const plans = useLoad<Plan[]>(features.includes("care") ? `/patient/plans?visit_id=${id(visitId)}` : undefined);
  const { open, busy, error } = useOpenDocument();
  const entry = entries.value?.find(e => e.visit_id === visitId);
  const tasks: Task[] = plans.value?.flatMap(p => p.tasks) ?? [];
  if (!entries.value) return <State error={entries.error} />;
  if (!entry) return <State empty={t("Заключение по визиту ещё не опубликовано.", "Қабылдау қорытындысы әлі жарияланбаған.")} />;
  return <>
    <Title>{t("Итоги визита", "Қабылдау қорытындысы")}</Title>
    <EntryCard entry={entry} />
    {tasks.length > 0 && <Card>
      <Heading style={{ fontSize: 17 }}>{t("На контроле", "Бақылауда")}</Heading>
      {tasks.map(task => <ListLink key={task.id} icon="check-square" label={task.prescription} sub={`${t("до", "дейін")} ${date(task.due_date)} · ${taskLabel(task, t)}`}
        onPress={() => go({ name: "task", id: task.id })} />)}
    </Card>}
    {docs.value && docs.value.length > 0 && <Card>
      <Heading style={{ fontSize: 17 }}>{t("Документы визита", "Қабылдау құжаттары")}</Heading>
      <ErrorLine text={error} />
      {docs.value.map(d => <ListLink key={d.id} icon="file-text" label={d.name} sub={kindName(d.kind, t)} onPress={() => { if (!busy) void open(d.id) }} />)}
    </Card>}
    {features.includes("documents") && entry.document_ids.filter(d => !docs.value?.some(v => v.id === d)).map(d =>
      <DocButton key={d} documentId={d} label={t("Протокол приёма", "Қабылдау хаттамасы")} />)}
    {features.includes("messages") && <Button icon="message-circle" label={t("Задать вопрос врачу", "Дәрігерге сұрақ қою")}
      onPress={() => go({ name: "ask", source: { visitId, topic: "recommendation" } })} />}
    <Hint>{t("Сведения из МИС клиники. Решения о лечении принимает врач.", "Мәліметтер емхананың МАЖ-нен алынды. Ем туралы шешімді дәрігер қабылдайды.")}</Hint>
  </>;
}

export function VisitDetails({ id: visitId }: { id: string }) {
  const { role } = useApp();
  return role === "doctor" ? <DoctorVisit visitId={visitId} /> : <PatientVisit visitId={visitId} />;
}

function PatientVisit({ visitId }: { visitId: string }) {
  const { t, go, post, refresh, features, openIn } = useApp();
  const visit = useLoad<Visit>(`/patient/visits/${id(visitId)}`);
  const { run, busy, error } = useAction();
  const [ask, setAsk] = useState(false);
  const [key, setKey] = useState(newKey);
  const [done, setDone] = useState(false);
  if (!visit.value) return <State error={visit.error} />;
  const v = visit.value;
  const past = v.status === "completed";
  // Cancel keeps its key until the outcome is known, so a retry is checked by MyDoc and not repeated.
  const cancel = () => run(async () => {
    await post<Visit>(`/patient/visits/${id(v.id)}/cancel`, undefined, key);
    setKey(newKey()); setDone(true); setAsk(false); refresh();
  });
  return <>
    <Title>{v.service}</Title>
    <Card>
      <Badge tone={v.status === "cancelled" ? "red" : past ? "grey" : "green"}>{visitStatus(v.status, t)}</Badge>
      <Heading style={{ fontSize: 17 }}>{when(v.slot.start)}</Heading>
      <Label>{v.doctor}</Label>
      <Small>{v.clinic} · {v.branch}</Small>
      <Small>{v.address}</Small>
      <Small>{v.slot.duration_minutes} {t("мин", "мин")} · {money(v.slot.price, t)}</Small>
    </Card>
    {done && <Card><Label>{t("Запись отменена.", "Жазылу болдырылмады.")}</Label></Card>}
    <ErrorLine text={error} />
    {v.can_reschedule && features.includes("booking") && <Button tone="secondary" icon="repeat" label={t("Перенести", "Ауыстыру")}
      onPress={() => openIn(v.slot.clinic_id, v.slot.branch_id, { name: "slots", serviceId: v.slot.service_id, reschedule: v.id })} />}
    {v.can_cancel && (ask
      ? <Card>
        <Label>{t("Отменить запись? Время освободится для других пациентов.", "Жазылуды болдырмайсыз ба? Уақыт басқа пациенттерге босайды.")}</Label>
        <Row><Button style={{ flex: 1 }} tone="danger" disabled={busy} label={busy ? t("Проверяем…", "Тексерілуде…") : t("Отменить запись", "Жазылуды болдырмау")} onPress={() => void cancel()} />
          <Button tone="quiet" label={t("Нет", "Жоқ")} onPress={() => setAsk(false)} /></Row>
      </Card>
      : <Button tone="quiet" icon="x" label={t("Отменить запись", "Жазылуды болдырмау")} onPress={() => setAsk(true)} />)}
    {past && features.includes("history") && <Button tone="secondary" icon="file-text" label={t("Итоги визита", "Қабылдау қорытындысы")} onPress={() => go({ name: "history", visitId: v.id })} />}
    {past && features.includes("messages") && <Button tone="quiet" icon="message-circle" label={t("Задать вопрос врачу", "Дәрігерге сұрақ қою")}
      onPress={() => go({ name: "ask", source: { visitId: v.id, topic: "recommendation" } })} />}
  </>;
}

function DoctorVisit({ visitId }: { visitId: string }) {
  const { t, go } = useApp();
  const protocol = useLoad<Protocol>(`/doctor/visits/${id(visitId)}/protocol`);
  return <>
    <Title>{t("Визит", "Қабылдау")}</Title>
    {protocol.value ? <Card>
      <Badge tone={protocol.value.status === "published" ? "green" : "amber"}>
        {protocol.value.status === "published" ? t("Протокол опубликован", "Хаттама жарияланды") : t("Черновик протокола", "Хаттама жобасы")}</Badge>
      <Label>{protocol.value.prefill.patient_name}</Label>
      <Small>{protocol.value.prefill.clinic_name} · {t("обновлён", "жаңартылды")} {when(protocol.value.updated_at)}</Small>
      <Button tone="secondary" icon="user" label={t("Карта пациента", "Пациент картасы")}
        onPress={() => go({ name: "chart", patientId: protocol.value!.prefill.patient_id, visitId })} />
    </Card> : protocol.error ? <Card><Label>{t("Протокол ещё не создан.", "Хаттама әлі жасалмаған.")}</Label></Card> : <State />}
    <Button tone="secondary" icon="clipboard" label={t("Открыть приём", "Қабылдауды ашу")} onPress={() => go({ name: "stage6" })} />
  </>;
}

/* ───────────── Doctor: schedule and chart ───────────── */

export function Schedule() {
  const { t, today, go, features } = useApp();
  const [day, setDay] = useState(today);
  const list = useLoad<Appointment[]>(features.includes("schedule") ? `/doctor/schedule?date=${day}` : undefined);
  const days = Array.from({ length: 7 }, (_, i) => dayOffset(today, i - 1));
  return <>
    <Title>{t("Расписание", "Кесте")}</Title>
    <Group>{days.map(d => <Choice key={d} label={d === today ? t("Сегодня", "Бүгін") : date(d).slice(0, 5)} active={d === day} onPress={() => setDay(d)} />)}</Group>
    <Row>
      <Button tone="secondary" icon="chevron-left" label={t("Раньше", "Ертерек")} onPress={() => setDay(dayOffset(day, -1))} style={{ flex: 1 }} />
      <Button tone="secondary" icon="chevron-right" label={t("Позже", "Кейінірек")} onPress={() => setDay(dayOffset(day, 1))} style={{ flex: 1 }} />
    </Row>
    <Heading>{date(day)}</Heading>
    {!features.includes("schedule") ? <State empty={t("Расписание недоступно в этом филиале.", "Бұл филиалда кесте қолжетімсіз.")} />
      : !list.value ? <State error={list.error} />
        : !list.value.length ? <State empty={t("На эту дату приёмов нет.", "Бұл күнге қабылдау жоқ.")} />
          : <Card>{list.value.map(a => a.patient_id && a.visit_id
            ? <ListLink key={a.slot.id} icon="user" label={`${a.slot.start.slice(11, 16)} · ${a.patient_name ?? ""}`}
              sub={`${a.service} · ${visitStatus(a.status, t)}`}
              onPress={() => go({ name: "chart", patientId: a.patient_id!, visitId: a.visit_id! })} />
            : <Row key={a.slot.id} style={{ minHeight: 46, gap: 13 }}>
              <Label style={{ width: 52, color: colors.muted }}>{a.slot.start.slice(11, 16)}</Label>
              <Small>{a.service} · {visitStatus("free", t)}</Small>
            </Row>)}</Card>}
  </>;
}

export function PatientChart({ patientId, visitId }: { patientId: string; visitId?: string }) {
  const { t, go, features } = useApp();
  const chart = useLoad<Chart>(`/doctor/patients/${id(patientId)}/chart`);
  const tasks = useLoad<Task[]>(features.includes("care") ? "/doctor/follow-ups" : undefined);
  const { open, busy, error } = useOpenDocument();
  if (!chart.value) return <State error={chart.error} />;
  const c = chart.value;
  const mine = (tasks.value ?? []).filter(task => task.patient_id === patientId && task.queue !== "archived");
  const history = [...c.history].sort((a, b) => (a.visit_id === visitId ? -1 : b.visit_id === visitId ? 1 : 0));
  return <>
    <Title>{c.name}</Title>
    {visitId && <Button icon="clipboard" label={t("Открыть приём", "Қабылдауды ашу")} onPress={() => go({ name: "stage6" })} />}
    {mine.length > 0 && <Card>
      <Heading style={{ fontSize: 17 }}>{t("На контроле", "Бақылауда")}</Heading>
      {mine.map(task => <ListLink key={task.id} icon="check-square" label={task.prescription} sub={`${t("до", "дейін")} ${date(task.due_date)} · ${taskLabel(task, t)}`}
        onPress={() => go({ name: "task", id: task.id })} />)}
    </Card>}
    <Heading>{t("История", "Тарих")}</Heading>
    {history.length ? history.map(e => <EntryCard key={e.visit_id} entry={e} highlight={e.visit_id === visitId}
      onPress={() => go({ name: "visit", id: e.visit_id })} />)
      : <State empty={t("Опубликованных визитов нет.", "Жарияланған қабылдаулар жоқ.")} />}
    {c.analyses.length > 0 && <>
      <Heading>{t("Анализы", "Талдаулар")}</Heading>
      {c.analyses.map(a => <Card key={a.id}>
        <Label style={{ fontWeight: "700" }}>{a.name}</Label><Small>{date(a.date)}</Small><Label>{a.result}</Label>
        {a.document_ids.map(d => <DocButton key={d} documentId={d} patientId={patientId} />)}
      </Card>)}
    </>}
    {c.documents.length > 0 && <>
      <Heading>{t("Документы", "Құжаттар")}</Heading>
      <Card><ErrorLine text={error} />{c.documents.map(d => <ListLink key={d.id} icon="file-text" label={d.name} sub={`${kindName(d.kind, t)} · ${date(d.date)}`}
        onPress={() => { if (!busy) void open(d.id, patientId) }} />)}</Card>
    </>}
    {c.protocols.length > 0 && <>
      <Heading>{t("Протоколы", "Хаттамалар")}</Heading>
      <Card>{c.protocols.map(p => <Row key={p.id} style={{ justifyContent: "space-between" }}>
        <Small>{when(p.updated_at)}</Small>
        <Badge tone={p.status === "published" ? "green" : "amber"}>{p.status === "published" ? t("Опубликован", "Жарияланды") : t("Черновик", "Жоба")}</Badge>
      </Row>)}</Card>
    </>}
  </>;
}
