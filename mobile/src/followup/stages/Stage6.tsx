import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { feedback, useApp } from "../context";
import { Recorder } from "./Stage5";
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

export default function Stage6({ visitId }: { visitId?: string }) {
  const { t, role, features } = useApp();
  const [visit, setVisit] = useState<Pick | undefined>(() => visitId ? { id: visitId, title: t("Визит", "Қабылдау"), sub: "" } : undefined);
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
  const estimate=useSend();
  const {go}=useApp();
  // Ответ на действие показываем сразу; новая загрузка с сервера (обновление, 409) его заменяет.
  const [view, setView] = useState<{ base?: Support; next: Support }>();
  const support = view && view.base === data.value ? view.next : data.value;
  if (!support) return <State error={data.error} />;
  const update = (next: Support) => setView({ base: data.value, next });
  return <>
    <Card>
      <Heading>{pick.title}</Heading>
      <Small>{when(support.scheduled_at)}{statusText(support.status, t, " · ")}</Small>
      {role==="doctor" && support.status==="in_progress" && <>
        <Label>{t("Через сколько минут освободитесь?", "Неше минуттан кейін босайсыз?")}</Label>
        <Group>{[5,10,15,20,30,45,60].map(minutes=><Choice key={minutes} label={String(minutes)} onPress={async()=>{
          const next=await estimate.send<Support>(path,{action:"estimate",minutes_until_free:minutes});
          if(next) update(next);
        }}/>)}</Group>
        <ErrorLine text={estimate.error} />
      </>}
      {support.delay_minutes != null && <View style={{ gap: 4, padding: 12, borderRadius: 14, backgroundColor: support.delay_minutes > 0 ? colors.amberSoft : colors.soft }}>
        <Label style={{ fontWeight: "700" }}>{support.delay_minutes > 0 ? t(`Приём может начаться примерно на ${support.delay_minutes} мин позже`, `Қабылдау шамамен ${support.delay_minutes} минутқа кешігуі мүмкін`)
          : t("Приём идёт по расписанию", "Қабылдау кесте бойынша")}</Label>
        <Small>{t("Ожидаемое начало", "Болжалды басталуы")} · {new Date(Date.parse(support.scheduled_at) + support.delay_minutes * 60000).toLocaleTimeString("ru", { timeZone: "Asia/Almaty", hour: "2-digit", minute: "2-digit" })}</Small>
        {support.delay_alert && role==="patient" && <Button tone="secondary" label={t("Посмотреть перенос", "Ауыстыруды қарау")} onPress={()=>go({name:"visit",id:pick.id})} />}
        <Small>{(support.delay_updated_at ? t("Оценка на ", "Бағалау уақыты ") + clock(support.delay_updated_at) + ". " : "") + t("Время записи не меняется.", "Жазылу уақыты өзгермейді.")}</Small>
      </View>}
    </Card>
    <Preparation key={support.preparation_revision} support={support} path={path} address={pick.address} update={update} />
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
  async function save(response?: "ready"|"failed"|"help") {
    const next = await send<Support>(path, { action: "preparation", checked,revision:support.preparation_revision,response });
    if (next) { update(next); setChecked(next.checked); }
  }
  return <Card>
    <Heading>{t("Подготовка", "Дайындық")}</Heading>
    {support.instructions.length === 0 ? <Note tone="warn" text={t("Инструкции для этой услуги нет — уточните в клинике", "Бұл қызметке нұсқаулық жоқ — емханадан нақтылаңыз") + (address ? ": " + address : ".")} /> : <>
      <Small>{t("Инструкция клиники. Отметьте, что уже сделано.", "Емхана нұсқаулығы. Орындалғанын белгілеңіз.")}</Small>
      <Small>{support.instructions[0].author} · v{support.instructions[0].version} · {when(support.instructions[0].updated_at)}</Small>
      {support.preparation_reminder && <Small>{t("Проверить подготовку", "Дайындықты тексеру")} · {when(support.preparation_reminder)}</Small>}
      {support.instructions.map(i => role === "patient" ?
        <Check key={i.id} label={kk ? i.kk : i.ru} value={checked.includes(i.id)} onChange={v => setChecked(old => v ? [...old, i.id] : old.filter(x => x !== i.id))} /> :
        <Line key={i.id} left={kk ? i.kk : i.ru} right={support.checked.includes(i.id) ? t("готово", "дайын") : t("не отмечено", "белгіленбеген")} />)}
      {support.preparation_response==="help" && <Note tone="warn" text={t("Пациенту нужна помощь с подготовкой","Пациентке дайындалуға көмек керек")} />}
      {support.preparation_response==="failed" && <Note tone="warn" text={t("Подготовиться не получилось","Дайындалу мүмкін болмады")} />}
      {role==="patient" && ["created","confirmed","arrived"].includes(support.status) && <Group>
        <Choice label={t("Не получилось","Орындай алмадым")} onPress={()=>void save("failed")} />
        <Choice label={t("Нужна помощь врача","Дәрігер көмегі керек")} onPress={()=>void save("help")} />
      </Group>}
      {support.ready === true && <Note tone="ok" text={t("Всё готово к визиту", "Қабылдауға бәрі дайын")} />}
      <ErrorLine text={error} />
      {role === "patient" && <Button tone="secondary" label={busy ? t("Сохраняем…", "Сақталуда…") : t("Сохранить отметки", "Белгілерді сақтау")} disabled={busy || (!dirty && !support.preparation_response)} onPress={() => void save(checked.length===support.instructions.length?"ready":undefined)} />}
    </>}
  </Card>;
}

function Questions({ support, path, update }: Part) {
  const { t, role } = useApp();
  const [text, setText] = useState("");
  const { send, busy, error } = useSend();
  const {go,features}=useApp();
  const open = support.questions.filter(q => q.outcome==="open");
  const canEdit=role==="patient" && ["created","confirmed","arrived"].includes(support.status);
  async function organize(question_id:string, operation:string){
    const next=await send<Support>(path,{action:"organize",question_id,operation,expected_version:support.questions_version});
    if(next) update(next);
  }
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
      support.questions.map((q,index) => <View key={q.id} style={{ gap: 4 }}>
        <Row style={{ alignItems: "flex-start" }}>
          <Label style={{ flex: 1, fontWeight: "600" }}>{q.primary?"★ ":""}{q.text}</Label>
          <Badge tone={q.answered ? "green" : "amber"}>{q.answered ? t("Обсуждено", "Талқыланды") : q.outcome==="later"?t("Отложен","Кейінге қалды"):q.outcome==="clarify"?t("Уточнить","Нақтылау"):t("Ждёт ответа", "Жауап күтеді")}</Badge>
        </Row>
        {canEdit && <Group>
          {!q.primary && <Choice label={t("Главный","Басты")} onPress={()=>void organize(q.id,"primary")} />}
          {index>0 && <Choice label={t("Выше","Жоғары")} onPress={()=>void organize(q.id,"up")} />}
          {index+1<support.questions.length && <Choice label={t("Ниже","Төмен")} onPress={()=>void organize(q.id,"down")} />}
          {q.outcome==="open" && <Choice label={t("Удалить","Өшіру")} onPress={()=>void organize(q.id,"delete")} />}
        </Group>}
        {q.due_at && <Small>{t("Лечащий врач • ответ до ", "Емдеуші дәрігер • жауап мерзімі ")}{when(q.due_at)}</Small>}
        {q.case_id && features.includes("messages") && <Button tone="quiet" label={t("Открыть переписку","Хатты ашу")} onPress={()=>go({name:"thread",id:q.case_id!})} />}
        {q.due_at && !q.case_id && <Small>{t("Ответ появится в карточке визита.", "Жауап қабылдау бетінде көрсетіледі.")}</Small>}
        {q.answer ? <Small style={{ color: colors.ink }}>{t("Врач: ", "Дәрігер: ") + q.answer}</Small> : null}
        {role==="doctor" && !q.answered && <QuestionReply path={path} support={support} update={update} q={q} />}
      </View>)}
    {canEdit && <>
      <Divider />
      <Field multiline value={text} onChangeText={setText} maxLength={4000} placeholder={t("Что хотите обсудить с врачом?", "Дәрігермен не талқылағыңыз келеді?")} />
      <ErrorLine text={error} />
      <Button icon="plus" label={busy ? t("Отправляем…", "Жіберілуде…") : t("Добавить вопрос", "Сұрақ қосу")} disabled={busy || !text.trim()} onPress={() => void ask()} />
    </>}
  </Card>;
}

function QuestionReply({support,path,update,q}:Part & {q:Models["Question"]}){
  const {t}=useApp();
  const [outcome,setOutcome]=useState("discussed");
  const [hours,setHours]=useState(24);
  return <>
    {q.outcome==="open" && <Group>
      <Choice active={outcome==="discussed"} label={t("Обсудили","Талқыладық")} onPress={()=>setOutcome("discussed")} />
      <Choice active={outcome==="later"} label={t("Ответить позже","Кейін жауап беру")} onPress={()=>setOutcome("later")} />
      <Choice active={outcome==="clarify"} label={t("Уточнить","Нақтылау")} onPress={()=>setOutcome("clarify")} />
    </Group>}
    {outcome!=="discussed" && <Group>{[4,24,48].map(h=><Choice key={h} active={h===hours} label={h+t(" ч"," сағ")} onPress={()=>setHours(h)} />)}</Group>}
    <Reply path={path} update={update} body={text=>({action:"answer",question_id:q.id,text,outcome:q.outcome==="open"?outcome:"discussed",hours,expected_version:support.questions_version})}
       placeholder={t("Текст для пациента","Пациентке хабарлама")} button={t("Отправить пациенту","Пациентке жіберу")} />
  </>;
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

function Scale({ label, value, onChange, maximum }: { maximum: number; label: string; value?: number; onChange: (v: number) => void }) {
  return <View style={{ gap: 6 }}>
    <Label>{label}</Label>
    <Group>{Array.from({ length: maximum + 1 }, (_, n) => <Choice key={n} label={String(n)} active={value === n} onPress={() => onChange(n)} />)}</Group>
  </View>;
}

function SurveyLine({ title, survey }: { title: string; survey: Survey }) {
  const { t } = useApp();
  return <Line left={title + " · " + date(survey.submitted_at)+" · 0–"+survey.maximum} right={t(`самочувствие ${survey.wellbeing}, активность ${survey.activity}`, `көңіл-күй ${survey.wellbeing}, белсенділік ${survey.activity}`)} />;
}

function Wellness({ support, path, update }: Part) {
  const { t, role } = useApp();
  const [version, setVersion] = useState(support.survey?.form_version ?? 1);
  const maximum = version === 2 ? 5 : 10;
  const [wellbeing, setWellbeing] = useState<number | undefined>(support.survey?.wellbeing);
  const [activity, setActivity] = useState<number | undefined>(support.survey?.activity);
  const { send, busy, error } = useSend();
  async function save() {
    if (wellbeing == null || activity == null) return;
    const next = await send<Support>(path, { action: "wellness", form_version: version, wellbeing, activity });
    if (next) update(next);
  }
  const change = support.change;
  return <Card>
    <Heading>{t("Самочувствие и активность", "Көңіл-күй және белсенділік")}</Heading>
    {role === "patient" && <Group>{[1, 2].map(v => <Choice key={v} active={version === v}
      label={v === 1 ? "0–10" : "0–5"} onPress={() => {
        if (version === v) return;
        setVersion(v); setWellbeing(undefined); setActivity(undefined);
      }} />)}</Group>}
    <Small>{t(`0 — очень плохо, ${maximum} — отлично. Оценку состояния даёт врач.`, `0 — өте нашар, ${maximum} — керемет. Жағдайды дәрігер бағалайды.`)}</Small>
    {support.survey && <SurveyLine title={t("Этот визит", "Осы қабылдау")} survey={support.survey} />}
    {support.previous_survey ? <SurveyLine title={t("Прошлый визит", "Алдыңғы қабылдау")} survey={support.previous_survey} />
      : support.survey ? <Small>{t("Анкеты прошлого визита нет — сравнить не с чем.", "Алдыңғы қабылдау сауалнамасы жоқ — салыстыруға болмайды.")}</Small> : null}
    {!change && support.survey && support.previous_survey && <Small>{t("Шкалы различаются. Разница не рассчитывается.","Шкалалар әртүрлі. Айырмашылық есептелмейді.")}</Small>}
    {change && <Group>
      {"wellbeing" in change && <Badge tone="purple">{t("Самочувствие ", "Көңіл-күй ") + signed(change.wellbeing)}</Badge>}
      {"activity" in change && <Badge tone="purple">{t("Активность ", "Белсенділік ") + signed(change.activity)}</Badge>}
    </Group>}
    {role === "patient" ? <>
      <Small>{t("После отправки ответы увидит врач этого визита.","Жіберген соң жауаптарды осы қабылдаудың дәрігері көреді.")}</Small>
      <Scale maximum={maximum} label={t("Самочувствие", "Көңіл-күй")} value={wellbeing} onChange={setWellbeing} />
      <Scale maximum={maximum} label={t("Активность", "Белсенділік")} value={activity} onChange={setActivity} />
      <ErrorLine text={error} />
      <Button tone="secondary" label={busy ? t("Сохраняем…", "Сақталуда…") : t("Отправить врачу", "Дәрігерге жіберу")} disabled={busy || wellbeing == null || activity == null} onPress={() => void save()} />
    </> : !support.survey && <Small>{t("Пациент анкету не заполнил.", "Пациент сауалнаманы толтырмады.")}</Small>}
  </Card>;
}

function TeachBack({ support, path, update, visitId }: Part & { visitId: string }) {
  const { t, role, features, go } = useApp();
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
    const next = await send<Support>(path, { action: "explain", task_id: taskId, expected_version:tasks.find(x=>x.id===taskId)?.version, text: value });
    if (next) { update(next); setText(""); setTaskId(undefined); }
  }
  if (!patient && support.explanations.length === 0) return null;
  if (patient && tasks.length === 0 && support.explanations.length === 0) return null;
  return <Card>
    <Heading>{t("Понимание назначений", "Тағайындауларды түсіну")}</Heading>
    {support.explanations.map(e => <View key={e.id} style={{ gap: 4 }}>
      <Small>{t("Назначение врача: ", "Дәрігер тағайындауы: ") + e.prescription + " · " + date(e.due_date)}</Small>
      <Label>{t("Своими словами: ", "Өз сөзімен: ") + e.text}</Label>
      {e.deadline_check==="different" && <Note tone="warn" text={t("Дата в ответе отличается от назначения. Срок не изменён.","Жауаптағы күн тағайындаудан өзгеше. Мерзім өзгерген жоқ.")} />}
      {e.deadline_check==="unclear" && <Small>{t("Дата требует уточнения.","Күнді нақтылау қажет.")}</Small>}
      {e.reply ? <Small style={{ color: colors.ink }}>{t("Врач: ", "Дәрігер: ") + e.reply}</Small> :
        <Badge tone="amber">{t("Ждёт врача", "Дәрігерді күтеді")}</Badge>}
      {e.case_id && features.includes("messages") && <Button tone="quiet" icon="message-circle" label={t("Открыть переписку", "Хатты ашу")} onPress={() => go({ name: "thread", id: e.case_id! })} />}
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
      <VoiceExplanation visitId={visitId} onText={value => setText(value)} />
      <Field multiline value={text} onChangeText={setText} maxLength={4000} placeholder={t("Например: сдать анализ крови до 22 декабря", "Мысалы: 22 желтоқсанға дейін қан тапсыру")} />
      <Hint>{t("Врач увидит ваш текст рядом с назначением и при необходимости уточнит. Назначение от этого не меняется.", "Дәрігер мәтініңізді тағайындаумен қатар көріп, қажет болса нақтылайды. Тағайындау өзгермейді.")}</Hint>
      <ErrorLine text={error || plans.error} />
      <Button icon="send" label={busy ? t("Отправляем…", "Жіберілуде…") : t("Отправить врачу", "Дәрігерге жіберу")} disabled={busy || !taskId || !text.trim() || explained.has(taskId)} onPress={() => void explain()} />
    </>}
  </Card>;
}

/** Голосовой пересказ: расшифровка только по согласию, текст можно исправить. Врачу уходит лишь после «Отправить врачу». */
function VoiceExplanation({ visitId, onText }: { visitId: string; onText: (text: string) => void }) {
  const { t, kk, raw } = useApp();
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function transcribe(bytes: Uint8Array) {
    setBusy(true); setError("");
    try {
      const query = `consent=true&language=${kk ? "kk" : "ru"}`;
      const response = await raw(`/patient/visits/${encodeURIComponent(visitId)}/support/transcription?${query}`, {
        method: "POST", body: bytes as BodyInit, headers: { "Content-Type": "application/octet-stream" },
      });
      onText(await response.json() as string);
    } catch (err) { setError(feedback(err, t)); }
    finally { setBusy(false); }
  }
  return <View style={{ gap: 6 }}>
    <Check value={consent} onChange={setConsent} label={t("Согласен на расшифровку голоса сервисом ИИ. Аудио не сохраняется.", "Дауысты ЖИ қызметі арқылы мәтінге айналдыруға келісемін. Аудио сақталмайды.")} />
    {consent && <Recorder disabled={busy} onDone={transcribe} />}
    {busy && <Small>{t("Расшифровываем…", "Мәтінге айналдырылуда…")}</Small>}
    {consent && <Hint>{t("Расшифровка появится в поле ниже. Проверьте и исправьте её — врач увидит текст только после отправки.", "Мәтін төмендегі өріске шығады. Тексеріп, түзетіңіз — дәрігер оны жіберген соң ғана көреді.")}</Hint>}
    <ErrorLine text={error} />
  </View>;
}
