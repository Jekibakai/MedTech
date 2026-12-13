import { Opinions } from "./Opinions";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { ApiError } from "./api";
import { feedback, useAction, useApp, useLoad } from "./context";
import { caseLabel, date, money, topicName, when } from "./format";
import { Attachments, DocButton } from "./Records";
import { CheckInActions, ReplyToAngime } from "./CheckIn";
import { VoiceNote, VoiceRecorder } from "./stages/Stage5";
import type { components } from "../api/schema";
import type { Appointment, Case, Contact, Document, Language, Message, Receipt, Source, Task, Topic, Visit } from "./types";
import { Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Hint, Label, ListLink, Row, Small, State, Title, colors } from "./ui";

type Assistance = components["schemas"]["Assistance"];
type AssistBody = components["schemas"]["AssistRequest"];
type Page = Omit<components["schemas"]["Messages"], "items"> & { items: Message[] };
type Status = Case["status"];
const id = (value: string) => encodeURIComponent(value);
const EMERGENCY_RU = "Чат не предназначен для экстренной помощи.";

const statusTone = (status: Status) => ({ new: "purple", in_progress: "green", waiting_patient: "amber", resolved: "grey" } as const)[status];

/* ───────────── Case list ───────────── */

export function Messages() {
  const { t, role, features, go } = useApp();
  const [status, setStatus] = useState<Status | undefined>();
  const enabled = features.includes("messages");
  const list = useLoad<Case[]>(enabled ? `/${role}/cases` + (status ? "?status=" + status : "") : undefined);
  const doctor = role === "doctor";
  const filters: { key?: Status; label: string }[] = [
    { label: t("Все", "Барлығы") },
    { key: "new", label: caseLabel("new", t) },
    { key: "in_progress", label: caseLabel("in_progress", t) },
    { key: "waiting_patient", label: caseLabel("waiting_patient", t) },
    { key: "resolved", label: caseLabel("resolved", t) },
  ];
  return <>
    <Title>{t("Сообщения", "Хабарлар")}</Title>
    {enabled && <Button tone="secondary" icon="users" label={t("Второе мнение", "Екінші пікір")} onPress={() => go({ name: "opinions" })} />}
    {!enabled ? <State empty={t("Сообщения недоступны в этом филиале.", "Бұл филиалда хабарлар қолжетімсіз.")} /> : <>
      {!doctor && <Button icon="edit" label={t("Новое обращение к врачу", "Дәрігерге жаңа өтініш")} onPress={() => go({ name: "ask", source: { topic: "recommendation" } })} />}
      <Group>{filters.map(f => <Choice key={f.key ?? "all"} label={f.label} active={status === f.key} onPress={() => setStatus(f.key)} />)}</Group>
      {!list.value ? <State error={list.error} /> : !list.value.length
        ? <State empty={t("Обращений пока нет.", "Өтініштер әзірге жоқ.")} />
        : <Card>{list.value.map(c => {
          const sub = [topicName(c.topic, t), caseLabel(c.status, t), when(c.last_message_at)];
          if (c.expected_reply_at && c.status !== "resolved" && c.status !== "waiting_patient") sub.push(t("ответ ожидается до ", "жауап күтіледі ") + when(c.expected_reply_at));
          return <ListLink key={c.id} icon={c.unread ? "message-square" : "message-circle"} accent={c.unread > 0}
            label={(c.check_in ? "Angime · " : "") + (doctor ? c.patient_name : c.doctor_name) + (c.unread ? ` · ${t("новых", "жаңа")}: ${c.unread}` : "")}
            sub={sub.join(" · ")} onPress={() => go({ name: "thread", id: c.id })} />;
        })}</Card>}
      <Hint>{t(EMERGENCY_RU + " При ухудшении самочувствия звоните 103.", "Чат шұғыл көмекке арналмаған. Жағдайыңыз нашарласа, 103 нөміріне қоңырау шалыңыз.")}</Hint>
    </>}
  </>;
}

/* ───────────── Thread ───────────── */

function merge(old: Message[], next: Message[]) {
  const map = new Map(old.map(m => [m.sequence, m]));
  next.forEach(m => map.set(m.sequence, m));
  return [...map.values()].sort((a, b) => a.sequence - b.sequence);
}

/** Conversation helper: reads the thread, changes nothing, needs no Idempotency-Key. */
function useAssist(caseId: string) {
  const { raw, role, t } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ask = async (body: AssistBody): Promise<Assistance | null> => {
    setBusy(true); setError("");
    try {
      const response = await raw(`/${role}/cases/${id(caseId)}/assist`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      return await response.json() as Assistance;
    } catch (e) {
      setError(e instanceof ApiError && e.code === "external_ai_disabled" ? t("Автоматическая обработка не разрешена.", "Автоматты өңдеуге рұқсат жоқ.")
        : e instanceof ApiError && (e.code === "ai_unavailable" || e.status === 503) ? t("Помощник недоступен. Переписка работает как обычно.", "Көмекші қолжетімсіз. Хат алмасу әдеттегідей жұмыс істейді.")
          : feedback(e, t));
      return null;
    } finally { setBusy(false) }
  };
  return { ask, busy, error };
}

function MachineText({ result }: { result: Assistance }) {
  const { t } = useApp();
  return <View style={{ gap: 4, borderLeftWidth: 3, borderColor: colors.purple, paddingLeft: 10 }}>
    {result.machine && <Badge tone="purple">{t("Машинный текст", "Машиналық мәтін")}</Badge>}
    <Label>{result.text}</Label>
  </View>;
}

/** Cursor paging: loads forward from the last known sequence, so a refresh only fetches new messages. */
function useMessages(base: string) {
  const { get, revision, t } = useApp();
  const [items, setItems] = useState<Message[]>([]);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const last = useRef(0);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, []);
  const load = useCallback(async (pages: number) => {
    let after = last.current;
    try {
      for (let i = 0; i < pages; i++) {
        const page = await get<Page>(`${base}?after=${after}&limit=50`);
        if (!alive.current) return;
        if (page.items.length) {
          last.current = Math.max(last.current, page.items[page.items.length - 1].sequence);
          setItems(old => merge(old, page.items));
        }
        setMore(page.next_after != null);
        if (page.next_after == null) break;
        after = page.next_after;
      }
      setError("");
    } catch (e) {
      if (alive.current) setError(feedback(e, t));
    } finally {
      if (alive.current) setReady(true);
    }
  }, [base, get, t]);
  useEffect(() => { void load(4) }, [load, revision]);
  return { items, more, error, ready, loadMore: () => void load(1) };
}

function eventLabel(m: Message, t: Language) {
  switch (m.event) {
    case "submission": return t("Результат отправлен на проверку", "Нәтиже тексеруге жіберілді");
    case "decision": return m.decision === "accepted" ? t("Результат принят", "Нәтиже қабылданды") : t("Нужно уточнение по результату", "Нәтиже бойынша нақтылау қажет");
    case "request_documents": return t("Врач запросил документ", "Дәрігер құжат сұрады");
    case "suggest_visit": return t("Врач предлагает повторный приём", "Дәрігер қайта қабылдауды ұсынады");
    case "resolve": return t("Вопрос закрыт", "Сұрақ жабылды");
    case "take": return t("Врач взял обращение в работу", "Дәрігер өтінішті қарауға алды");
    case "voice": return t("Голосовое сообщение", "Дауыстық хабар");
    default: return "";
  }
}

export function Thread({ id: caseId }: { id: string }) {
  const { t, role, go, post, features } = useApp();
  const doctor = role === "doctor";
  const base = `/${role}/cases/${id(caseId)}`;
  const info = useLoad<Case>(base);
  const { items, more, error, ready, loadMore } = useMessages(base + "/messages");
  const read = useRef(0);
  const [draft, setDraft] = useState<{ text: string; n: number }>();
  const c = info.value;
  useEffect(() => {
    const max = items.length ? items[items.length - 1].sequence : 0;
    if (!c || !max || max <= read.current || !c.unread) return;
    read.current = max;
    post<Receipt>(base + "/read", { through: max }).catch(() => { read.current = 0 });
  }, [items, c, base, post]);
  if (!c) return <State error={info.error} />;
  const counterpart = doctor ? c.patient_name : c.doctor_name;
  return <>
    <Card>
      <Row style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <View style={{ flex: 1, gap: 2 }}>
          <Heading>{counterpart}</Heading>
          <Small>{topicName(c.topic, t)} · {c.clinic_name}</Small>
        </View>
        <Badge tone={statusTone(c.status)}>{caseLabel(c.status, t)}</Badge>
      </Row>
      {c.prescription && <Small>{t("Назначение", "Тағайындау")}: <Label>{c.prescription}</Label>
        {c.prescription_version ? ` · ${t("редакция", "нұсқа")} ${c.prescription_version}` : ""}
        {c.prescription_current === false ? ` · ${t("есть новая редакция", "жаңа нұсқасы бар")}` : ""}</Small>}
      {c.expected_reply_at && c.status !== "resolved" && <Small>{t("Ответ ожидается до", "Жауап күтіледі")} {when(c.expected_reply_at)}</Small>}
      <Group>
        {c.task_id && features.includes("care") && <Button tone="secondary" icon="check-square" label={t("Назначение", "Тағайындау")} onPress={() => go({ name: "task", id: c.task_id! })} />}
        {doctor && c.can_open_chart && c.status !== "resolved" && <Button tone="secondary" icon="users" label={t("Второе мнение", "Екінші пікір")} onPress={() => go({ name: "consult", patientId: c.patient_id, visitId: c.visit_id, caseId })} />}
        {doctor && c.can_open_chart && <Button tone="secondary" icon="user" label={t("Карта", "Карта")} onPress={() => go({ name: "chart", patientId: c.patient_id, visitId: c.visit_id })} />}
        {!doctor && features.includes("history") && <Button tone="quiet" icon="file-text" label={t("Итоги визита", "Қабылдау қорытындысы")} onPress={() => go({ name: "history", visitId: c.visit_id })} />}
      </Group>
    </Card>
    <Opinions caseId={caseId} />
    {!ready ? <State /> : !items.length && !error ? <State empty={t("Сообщений пока нет.", "Хабарлар әзірге жоқ.")} /> : null}
    {items.map(m => <React.Fragment key={m.sequence}>
      <Bubble m={m} c={c} />
      {m.event === "check_in" && <CheckInActions c={c} message={m} />}
    </React.Fragment>)}
    {error ? <ErrorLine text={error} /> : null}
    {more && <Button tone="secondary" label={t("Показать следующие сообщения", "Келесі хабарларды көрсету")} onPress={loadMore} />}
    {doctor && <DoctorAssist c={c} onDraft={text => setDraft(old => ({ text, n: (old?.n ?? 0) + 1 }))} />}
    {!doctor && c.can_reply && c.check_in && !c.check_in.reply && c.version === 1 && c.prescription_current
      ? <ReplyToAngime c={c} /> : <Composer c={c} draft={draft} />}
    {!doctor && <RecipientHint c={c} items={items} />}
    {doctor && c.status !== "resolved" && <DoctorActions c={c} />}
    {!doctor && <Small>{t(EMERGENCY_RU, "Чат шұғыл көмекке арналмаған.")}</Small>}
  </>;
}

function Bubble({ m, c }: { m: Message; c: Case }) {
  const { t, role } = useApp();
  const own = m.author === role;
  const author = own ? t("Вы", "Сіз") : m.author === "angime" ? "Angime" : m.author === "doctor" ? c.doctor_name : c.patient_name;
  const label = eventLabel(m, t);
  const { kk } = useApp();
  const assist = useAssist(c.id);
  const [extra, setExtra] = useState<Assistance>();
  const voice = m.event === "voice" && !!m.audio_id;
  const run = async (action: "translate" | "transcribe") => {
    const result = await assist.ask({ action, language: action === "translate" ? (kk ? "ru" : "kk") : (kk ? "kk" : "ru"), sequence: m.sequence, use_ai: true });
    if (result) setExtra(result);
  };
  return <View style={{ alignItems: own ? "flex-end" : "flex-start" }}>
    <Card style={{ maxWidth: "92%", padding: 14, gap: 8, backgroundColor: own ? colors.soft : colors.paper }}>
      <Small style={{ fontWeight: "600" }}>{author} · {when(m.sent_at)}</Small>
      {label ? <Badge tone={m.event === "decision" ? (m.decision === "accepted" ? "green" : "amber") : m.event === "voice" ? "purple" : "grey"}>{label}</Badge> : null}
      {m.event === "voice" && <VoiceNote caseId={c.id} audioId={m.audio_id ?? undefined} />}
      {m.text ? <Label>{m.text}</Label> : null}
      {(m.document_ids ?? []).map(d => <DocButton key={d} documentId={d} patientId={role === "doctor" ? c.patient_id : undefined} />)}
      {m.event === "suggest_visit" && role === "patient" && <RepeatVisit m={m} c={c} />}
      {extra ? <MachineText result={extra} /> : (m.text || voice) && <Button tone="quiet" disabled={assist.busy}
        label={assist.busy ? t("Обрабатываем…", "Өңделуде…") : voice && !m.text ? t("Расшифровать", "Мәтінге айналдыру") : kk ? t("Перевести", "Орысшаға аудару") : t("Перевести на казахский", "Аудару")}
        onPress={() => void run(voice && !m.text ? "transcribe" : "translate")} />}
      <ErrorLine text={assist.error} />
    </Card>
  </View>;
}

function RepeatVisit({ m, c }: { m: Message; c: Case }) {
  const { t, go, post, refresh, features, openIn } = useApp();
  const { run, busy, error } = useAction();
  const [linked, setLinked] = useState<string>();
  const existing = m.existing_visit_ids ?? [];
  if (!m.service_id || !features.includes("booking")) return <Small>{t("Запишитесь через регистратуру клиники.", "Емхана тіркеушісі арқылы жазылыңыз.")}</Small>;
  const link = (visitId: string) => run(async () => {
    const receipt = await post<Receipt>(`/patient/cases/${id(c.id)}/repeat-visits`, { sequence: m.sequence, visit_id: visitId });
    setLinked(receipt.linked_visit_id ?? visitId);
    refresh();
  });
  if (linked) return <Badge tone="green">{t("Запись связана с предложением врача", "Жазылу дәрігер ұсынысымен байланыстырылды")}</Badge>;
  return <View style={{ gap: 8 }}>
    {existing.length > 0 && <>
      <Small>{t("У вас уже есть запись на эту услугу. Можно указать её как повторный приём.", "Сізде бұл қызметке жазылу бар. Оны қайта қабылдау ретінде көрсетуге болады.")}</Small>
      {existing.map(v => <Row key={v}>
        <Button style={{ flex: 1 }} tone="secondary" disabled={busy} label={t("Это мой повторный приём", "Бұл менің қайта қабылдауым")} onPress={() => void link(v)} />
        <Button tone="quiet" label={t("Запись", "Жазылу")} onPress={() => go({ name: "visit", id: v })} />
      </Row>)}
    </>}
    <Button icon="calendar" label={t("Выбрать время", "Уақыт таңдау")}
      onPress={() => openIn(c.clinic_id, c.branch_id, { name: "slots", serviceId: m.service_id!, repeat: { caseId: c.id, sequence: m.sequence } })} />
    <ErrorLine text={error} />
  </View>;
}

type Body = { text?: string; document_ids?: string[] };
type Outbox = { body: Body; state: "sending" | "unknown" | "failed"; error?: string };

function Composer({ c, draft }: { c: Case; draft?: { text: string; n: number } }) {
  const { t, role, post, refresh } = useApp();
  const doctor = role === "doctor";
  const question = !doctor && !!c.check_in?.reply && !c.check_in.question;
  const [text, setText] = useState(!doctor ? c.check_in?.draft ?? "" : "");
  // A draft only fills the field: the doctor edits and sends it manually.
  useEffect(() => { if (draft?.text) setText(draft.text) }, [draft]);
  const [docs, setDocs] = useState<Document[]>([]);
  const [outbox, setOutbox] = useState<Outbox>();
  const lock = useRef(false);
  const filesOnly = !doctor && !c.can_reply && c.can_send_requested_file;
  if (c.status === "resolved" || (!c.can_reply && !filesOnly)) return <Card>
    <Label>{c.status === "resolved" ? t("Вопрос закрыт. История доступна для чтения.", "Сұрақ жабылды. Тарихты оқуға болады.")
      : t("Ответить в этом диалоге сейчас нельзя. Свяжитесь с клиникой.", "Бұл диалогта қазір жауап беру мүмкін емес. Емханаға хабарласыңыз.")}</Label>
  </Card>;
  // The same body is re-sent on retry: the client reuses its Idempotency-Key and asks MyDoc first.
  const send = async (body: Body) => {
    if (lock.current) return;
    lock.current = true;
    setOutbox({ body, state: "sending" });
    try {
      await post<Receipt>(`/${role}/cases/${id(c.id)}/messages`, body);
      setOutbox(undefined); setText(""); setDocs([]);
      refresh();
    } catch (e) {
      setOutbox({ body, state: e instanceof ApiError && e.uncertain ? "unknown" : "failed", error: feedback(e, t, true) });
    } finally { lock.current = false }
  };
  const compose = (): Body => {
    const body: Body = {};
    if (text.trim() && !filesOnly) body.text = text.trim();
    if (docs.length) body.document_ids = docs.map(d => d.id);
    return body;
  };
  const empty = !(text.trim() && !filesOnly) && !docs.length;
  return <Card>
    {question && !filesOnly && <>
      <Heading>{t("Вопрос врачу", "Дәрігерге сұрақ")}</Heading>
      <Small>{c.doctor_name} · {t("Проверьте текст перед отправкой. Врач увидит вопрос и назначение.", "Мәтінді жібермес бұрын тексеріңіз. Дәрігер сұрақ пен тағайындауды көреді.")}</Small>
    </>}
    {filesOnly && <Small>{t("Врач запросил документ. Можно отправить только файл.", "Дәрігер құжат сұрады. Тек файл жіберуге болады.")}</Small>}
    {!filesOnly && <Field multiline maxLength={4000} value={text} onChangeText={setText} editable={!outbox || outbox.state === "failed"}
      placeholder={t("Сообщение", "Хабар")} />}
    {!doctor && <Attachments value={docs} onChange={setDocs} branchId={c.branch_id} clinicId={c.clinic_id} />}
    {outbox?.state === "sending" && <Small>{t("Отправляем…", "Жіберілуде…")}</Small>}
    {outbox?.state === "unknown" && <>
      <ErrorLine text={t("Итог отправки неизвестен.", "Жіберу нәтижесі белгісіз.")} />
      <Button tone="secondary" label={t("Проверить отправку", "Жіберуді тексеру")} onPress={() => void send(outbox.body)} />
    </>}
    {outbox?.state === "failed" && <ErrorLine text={outbox.error} />}
    {outbox?.state !== "unknown" && <Button icon="send" disabled={empty || outbox?.state === "sending"}
      label={question ? t("Отправить врачу", "Дәрігерге жіберу") : t("Отправить", "Жіберу")} onPress={() => void send(compose())} />}
    {c.can_reply && <VoiceRecorder caseId={c.id} onSent={() => refresh()} />}
  </Card>;
}

function DoctorAssist({ c, onDraft }: { c: Case; onDraft: (text: string) => void }) {
  const { t, kk } = useApp();
  const assist = useAssist(c.id);
  const [summary, setSummary] = useState<Assistance>();
  const [note, setNote] = useState("");
  const summarize = async () => { setNote(""); const r = await assist.ask({ action: "summary", language: kk ? "kk" : "ru", use_ai: false }); if (r) setSummary(r) };
  const draft = async () => {
    setNote("");
    const r = await assist.ask({ action: "draft", language: kk ? "kk" : "ru", use_ai: false });
    if (!r) return;
    if (r.text.trim()) { onDraft(r.text); setNote(t("Черновик вставлен в поле ответа. Проверьте и отправьте сами.", "Жоба жауап өрісіне қойылды. Тексеріп, өзіңіз жіберіңіз.")) }
    else setNote(t("Недостаточно данных — ответьте сами.", "Деректер жеткіліксіз — өзіңіз жауап беріңіз."));
  };
  return <Card>
    <Row>
      <Button style={{ flex: 1 }} tone="secondary" icon="align-left" disabled={assist.busy} label={t("Сводка", "Қысқаша")} onPress={() => void summarize()} />
      {c.can_reply && c.status !== "resolved" && <Button style={{ flex: 1 }} tone="secondary" icon="edit-3" disabled={assist.busy} label={t("Черновик ответа", "Жауап жобасы")} onPress={() => void draft()} />}
    </Row>
    {summary && (summary.text.trim() ? <MachineText result={summary} /> : <Small>{t("Недостаточно данных для сводки.", "Қысқаша мазмұнға деректер жеткіліксіз.")}</Small>)}
    {note ? <Small>{note}</Small> : null}
    <ErrorLine text={assist.error} />
  </Card>;
}

/** Optional hint after sending: organisational questions are often faster at the registration desk. The patient decides. */
function RecipientHint({ c, items }: { c: Case; items: Message[] }) {
  const { t, kk } = useApp();
  const assist = useAssist(c.id);
  const [result, setResult] = useState<Assistance>();
  const mine = [...items].reverse().find(m => m.author === "patient" && m.text);
  if (!mine || c.status === "resolved") return null;
  const check = async () => { const r = await assist.ask({ action: "classify", language: kk ? "kk" : "ru", sequence: mine.sequence, use_ai: false }); if (r) setResult(r) };
  return <View style={{ gap: 6 }}>
    {!result || !result.sources.includes(mine.sequence)
      ? <Button tone="quiet" icon="help-circle" disabled={assist.busy} label={t("Кому отправить этот вопрос?", "Бұл сұрақты кімге жіберу керек?")} onPress={() => void check()} />
      : <Card style={{ backgroundColor: colors.bg }}>
        {result.machine && <Badge tone="purple">{t("Машинный текст", "Машиналық мәтін")}</Badge>}
        <Label>{result.text}</Label>
        {result.recipient === "admin" && <Small>{t("Можно также обратиться в регистратуру клиники. Решать вам — сообщение врачу уже сохранено.",
          "Емхананың тіркеу бөліміне де хабарласуға болады. Шешім сізде — дәрігерге хабар сақталды.")}</Small>}
      </Card>}
    <ErrorLine text={assist.error} />
  </View>;
}

/* ───────────── Doctor actions ───────────── */

type Action = "take" | "request_documents" | "suggest_visit" | "resolve";

function useServiceChoices(c: Case, enabled: boolean) {
  const { get, today, features } = useApp();
  const tasks = useLoad<Task[]>(enabled && c.task_id && features.includes("care") ? "/doctor/follow-ups" : undefined);
  const [schedule, setSchedule] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    if (!enabled || !features.includes("schedule")) return;
    let valid = true;
    const days = Array.from({ length: 14 }, (_, i) => {
      const d = new Date(today + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + i); return d.toISOString().slice(0, 10);
    });
    Promise.all(days.map(d => get<Appointment[]>(`/doctor/schedule?date=${d}`).catch(() => [] as Appointment[]))).then(all => {
      if (!valid) return;
      const found = new Map<string, string>();
      all.flat().forEach(a => found.set(a.slot.service_id, a.service));
      setSchedule([...found].map(([id, name]) => ({ id, name })));
    });
    return () => { valid = false };
  }, [enabled, get, today, features]);
  const task = tasks.value?.find(v => v.id === c.task_id);
  const list = task?.service_id ? [{ id: task.service_id, name: task.prescription }] : [];
  schedule.forEach(s => { if (!list.some(l => l.id === s.id)) list.push(s) });
  return list;
}

function DoctorActions({ c }: { c: Case }) {
  const { t, post, refresh } = useApp();
  const [action, setAction] = useState<Action>();
  const [text, setText] = useState("");
  const [service, setService] = useState<string>();
  const services = useServiceChoices(c, action === "suggest_visit");
  const { run, busy, error, setError } = useAction();
  const go = (chosen: Action) => run(async () => {
    if (chosen === "request_documents" && !text.trim()) { setError(t("Укажите, какой документ нужен.", "Қандай құжат керек екенін көрсетіңіз.")); return }
    if (chosen === "suggest_visit" && !service) { setError(t("Выберите услугу.", "Қызметті таңдаңыз.")); return }
    const body: { action: Action; version: number; text?: string; service_id?: string } = { action: chosen, version: c.version };
    if (text.trim() && chosen !== "take") body.text = text.trim();
    if (chosen === "suggest_visit") body.service_id = service;
    await post<Receipt>(`/doctor/cases/${id(c.id)}/actions`, body);
    setAction(undefined); setText(""); setService(undefined);
    refresh();
  });
  const options: { key: Action; label: string }[] = [
    { key: "request_documents", label: t("Запросить документ", "Құжат сұрау") },
    { key: "suggest_visit", label: t("Предложить повторный приём", "Қайта қабылдауды ұсыну") },
    { key: "resolve", label: t("Закрыть вопрос", "Сұрақты жабу") },
  ];
  return <Card>
    <Heading style={{ fontSize: 17 }}>{t("Действия", "Әрекеттер")}</Heading>
    <ErrorLine text={error} />
    {c.status === "new" && <Button icon="user-check" disabled={busy} label={t("Взять в работу", "Қарауға алу")} onPress={() => void go("take")} />}
    <Group>{options.map(o => <Choice key={o.key} label={o.label} active={action === o.key} onPress={() => { setAction(action === o.key ? undefined : o.key); setError("") }} />)}</Group>
    {action && <>
      {action === "suggest_visit" && (services.length
        ? <Group>{services.map(s => <Choice key={s.id} label={s.name} active={service === s.id} onPress={() => setService(s.id)} />)}</Group>
        : <Small>{t("Ищем услуги в вашем расписании…", "Кестеңізден қызметтер ізделуде…")}</Small>)}
      <Field multiline maxLength={4000} value={text} onChangeText={setText}
        placeholder={action === "request_documents" ? t("Какой документ нужен (обязательно)", "Қандай құжат керек (міндетті)") : t("Комментарий (необязательно)", "Түсініктеме (міндетті емес)")} />
      {action === "resolve" && <Hint>{t("Закрытие вопроса не засчитывает проверку результата и не меняет назначение.", "Сұрақты жабу нәтиже тексеруін есептемейді және тағайындауды өзгертпейді.")}</Hint>}
      {action === "suggest_visit" && <Hint>{t("Запись создаётся только после подтверждения пациента.", "Жазылу тек пациент растағаннан кейін жасалады.")}</Hint>}
      <Button disabled={busy} label={busy ? t("Сохраняем…", "Сақталуда…") : t("Подтвердить", "Растау")} onPress={() => void go(action)} />
    </>}
  </Card>;
}

/* ───────────── New case ───────────── */

function topicsFor(source: Source): Topic[] {
  if (source.taskId) return ["prescription", "change", "result"];
  if (source.analysisId) return ["result"];
  return ["recommendation", "prescription", "result"];
}

const reasonText = (reason: Contact["reason"], t: Language) => reason === "expired"
  ? t("Срок общения по этому визиту истёк.", "Бұл қабылдау бойынша байланыс мерзімі өтті.")
  : reason === "paused" ? t("Клиника временно не принимает новые обращения.", "Емхана жаңа өтініштерді уақытша қабылдамайды.")
    : t("Обращение к врачу сейчас недоступно.", "Дәрігерге өтініш қазір қолжетімсіз.");

export function Ask({ source }: { source: Source }) {
  // The server warning is Russian; in the Kazakh interface our translation is shown.
  const { t, kk, go, post, features } = useApp();
  const query = [source.visitId && "visit_id=" + id(source.visitId), source.taskId && "task_id=" + id(source.taskId),
    source.analysisId && "analysis_id=" + id(source.analysisId)].filter(Boolean).join("&");
  const contacts = useLoad<Contact[]>(features.includes("messages") ? "/patient/contact-options" + (query ? "?" + query : "") : undefined);
  const cases = useLoad<Case[]>(features.includes("messages") ? "/patient/cases" : undefined);
  const visits = useLoad<Visit[]>(features.includes("visits") ? "/patient/visits?status=past" : undefined);
  const [visitId, setVisitId] = useState<string | undefined>(source.visitId);
  const topics = topicsFor(source);
  const [topic, setTopic] = useState<Topic>(topics.includes(source.topic) ? source.topic : topics[0]);
  const [text, setText] = useState("");
  const [docs, setDocs] = useState<Document[]>([]);
  const [consent, setConsent] = useState(false);
  const [review, setReview] = useState(false);
  const { run, busy, error } = useAction();
  if (!features.includes("messages")) return <State empty={t("Сообщения недоступны в этом филиале.", "Бұл филиалда хабарлар қолжетімсіз.")} />;
  if (!contacts.value) return <State error={contacts.error} />;
  const list = contacts.value;
  const contact = list.find(c => c.visit_id === visitId) ?? (list.length === 1 ? list[0] : undefined);
  const visitLabel = (v: string) => {
    const found = visits.value?.find(x => x.id === v);
    return found ? `${date(found.slot.start)} · ${found.service}` : t("Завершённый визит", "Аяқталған қабылдау");
  };
  const open = contact && (cases.value ?? []).find(c => c.status !== "resolved" && c.visit_id === contact.visit_id && c.topic === topic
    && (c.task_id ?? null) === (source.taskId ?? null) && (c.analysis_id ?? null) === (source.analysisId ?? null));
  const fee = contact?.policy.fee;
  const paid = !!contact && (contact.free === false || (!!fee && Number(fee) > 0));
  const send = () => run(async () => {
    if (!contact) return;
    const body: Record<string, unknown> = { visit_id: contact.visit_id, topic };
    if (source.taskId) body.task_id = source.taskId;
    if (source.analysisId) body.analysis_id = source.analysisId;
    if (text.trim()) body.text = text.trim();
    if (docs.length) body.document_ids = docs.map(d => d.id);
    if (paid) body.payment = { confirmed: true, amount: fee, policy_version: contact.policy_version };
    const receipt = await post<Receipt>("/patient/cases", body);
    if (receipt.case_id) go({ name: "thread", id: receipt.case_id });
  });
  const reset = () => setReview(false);
  return <>
    <Title>{t("Вопрос врачу", "Дәрігерге сұрақ")}</Title>
    {!list.length && <Card>
      <Label>{t("Нет врачей, которым можно написать по завершённым визитам. Обратитесь в клинику.", "Аяқталған қабылдаулар бойынша жазуға болатын дәрігер жоқ. Емханаға хабарласыңыз.")}</Label>
    </Card>}
    {list.length > 1 && !contact && <>
      <Label>{source.analysisId ? t("У анализа нет однозначной связи с врачом. Выберите завершённый визит:", "Талдаудың дәрігермен нақты байланысы жоқ. Аяқталған қабылдауды таңдаңыз:")
        : t("Выберите визит, по которому вопрос:", "Сұрақ қай қабылдау бойынша екенін таңдаңыз:")}</Label>
      <Card>{list.map(c => <ListLink key={c.visit_id} icon="user" label={c.doctor_name} sub={`${visitLabel(c.visit_id)} · ${c.clinic_name}`} onPress={() => setVisitId(c.visit_id)} />)}</Card>
    </>}
    {contact && <>
      <Card>
        <Heading style={{ fontSize: 17 }}>{contact.doctor_name}</Heading>
        <Small>{contact.clinic_name} · {visitLabel(contact.visit_id)}</Small>
        {contact.available ? <>
          <Small>{t("Ответ ожидается до", "Жауап күтіледі")} {when(contact.expected_reply_at)}</Small>
          <Small>{t(`Часы ответа ${contact.policy.start?.slice(0, 5) ?? "—"}–${contact.policy.end?.slice(0, 5) ?? "—"}, общение до ${when(contact.expires_at)}`,
            `Жауап беру уақыты ${contact.policy.start?.slice(0, 5) ?? "—"}–${contact.policy.end?.slice(0, 5) ?? "—"}, байланыс ${when(contact.expires_at)} дейін`)}</Small>
          <Small>{paid ? t("Платная консультация: ", "Ақылы кеңес: ") + money(fee, t) : t("Бесплатно", "Тегін")}</Small>
        </> : <Label>{reasonText(contact.reason, t)}</Label>}
        <Hint>{contact.warning && !kk ? contact.warning : t(EMERGENCY_RU, "Чат шұғыл көмекке арналмаған.")}</Hint>
        {list.length > 1 && <Button tone="quiet" label={t("Другой визит", "Басқа қабылдау")} onPress={() => { setVisitId(undefined); reset() }} />}
      </Card>
      {open && <Card>
        <Label>{t("По этому вопросу уже есть открытый диалог.", "Бұл сұрақ бойынша ашық диалог бар.")}</Label>
        <Button icon="message-circle" label={t("Продолжить диалог", "Диалогты жалғастыру")} onPress={() => go({ name: "thread", id: open.id })} />
      </Card>}
      {contact.available && !open && <Card>
        {topics.length > 1 && <Group>{topics.map(v => <Choice key={v} label={topicName(v, t)} active={topic === v} onPress={() => { setTopic(v); reset() }} />)}</Group>}
        <Field multiline maxLength={4000} value={text} onChangeText={v => { setText(v); reset() }} placeholder={t("Ваш вопрос", "Сұрағыңыз")} />
        <Attachments value={docs} onChange={d => { setDocs(d); reset() }} branchId={contact.branch_id} clinicId={contact.clinic_id} />
        {paid && <Choice active={consent} onPress={() => { setConsent(v => !v); reset() }}
          label={t(`Согласен(на) оплатить консультацию ${money(fee, t)}`, `${money(fee, t)} кеңес ақысын төлеуге келісемін`)} />}
        {!review ? <Button disabled={(!text.trim() && !docs.length) || (paid && !consent)} label={t("Проверить перед отправкой", "Жіберер алдында тексеру")} onPress={() => setReview(true)} />
          : <Card style={{ backgroundColor: colors.bg }}>
            <Small>{t("Получатель", "Алушы")}: <Label>{contact.doctor_name} · {contact.clinic_name}</Label></Small>
            <Small>{t("Тема", "Тақырып")}: <Label>{topicName(topic, t)}</Label></Small>
            {text.trim() ? <Label>{text.trim()}</Label> : null}
            {docs.map(d => <Small key={d.id}>📎 {d.name}</Small>)}
            {paid && <Small>{t("К оплате", "Төлеуге")}: {money(fee, t)}</Small>}
            <ErrorLine text={error} />
            <Row><Button style={{ flex: 1 }} icon="send" disabled={busy} label={busy ? t("Проверяем отправку…", "Жіберу тексерілуде…") : t("Отправить", "Жіберу")} onPress={() => void send()} />
              <Button tone="quiet" label={t("Изменить", "Өзгерту")} onPress={reset} /></Row>
          </Card>}
      </Card>}
    </>}
  </>;
}

