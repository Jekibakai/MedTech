import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { useApp } from "../context";
import { date, dayOffset, when } from "../format";
import { Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Hint, IconButton, Label, ListLink, Row, Small, State, Title, colors } from "../ui";
import type { Language } from "../types";
import { Check, Divider, Line, Note, clock, signed, useFetch, useSend, type Models } from "./common";

type Support = Models["VisitSupport"];
type Visit = Models["Visit"];
type Appointment = Models["Appointment"];
type Plan = Models["Plan"];
type Task = Models["Task"];
type Survey = Models["Survey"];
type Pick = { id: string; title: string; sub: string; address?: string };

export default function Stage6() {
  const { t, role, features } = useApp();
  const [visit, setVisit] = useState<Pick>();
  const allowed = role === "patient" ? features.includes("visits") : features.includes("chart");
  if (!allowed) return <>
    <Title>{t("Визит", "Қабылдау")}</Title>
    <Card><Note text={t("В этом филиале раздел визита недоступен.", "Бұл филиалда қабылдау бөлімі қолжетімсіз.")} /></Card>
  </>;
  if (visit) return <>
    <Button tone="quiet" icon="arrow-left" label={t("К списку визитов", "Қабылдаулар тізіміне")} onPress={() => setVisit(undefined)} />
    <SupportView key={visit.id} pick={visit} />
  </>;
  return <>
    <Title>{t("Визит", "Қабылдау")}</Title>
    <Small>{role === "patient" ? t("Подготовка, вопросы врачу, самочувствие и понимание назначений.", "Дайындық, дәрігерге сұрақтар, көңіл-күй және тағайындауларды түсіну.")
      : t("Вопросы пациентов, анкеты и пересказ назначений.", "Пациенттердің сұрақтары, сауалнамалар және тағайындауларды өз сөзімен айту.")}</Small>
    {role === "patient" ? <PatientVisits pick={setVisit} /> : <DoctorVisits pick={setVisit} />}
  </>;
}

function visitPick(v: Visit, t: Language): Pick {
  return { id: v.id, title: v.service + " · " + v.doctor, sub: when(v.slot.start) + " · " + v.branch + statusText(v.status, t, " · "), address: v.address };
}
function statusText(status: string, t: Language, prefix = "") {
  const map: Record<string, string> = {
    confirmed: t("подтверждён", "расталды"), booked: t("записан", "жазылды"), arrived: t("пришёл", "келді"),
    in_progress: t("идёт приём", "қабылдау жүріп жатыр"), completed: t("завершён", "аяқталды"), cancelled: t("отменён", "болдырылмады"), no_show: t("неявка", "келмеді"),
  };
  return map[status] ? prefix + map[status] : "";
}

function PatientVisits({ pick }: { pick: (p: Pick) => void }) {
  const { t } = useApp();
  const upcoming = useFetch<Visit[]>("/patient/visits?status=upcoming");
  const past = useFetch<Visit[]>("/patient/visits?status=past");
  const recent = (past.value ?? []).slice().sort((a, b) => b.slot.start.localeCompare(a.slot.start)).slice(0, 5);
  return <>
    <Heading>{t("Предстоящие", "Алдағы")}</Heading>
    {upcoming.value ? upcoming.value.length === 0 ? <State empty={t("Предстоящих визитов нет.", "Алдағы қабылдаулар жоқ.")} /> :
      <Card>{upcoming.value.map(v => <ListLink key={v.id} icon="calendar" label={visitPick(v, t).title} sub={visitPick(v, t).sub} onPress={() => pick(visitPick(v, t))} />)}</Card> :
      <State error={upcoming.error} />}
    <Heading>{t("Недавние", "Жақында болған")}</Heading>
    {past.value ? recent.length === 0 ? <State empty={t("Прошедших визитов нет.", "Өткен қабылдаулар жоқ.")} /> :
      <Card>{recent.map(v => <ListLink key={v.id} icon="clock" label={visitPick(v, t).title} sub={visitPick(v, t).sub} onPress={() => pick(visitPick(v, t))} />)}</Card> :
      <State error={past.error} />}
  </>;
}

function DoctorVisits({ pick }: { pick: (p: Pick) => void }) {
  const { t, today, features } = useApp();
  const [day, setDay] = useState(today);
  const schedule = useFetch<Appointment[]>(`/doctor/schedule?date=${day}`);
  const followUps = useFetch<Task[]>(features.includes("care") ? "/doctor/follow-ups" : undefined);
  const booked = (schedule.value ?? []).filter(a => a.visit_id);
  const withTasks = [...new Map((followUps.value ?? []).map(x => [x.visit_id, x])).values()];
  return <>
    <Card>
      <Row style={{ justifyContent: "space-between" }}>
        <IconButton icon="chevron-left" label={t("Предыдущий день", "Алдыңғы күн")} onPress={() => setDay(dayOffset(day, -1))} />
        <Pressable accessibilityRole="button" onPress={() => setDay(today)}><Heading style={{ fontSize: 17 }}>{date(day)}{day === today ? t(" · сегодня", " · бүгін") : ""}</Heading></Pressable>
        <IconButton icon="chevron-right" label={t("Следующий день", "Келесі күн")} onPress={() => setDay(dayOffset(day, 1))} />
      </Row>
      {schedule.value ? booked.length === 0 ? <Small>{t("Записей на этот день нет.", "Бұл күнге жазылу жоқ.")}</Small> :
        booked.map(a => {
          const p = { id: a.visit_id as string, title: (a.patient_name ?? "") + " · " + a.service, sub: clock(a.slot.start) + statusText(a.status, t, " · ") };
          return <ListLink key={p.id} icon="user" label={p.title} sub={p.sub} onPress={() => pick(p)} />;
        }) : schedule.error ? <ErrorLine text={schedule.error} /> : <Small>{t("Загружаем…", "Жүктелуде…")}</Small>}
    </Card>
    {withTasks.length > 0 && <>
      <Heading>{t("Визиты с назначениями", "Тағайындаулары бар қабылдаулар")}</Heading>
      <Small>{t("Здесь пациенты пересказывают план своими словами.", "Мұнда пациенттер жоспарды өз сөзімен айтады.")}</Small>
      <Card>{withTasks.map(x => <ListLink key={x.visit_id} icon="clipboard" label={x.patient_name + " · " + x.prescription}
        sub={t("Срок ", "Мерзім ") + date(x.due_date)} onPress={() => pick({ id: x.visit_id, title: x.patient_name, sub: x.prescription })} />)}</Card>
    </>}
  </>;
}

function SupportView({ pick }: { pick: Pick }) {
  const { t, role } = useApp();
  const path = `/${role}/visits/${encodeURIComponent(pick.id)}/support`;
  const data = useFetch<Support>(path);
  // Ответ на действие показываем сразу; новая загрузка с сервера (обновление, 409) его заменяет.
  const [view, setView] = useState<{ base?: Support; next: Support }>();
  const support = view && view.base === data.value ? view.next : data.value;
  if (!support) return <State error={data.error} />;
  const update = (next: Support) => setView({ base: data.value, next });
  return <>
    <Card>
      <Heading>{pick.title}</Heading>
      <Small>{when(support.scheduled_at)}{statusText(support.status, t, " · ")}</Small>
      {support.delay_minutes != null && <View style={{ gap: 4, padding: 12, borderRadius: 14, backgroundColor: support.delay_minutes > 0 ? colors.amberSoft : colors.soft }}>
        <Label style={{ fontWeight: "700" }}>{support.delay_minutes > 0 ? t(`Приём может начаться примерно на ${support.delay_minutes} мин позже`, `Қабылдау шамамен ${support.delay_minutes} минутқа кешігуі мүмкін`)
          : t("Приём идёт по расписанию", "Қабылдау кесте бойынша")}</Label>
        <Small>{(support.delay_updated_at ? t("Оценка на ", "Бағалау уақыты ") + clock(support.delay_updated_at) + ". " : "") + t("Время записи не меняется.", "Жазылу уақыты өзгермейді.")}</Small>
      </View>}
    </Card>
    <Preparation support={support} path={path} address={pick.address} update={update} />
    <Questions support={support} path={path} update={update} />
    <Wellness support={support} path={path} update={update} />
    <TeachBack support={support} path={path} update={update} visitId={pick.id} />
  </>;
}

type Part = { support: Support; path: string; update: (s: Support) => void };

function Preparation({ support, path, address, update }: Part & { address?: string }) {
  const { t, kk, role } = useApp();
  const [checked, setChecked] = useState<string[]>(support.checked);
  const { send, busy, error } = useSend();
  const dirty = checked.slice().sort().join() !== support.checked.slice().sort().join();
  async function save() {
    const next = await send<Support>(path, { action: "preparation", checked });
    if (next) { update(next); setChecked(next.checked); }
  }
  return <Card>
    <Heading>{t("Подготовка", "Дайындық")}</Heading>
    {support.instructions.length === 0 ? <Note tone="warn" text={t("Инструкции для этой услуги нет — уточните в клинике", "Бұл қызметке нұсқаулық жоқ — емханадан нақтылаңыз") + (address ? ": " + address : ".")} /> : <>
      <Small>{t("Инструкция клиники. Отметьте, что уже сделано.", "Емхана нұсқаулығы. Орындалғанын белгілеңіз.")}</Small>
      {support.instructions.map(i => role === "patient" ?
        <Check key={i.id} label={kk ? i.kk : i.ru} value={checked.includes(i.id)} onChange={v => setChecked(old => v ? [...old, i.id] : old.filter(x => x !== i.id))} /> :
        <Line key={i.id} left={kk ? i.kk : i.ru} right={support.checked.includes(i.id) ? t("готово", "дайын") : t("не отмечено", "белгіленбеген")} />)}
      {support.ready === true && <Note tone="ok" text={t("Всё готово к визиту", "Қабылдауға бәрі дайын")} />}
      <ErrorLine text={error} />
      {role === "patient" && <Button tone="secondary" label={busy ? t("Сохраняем…", "Сақталуда…") : t("Сохранить отметки", "Белгілерді сақтау")} disabled={busy || !dirty} onPress={() => void save()} />}
    </>}
  </Card>;
}

function Questions({ support, path, update }: Part) {
  const { t, role } = useApp();
  const [text, setText] = useState("");
  const { send, busy, error } = useSend();
  const open = support.questions.filter(q => !q.answered);
  async function ask() {
    const value = text.trim();
    if (!value) return;
    const next = await send<Support>(path, { action: "ask", text: value });
    if (next) { update(next); setText(""); }
  }
  return <Card>
    <Heading>{t("Вопросы к приёму", "Қабылдауға сұрақтар")}</Heading>
    {role === "doctor" && open.length > 0 && <Note tone="warn" text={t(`Без ответа: ${open.length}. Вернитесь к ним до завершения приёма.`, `Жауапсыз: ${open.length}. Қабылдауды аяқтамас бұрын оларға оралыңыз.`)} />}
    {support.questions.length === 0 ? <Small>{t("Вопросов пока нет.", "Әзірге сұрақ жоқ.")}</Small> :
      support.questions.map(q => <View key={q.id} style={{ gap: 4 }}>
        <Row style={{ alignItems: "flex-start" }}>
          <Label style={{ flex: 1, fontWeight: "600" }}>{q.text}</Label>
          <Badge tone={q.answered ? "green" : "amber"}>{q.answered ? t("Обсуждено", "Талқыланды") : t("Ждёт ответа", "Жауап күтеді")}</Badge>
        </Row>
        {q.answer ? <Small style={{ color: colors.ink }}>{t("Врач: ", "Дәрігер: ") + q.answer}</Small> : null}
        {role === "doctor" && !q.answered && <Reply path={path} update={update} body={(v) => ({ action: "answer", question_id: q.id, text: v })}
          placeholder={t("Ответ пациенту", "Пациентке жауап")} button={t("Ответить", "Жауап беру")} />}
      </View>)}
    {role === "patient" && <>
      <Divider />
      <Field multiline value={text} onChangeText={setText} maxLength={4000} placeholder={t("Что хотите обсудить с врачом?", "Дәрігермен не талқылағыңыз келеді?")} />
      <ErrorLine text={error} />
      <Button icon="plus" label={busy ? t("Отправляем…", "Жіберілуде…") : t("Добавить вопрос", "Сұрақ қосу")} disabled={busy || !text.trim()} onPress={() => void ask()} />
    </>}
  </Card>;
}

function Reply({ path, update, body, placeholder, button }: { path: string; update: (s: Support) => void; body: (text: string) => unknown; placeholder: string; button: string }) {
  const { t } = useApp();
  const [text, setText] = useState("");
  const { send, busy, error } = useSend();
  async function go() {
    const value = text.trim();
    if (!value) return;
    const next = await send<Support>(path, body(value));
    if (next) { update(next); setText(""); }
  }
  return <View style={{ gap: 6 }}>
    <Field multiline value={text} onChangeText={setText} maxLength={4000} placeholder={placeholder} />
    <ErrorLine text={error} />
    <Button tone="secondary" icon="send" label={busy ? t("Отправляем…", "Жіберілуде…") : button} disabled={busy || !text.trim()} onPress={() => void go()} />
  </View>;
}

function Scale({ label, value, onChange }: { label: string; value?: number; onChange: (v: number) => void }) {
  return <View style={{ gap: 6 }}>
    <Label>{label}</Label>
    <Group>{Array.from({ length: 11 }, (_, n) => <Choice key={n} label={String(n)} active={value === n} onPress={() => onChange(n)} />)}</Group>
  </View>;
}

function SurveyLine({ title, survey }: { title: string; survey: Survey }) {
  const { t } = useApp();
  return <Line left={title + " · " + date(survey.submitted_at)} right={t(`самочувствие ${survey.wellbeing}, активность ${survey.activity}`, `көңіл-күй ${survey.wellbeing}, белсенділік ${survey.activity}`)} />;
}

function Wellness({ support, path, update }: Part) {
  const { t, role } = useApp();
  const [wellbeing, setWellbeing] = useState<number | undefined>(support.survey?.wellbeing);
  const [activity, setActivity] = useState<number | undefined>(support.survey?.activity);
  const { send, busy, error } = useSend();
  async function save() {
    if (wellbeing == null || activity == null) return;
    const next = await send<Support>(path, { action: "wellness", wellbeing, activity });
    if (next) update(next);
  }
  const change = support.change;
  return <Card>
    <Heading>{t("Самочувствие и активность", "Көңіл-күй және белсенділік")}</Heading>
    <Small>{t("0 — очень плохо, 10 — отлично. Оценку состояния даёт врач.", "0 — өте нашар, 10 — керемет. Жағдайды дәрігер бағалайды.")}</Small>
    {support.survey && <SurveyLine title={t("Этот визит", "Осы қабылдау")} survey={support.survey} />}
    {support.previous_survey ? <SurveyLine title={t("Прошлый визит", "Алдыңғы қабылдау")} survey={support.previous_survey} />
      : support.survey ? <Small>{t("Анкеты прошлого визита нет — сравнить не с чем.", "Алдыңғы қабылдау сауалнамасы жоқ — салыстыруға болмайды.")}</Small> : null}
    {change && <Group>
      {"wellbeing" in change && <Badge tone="purple">{t("Самочувствие ", "Көңіл-күй ") + signed(change.wellbeing)}</Badge>}
      {"activity" in change && <Badge tone="purple">{t("Активность ", "Белсенділік ") + signed(change.activity)}</Badge>}
    </Group>}
    {role === "patient" ? <>
      <Scale label={t("Самочувствие", "Көңіл-күй")} value={wellbeing} onChange={setWellbeing} />
      <Scale label={t("Активность", "Белсенділік")} value={activity} onChange={setActivity} />
      <ErrorLine text={error} />
      <Button tone="secondary" label={busy ? t("Сохраняем…", "Сақталуда…") : t("Сохранить анкету", "Сауалнаманы сақтау")} disabled={busy || wellbeing == null || activity == null} onPress={() => void save()} />
    </> : !support.survey && <Small>{t("Пациент анкету не заполнил.", "Пациент сауалнаманы толтырмады.")}</Small>}
  </Card>;
}

function TeachBack({ support, path, update, visitId }: Part & { visitId: string }) {
  const { t, role, features } = useApp();
  const patient = role === "patient";
  const plans = useFetch<Plan[]>(patient && features.includes("care") ? `/patient/plans?visit_id=${encodeURIComponent(visitId)}` : undefined);
  const tasks = (plans.value ?? []).flatMap(p => p.tasks).filter(x => x.is_current !== false);
  const [taskId, setTaskId] = useState<string>();
  const [text, setText] = useState("");
  const { send, busy, error } = useSend();
  const explained = new Set(support.explanations.filter(e => e.needs_review).map(e => e.task_id));
  async function explain() {
    const value = text.trim();
    if (!taskId || !value) return;
    const next = await send<Support>(path, { action: "explain", task_id: taskId, text: value });
    if (next) { update(next); setText(""); setTaskId(undefined); }
  }
  if (!patient && support.explanations.length === 0) return null;
  if (patient && tasks.length === 0 && support.explanations.length === 0) return null;
  return <Card>
    <Heading>{t("Понимание назначений", "Тағайындауларды түсіну")}</Heading>
    {support.explanations.map(e => <View key={e.id} style={{ gap: 4 }}>
      <Small>{t("Назначение врача: ", "Дәрігер тағайындауы: ") + e.prescription + " · " + date(e.due_date)}</Small>
      <Label>{t("Своими словами: ", "Өз сөзімен: ") + e.text}</Label>
      {e.reply ? <Small style={{ color: colors.ink }}>{t("Врач: ", "Дәрігер: ") + e.reply}</Small> :
        <Badge tone="amber">{t("Ждёт врача", "Дәрігерді күтеді")}</Badge>}
      {!patient && e.needs_review && <>
        <Small>{t("Сравните с исходным назначением. Ответ не меняет назначение.", "Бастапқы тағайындаумен салыстырыңыз. Жауап тағайындауды өзгертпейді.")}</Small>
        <Reply path={path} update={update} body={(v) => ({ action: "clarify", explanation_id: e.id, text: v })}
          placeholder={t("Уточнение для пациента", "Пациентке нақтылау")} button={t("Отправить уточнение", "Нақтылауды жіберу")} />
      </>}
      <Divider />
    </View>)}
    {patient && tasks.length > 0 && <>
      <Label style={{ fontWeight: "700" }}>{t("Расскажите своими словами, что нужно сделать", "Не істеу керектігін өз сөзіңізбен айтыңыз")}</Label>
      <Group>{tasks.map(x => <Choice key={x.id} label={x.prescription} active={taskId === x.id} onPress={() => setTaskId(x.id)} />)}</Group>
      {taskId && explained.has(taskId) && <Note text={t("Пересказ уже у врача — дождитесь ответа.", "Айтқаныңыз дәрігерде — жауапты күтіңіз.")} />}
      <Field multiline value={text} onChangeText={setText} maxLength={4000} placeholder={t("Например: сдать анализ крови до 22 декабря", "Мысалы: 22 желтоқсанға дейін қан тапсыру")} />
      <Hint>{t("Врач увидит ваш текст рядом с назначением и при необходимости уточнит. Назначение от этого не меняется.", "Дәрігер мәтініңізді тағайындаумен қатар көріп, қажет болса нақтылайды. Тағайындау өзгермейді.")}</Hint>
      <ErrorLine text={error || plans.error} />
      <Button icon="send" label={busy ? t("Отправляем…", "Жіберілуде…") : t("Отправить врачу", "Дәрігерге жіберу")} disabled={busy || !taskId || !text.trim() || explained.has(taskId)} onPress={() => void explain()} />
    </>}
  </Card>;
}
