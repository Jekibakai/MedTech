import React, { useState } from "react";
import { View } from "react-native";
import { useAction, useApp, useLoad } from "./context";
import { date, money, taskLabel, when } from "./format";
import { Attachments, DocButton } from "./Records";
import { DrugScanner } from "./DrugScanner";
import { DoctorCheckIn } from "./CheckIn";
import type { components } from "../api/schema";
import type { Barrier, Document, Language, Receipt, Task } from "./types";
import { Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Hint, Label, ListLink, Row, Small, State, Title, colors } from "./ui";

type Plan = components["schemas"]["Plan"];
type Review = components["schemas"]["Review"];
type Option = components["schemas"]["ServiceOption"];
type Queue = "pending_review" | "overdue" | "due_soon" | "completed";
const id = (value: string) => encodeURIComponent(value);

function tone(task: Task): "red" | "green" | "purple" | "amber" | "grey" {
  if (task.status === "completed") return "green";
  if (task.status === "pending_review") return "purple";
  if (task.status === "clarification") return "amber";
  if (task.is_current === false) return "grey";
  if (task.days_left < 0) return "red";
  if (task.days_left <= 2) return "amber";
  return "grey";
}

const lastReview = (task: Task): Review | undefined => task.reviews[task.reviews.length - 1];

export const barrierReasons = (t: Language): { key: Barrier; label: string; hint: string }[] => [
  { key: "cost", label: t("Слишком дорого", "Тым қымбат"), hint: t("Сравним цены в доступных филиалах.", "Қолжетімді филиалдардағы бағаларды салыстырамыз.") },
  { key: "time", label: t("Нет времени", "Уақыт жоқ"), hint: t("Покажем другие свободные даты и время.", "Басқа бос күндер мен уақытты көрсетеміз.") },
  { key: "distance", label: t("Далеко ехать", "Бару алыс"), hint: t("Покажем филиалы с адресами.", "Мекенжайы бар филиалдарды көрсетеміз.") },
  { key: "external_lab", label: t("Уже сдал(а) в другой лаборатории", "Басқа зертханада тапсырдым"), hint: t("Можно прикрепить результат и отправить врачу.", "Нәтижені тіркеп, дәрігерге жіберуге болады.") },
  { key: "unclear", label: t("Не понял(а) назначение", "Тағайындауды түсінбедім"), hint: t("Можно задать вопрос врачу по этому назначению.", "Осы тағайындау бойынша дәрігерге сұрақ қоюға болады.") },
  { key: "change", label: t("Хочу изменить назначение", "Тағайындауды өзгерткім келеді"), hint: t("Можно отправить врачу запрос. Назначение действует до решения врача.", "Дәрігерге сұрау жіберуге болады. Тағайындау дәрігер шешіміне дейін күшінде.") },
];

/* ───────────── Lists ───────────── */

export function Tasks({ reviewing = false }: { reviewing?: boolean }) {
  const { role } = useApp();
  if (role === "doctor") return reviewing ? <Reviews /> : <FollowUps />;
  return <PatientPlan />;
}

function TaskRow({ task, doctor = false, section }: { task: Task; doctor?: boolean; section?: "result" }) {
  const { t, go } = useApp();
  const review = lastReview(task);
  const parts = [
    doctor ? task.prescription : `${task.doctor_name} · ${task.clinic_name}`,
    `${t("срок", "мерзімі")} ${date(task.due_date)}`,
    taskLabel(task, t),
  ];
  if (task.status === "pending_review" && review) parts.push(t("подано ", "жіберілді ") + date(review.submitted_at));
  const item = task.check_in;
  if (doctor && item?.booking_at) parts.push(
    (item.booking_status === "cancelled" ? t("Запись отменена", "Жазылу тоқтатылды") : t("Запись", "Жазылу")) + " " + when(item.booking_at)
  );
  if (doctor && item?.question) parts.push(item.question);
  else if (doctor && item && !item.cancelled) parts.push("Angime · " + when(item.scheduled_at));
  else if (doctor && task.case_ids.length) parts.push(t("есть обращение", "өтініш бар"));
  return <ListLink icon={task.status === "completed" ? "check-circle" : task.days_left < 0 && task.status !== "pending_review" ? "alert-circle" : "check-square"}
    label={doctor ? task.patient_name : task.prescription} sub={parts.join(" · ")} onPress={() => go({ name: "task", id: task.id, section })} />;
}

function PatientPlan() {
  const { t, today, features, go } = useApp();
  const care = features.includes("care");
  const day = useLoad<Task[]>(care ? `/patient/tasks?day=${today}` : undefined);
  const plans = useLoad<Plan[]>(care ? "/patient/plans" : undefined);
  if (!care) return <>
    <Title>{t("План лечения", "Ем жоспары")}</Title>
    <State empty={t("В этом филиале план лечения недоступен.", "Бұл филиалда ем жоспары қолжетімсіз.")} />
  </>;
  const all = plans.value?.flatMap(p => p.tasks) ?? [];
  const attention = all.filter(task => task.status === "clarification" || (task.days_left < 0 && (task.status === "active" || task.status === "awaiting_result")));
  const todays = [...(day.value ?? []), ...attention.filter(a => !day.value?.some(d => d.id === a.id))];
  return <>
    <Title>{t("План лечения", "Ем жоспары")}</Title>
    <Heading>{t("Сегодня", "Бүгін")}</Heading>
    {day.value ? todays.length ? <Card>{todays.map(task => <TaskRow key={task.id} task={task} />)}</Card>
      : <State empty={t("На сегодня задач нет.", "Бүгінге тапсырма жоқ.")} /> : <State error={day.error} />}
    <Heading>{t("Назначения после визитов", "Қабылдаудан кейінгі тағайындаулар")}</Heading>
    {!plans.value ? <State error={plans.error} /> : !plans.value.length
      ? <State empty={t("Опубликованных назначений на контроле нет.", "Бақылаудағы жарияланған тағайындаулар жоқ.")} />
      : plans.value.map(plan => {
        const first = plan.tasks[0];
        return <Card key={plan.visit_id}>
          {first && <View style={{ gap: 2 }}>
            <Heading style={{ fontSize: 17 }}>{first.doctor_name}</Heading>
            <Small>{first.clinic_name} · {t("опубликовано", "жарияланды")} {date(first.published_at)}</Small>
          </View>}
          {plan.tasks.map(task => <TaskRow key={task.id} task={task} />)}
          {features.includes("history") && <Button tone="quiet" icon="file-text" label={t("Источник: итоги визита", "Дереккөз: қабылдау қорытындысы")}
            onPress={() => go({ name: "history", visitId: plan.visit_id })} />}
        </Card>;
      })}
  </>;
}

function FollowUps() {
  const { t, features } = useApp();
  const [queue, setQueue] = useState<Queue | undefined>();
  const list = useLoad<Task[]>(features.includes("care") ? "/doctor/follow-ups" + (queue ? "?queue=" + queue : "") : undefined);
  const filters: { key?: Queue; label: string }[] = [
    { label: t("Все", "Барлығы") },
    { key: "pending_review", label: t("Ожидают проверки", "Тексеруді күтуде") },
    { key: "overdue", label: t("Просрочено", "Мерзімі өтті") },
    { key: "due_soon", label: t("До срока ≤ 2 дней", "Мерзімге ≤ 2 күн") },
    { key: "completed", label: t("Выполнено", "Орындалды") },
  ];
  const rows = (list.value ?? []).filter(task => queue || task.queue !== "archived");
  return <>
    <Title>{t("Мои пациенты на контроле", "Бақылаудағы пациенттерім")}</Title>
    {!features.includes("care") ? <State empty={t("Контроль лечения недоступен в этом филиале.", "Бұл филиалда емді бақылау қолжетімсіз.")} /> : <>
      <Group>{filters.map(f => <Choice key={f.key ?? "all"} label={f.label} active={queue === f.key} onPress={() => setQueue(f.key)} />)}</Group>
      {!list.value ? <State error={list.error} /> : !rows.length
        ? <State empty={t("Нет пациентов в этой группе.", "Бұл топта пациенттер жоқ.")} />
        : <Card>{rows.map(task => <TaskRow key={task.id} task={task} doctor section={task.status === "pending_review" ? "result" : undefined} />)}</Card>}
      <Hint>{t("Сроки считаются по времени филиала. Результат, поданный вовремя, не считается просрочкой пациента.",
        "Мерзім филиал уақытымен есептеледі. Уақытында жіберілген нәтиже пациенттің кешігуі болып саналмайды.")}</Hint>
    </>}
  </>;
}

function Reviews() {
  const { t, features } = useApp();
  const list = useLoad<Task[]>(features.includes("care") ? "/doctor/reviews" : undefined);
  return <>
    <Title>{t("Проверка результатов", "Нәтижелерді тексеру")}</Title>
    {!features.includes("care") ? <State empty={t("Контроль лечения недоступен в этом филиале.", "Бұл филиалда емді бақылау қолжетімсіз.")} />
      : !list.value ? <State error={list.error} /> : !list.value.length
        ? <State empty={t("Результатов на проверке нет.", "Тексерілетін нәтижелер жоқ.")} />
        : <Card>{list.value.map(task => <TaskRow key={task.id} task={task} doctor section="result" />)}</Card>}
  </>;
}

/* ───────────── Details ───────────── */

export function TaskDetails({ id: taskId, section }: { id: string; section?: "barrier" | "result" }) {
  const { role, features } = useApp();
  const doctor = role === "doctor";
  const list = useLoad<Task[]>(features.includes("care") ? (doctor ? "/doctor/follow-ups" : "/patient/tasks") : undefined);
  const { t } = useApp();
  if (!features.includes("care")) return <State empty={t("Контроль лечения недоступен в этом филиале.", "Бұл филиалда емді бақылау қолжетімсіз.")} />;
  if (!list.value) return <State error={list.error} />;
  const task = list.value.find(v => v.id === taskId);
  if (!task) return <State empty={t("Назначение недоступно.", "Тағайындау қолжетімсіз.")} />;
  return <>
    <Summary task={task} doctor={doctor} />
    {!doctor && task.drug && <Card><DrugScanner key={task.id} task={task} /></Card>}
    {doctor ? <DoctorTask task={task} /> : <PatientTask task={task} initial={section} />}
    <History task={task} doctor={doctor} />
  </>;
}

function Summary({ task, doctor }: { task: Task; doctor: boolean }) {
  const { t } = useApp();
  return <Card>
    <Badge tone={tone(task)}>{taskLabel(task, t)}</Badge>
    <Heading>{task.prescription}</Heading>
    <Label>{doctor ? task.patient_name : task.doctor_name}</Label>
    <Small>{task.clinic_name} · {t("срок до", "мерзімі")} {date(task.due_date)}{task.version > 1 ? ` · ${t("редакция", "нұсқа")} ${task.version}` : ""}</Small>
    {task.requires_result && <Small>{t("Нужен результат для проверки врачом.", "Дәрігер тексеруі үшін нәтиже қажет.")}</Small>}
    {task.marked_at && <Small>{t("Пациент отметил выполнение", "Пациент орындағанын белгіледі")} {when(task.marked_at)}</Small>}
    {task.is_current === false && <Hint>{t("Это предыдущая редакция назначения.", "Бұл тағайындаудың алдыңғы нұсқасы.")}</Hint>}
  </Card>;
}

function ReviewCard({ review, task, doctor }: { review: Review; task: Task; doctor: boolean }) {
  const { t } = useApp();
  return <Card style={{ backgroundColor: colors.bg }}>
    <Small>{t("Отправлено", "Жіберілді")} {when(review.submitted_at)}</Small>
    {review.text ? <Label>{review.text}</Label> : null}
    <DocButton documentId={review.document_id} patientId={doctor ? task.patient_id : undefined} />
    {review.decision === "accepted" && <Badge tone="green">{t("Результат принят", "Нәтиже қабылданды")}</Badge>}
    {review.decision === "clarification" && <Badge tone="amber">{t("Нужно уточнение", "Нақтылау қажет")}</Badge>}
    {!review.decision && <Badge tone="purple">{t("Отправлено на проверку", "Тексеруге жіберілді")}</Badge>}
    {review.decision && <Small>{task.doctor_name}{review.reviewed_at ? " · " + when(review.reviewed_at) : ""}</Small>}
    {review.comment ? <Label>{review.comment}</Label> : null}
  </Card>;
}

function History({ task, doctor }: { task: Task; doctor: boolean }) {
  const { t, go } = useApp();
  return <>
    {task.reviews.length > 0 && <>
      <Heading>{t("Результаты", "Нәтижелер")}</Heading>
      {[...task.reviews].reverse().map(r => <ReviewCard key={r.id} review={r} task={task} doctor={doctor} />)}
    </>}
    {task.case_ids.some(c => c !== task.check_in?.case_id) && <Card>
      {task.case_ids.filter(c => c !== task.check_in?.case_id).map((c, i) => <ListLink key={c} icon="message-circle" label={t("Диалог с ", "Диалог: ") + (doctor ? task.patient_name : task.doctor_name)}
        sub={task.case_ids.length > 1 ? `#${i + 1}` : undefined} onPress={() => go({ name: "thread", id: c })} />)}
    </Card>}
  </>;
}

/* ───────────── Patient actions ───────────── */

function PatientTask({ task, initial }: { task: Task; initial?: "barrier" | "result" }) {
  const { t, post, refresh, go, features } = useApp();
  const [mode, setMode] = useState<"barrier" | "result" | undefined>(initial);
  const { run, busy, error } = useAction();
  const review = lastReview(task);
  const complete = () => run(async () => {
    await post<Receipt>(`/patient/tasks/${id(task.id)}/completion`);
    refresh();
  });
  return <>
    {task.status === "clarification" && review?.comment && <Card style={{ borderColor: colors.amber }}>
      <Label style={{ fontWeight: "700" }}>{t("Врач просит уточнить", "Дәрігер нақтылауды сұрайды")}</Label>
      <Label>{review.comment}</Label>
      <Small>{t("Отправьте другой документ для этого назначения.", "Осы тағайындау үшін басқа құжат жіберіңіз.")}</Small>
    </Card>}
    {task.status === "pending_review" && <Card>
      <Label>{t("Результат отправлен на проверку. Решение врача появится здесь.", "Нәтиже тексеруге жіберілді. Дәрігер шешімі осында көрінеді.")}</Label>
    </Card>}
    <ErrorLine text={error} />
    <Group>
      {task.can_complete && <Button icon="check" disabled={busy} label={busy ? t("Сохраняем…", "Сақталуда…") : t("Выполнено", "Орындалды")} onPress={() => void complete()} />}
      {task.can_report_barrier && <Button tone={mode === "barrier" ? "primary" : "secondary"} label={t("Не получается выполнить", "Орындай алмаймын")} onPress={() => setMode(mode === "barrier" ? undefined : "barrier")} />}
      {task.can_submit && <Button tone={mode === "result" ? "primary" : "secondary"} icon="paperclip" label={t("Прикрепить результат", "Нәтижені тіркеу")} onPress={() => setMode(mode === "result" ? undefined : "result")} />}
      {features.includes("messages") && <Button tone="quiet" icon="message-circle" label={t("Задать вопрос", "Сұрақ қою")}
        onPress={() => go({ name: "ask", source: { visitId: task.visit_id, taskId: task.id, topic: "prescription" } })} />}
    </Group>
    {task.can_complete && task.requires_result && <Small>{t("Отметка «Выполнено» не заменяет проверку врача: результат нужно прикрепить отдельно.",
      "«Орындалды» белгісі дәрігер тексеруін алмастырмайды: нәтижені бөлек тіркеу керек.")}</Small>}
    {mode === "barrier" && <BarrierPanel task={task} onResult={() => setMode("result")} />}
    {mode === "result" && <ResultPanel task={task} />}
  </>;
}

function BarrierPanel({ task, onResult }: { task: Task; onResult: () => void }) {
  const { t, post } = useApp();
  const reasons = barrierReasons(t);
  const [reason, setReason] = useState<Barrier | undefined>(task.barrier ?? undefined);
  const [receipt, setReceipt] = useState<Receipt>();
  const { run, busy, error } = useAction();
  const chosen = reasons.find(r => r.key === reason);
  const send = () => run(async () => {
    if (!reason) return;
    setReceipt(await post<Receipt>(`/patient/tasks/${id(task.id)}/barriers`, { reason }));
  });
  return <Card>
    <Heading style={{ fontSize: 17 }}>{t("Что мешает?", "Не кедергі?")}</Heading>
    <View style={{ gap: 8 }}>{reasons.map(r => <Choice key={r.key} label={r.label} active={reason === r.key} onPress={() => { setReason(r.key); setReceipt(undefined) }} />)}</View>
    {chosen && !receipt && <>
      <Small>{chosen.hint}</Small>
      <Hint>{t("Причина сохранится в задаче. Назначение не изменится, и врачу ничего не отправится без вашего подтверждения.",
        "Себеп тапсырмада сақталады. Тағайындау өзгермейді, сіз растамайынша дәрігерге ештеңе жіберілмейді.")}</Hint>
      <ErrorLine text={error} />
      <Button disabled={busy} label={busy ? t("Проверяем…", "Тексерілуде…") : t("Показать варианты", "Нұсқаларды көрсету")} onPress={() => void send()} />
    </>}
    {receipt && <NextStep task={task} receipt={receipt} onResult={onResult} />}
  </Card>;
}

function NextStep({ task, receipt, onResult }: { task: Task; receipt: Receipt; onResult: () => void }) {
  const { t, openIn, go } = useApp();
  const [district,setDistrict]=useState("");
  const options: Option[] = receipt.options ?? [];
  const step = receipt.next_step;
  const source = { visitId: task.visit_id, taskId: task.id };
  if (step === "submit_result") return <>
    <Label>{t("Прикрепите результат из другой лаборатории — врач проверит, подходит ли он.", "Басқа зертхананың нәтижесін тіркеңіз — дәрігер оның сәйкес келетінін тексереді.")}</Label>
    <Button icon="paperclip" label={t("Прикрепить результат", "Нәтижені тіркеу")} onPress={onResult} />
  </>;
  if (step === "ask_doctor") return <>
    <Label>{t("Задайте вопрос врачу — назначение будет приложено к вопросу.", "Дәрігерге сұрақ қойыңыз — тағайындау сұраққа тіркеледі.")}</Label>
    <Button icon="message-circle" label={t("Задать вопрос врачу", "Дәрігерге сұрақ қою")} onPress={() => go({ name: "ask", source: { ...source, topic: "prescription" } })} />
  </>;
  if (step === "request_change") return <>
    <Label>{t("Опишите причину. Действующее назначение сохраняется до решения врача.", "Себебін жазыңыз. Қолданыстағы тағайындау дәрігер шешіміне дейін сақталады.")}</Label>
    <Button icon="edit-3" label={t("Отправить запрос врачу", "Дәрігерге сұрау жіберу")} onPress={() => go({ name: "ask", source: { ...source, topic: "change" } })} />
  </>;
  if (step === "contact_clinic" || !step || !options.length) return <>
    <Label>{t("Нет подтверждённых данных для подбора. Уточните у администратора клиники.", "Таңдау үшін расталған деректер жоқ. Емхана әкімшісінен нақтылаңыз.")}</Label>
    {(step === "compare_prices" || step === "contact_clinic") && <Small>{money(null, t)}</Small>}
  </>;
  const filtered=step==="branches" ? options.filter(o=>(o.branch+" "+o.address).toLocaleLowerCase().includes(district.trim().toLocaleLowerCase())) : options;
  const sorted = step === "compare_prices"
    ? [...options].sort((a, b) => (a.price == null ? Infinity : Number(a.price)) - (b.price == null ? Infinity : Number(b.price)))
    : filtered;
  const title = { compare_prices: t("Цены в доступных филиалах", "Қолжетімді филиалдардағы бағалар"),
    find_slots: t("Ближайшее свободное время", "Ең жақын бос уақыт"), branches: t("Филиалы с этой услугой", "Осы қызметі бар филиалдар") }[step as "compare_prices" | "find_slots" | "branches"];
  return <>
    <Label style={{ fontWeight: "700" }}>{title}</Label>
    {step==="branches" && <Field placeholder={t("Район, улица или филиал","Аудан, көше немесе филиал")} value={district} onChangeText={setDistrict} />}
    {step==="branches" && !sorted.length && <Small>{t("По этому адресу филиалов не найдено.", "Осы мекенжайда филиал табылмады.")}</Small>}
    {step==="find_slots" && <Button tone="secondary" label={t("Объединить услуги за один приезд", "Бір сапарға бірнеше қызметті біріктіру")} onPress={()=>go({name:"stage4"})} />}
    {sorted.map((o, i) => <Card key={o.branch_id + i} style={{ backgroundColor: colors.bg, gap: 8 }}>
      <Label style={{ fontWeight: "600" }}>{o.branch}</Label>
      <Small>{o.address}</Small>
      <Small>{money(o.price, t)}</Small>
      <Group>{o.slot_ids.slice(0, step === "find_slots" ? 6 : 3).map((slot, k) => <Choice key={slot} label={o.starts[k] ? when(o.starts[k]) : slot}
        onPress={() => openIn(o.clinic_id, o.branch_id, { name: "confirm", slotId: slot })} />)}</Group>
      <Button tone="quiet" label={t("Другие даты", "Басқа күндер")} onPress={() => openIn(o.clinic_id, o.branch_id, { name: "slots", serviceId: o.service_id })} />
    </Card>)}
    <Small>{t("Запись создаётся только после вашего подтверждения.", "Жазылу тек сіз растағаннан кейін жасалады.")}</Small>
  </>;
}

function ResultPanel({ task }: { task: Task }) {
  const { t, post, refresh, branchId, clinicId, openIn } = useApp();
  const [docs, setDocs] = useState<Document[]>([]);
  const [text, setText] = useState("");
  const [review, setReview] = useState(false);
  const [sent, setSent] = useState<Receipt>();
  const { run, busy, error } = useAction();
  const here = branchId === task.branch_id && clinicId === task.clinic_id;
  const submit = () => run(async () => {
    const body: { document_id: string; text?: string } = { document_id: docs[0].id };
    if (text.trim()) body.text = text.trim();
    setSent(await post<Receipt>(`/patient/tasks/${id(task.id)}/submissions`, body));
    refresh();
  });
  if (sent) return <Card>
    <Badge tone="purple">{t("Отправлено на проверку", "Тексеруге жіберілді")}</Badge>
    <Label>{t("Врач проверит результат и укажет, принят ли он для этого назначения.", "Дәрігер нәтижені тексеріп, осы тағайындауға қабылданғанын көрсетеді.")}</Label>
  </Card>;
  return <Card>
    <Heading style={{ fontSize: 17 }}>{t("Результат для проверки", "Тексеруге арналған нәтиже")}</Heading>
    {!here && <Button tone="secondary" icon="map-pin" label={t("Перейти в филиал назначения", "Тағайындау филиалына өту")}
      onPress={() => openIn(task.clinic_id, task.branch_id, { name: "task", id: task.id, section: "result" })} />}
    <Attachments value={docs} onChange={d => { setDocs(d); setReview(false) }} branchId={task.branch_id} clinicId={task.clinic_id} single />
    <Field multiline maxLength={4000} placeholder={t("Комментарий для врача (необязательно)", "Дәрігерге түсініктеме (міндетті емес)")} value={text} onChangeText={v => { setText(v); setReview(false) }} />
    {docs.length > 0 && !review && <Button label={t("Проверить перед отправкой", "Жіберер алдында тексеру")} onPress={() => setReview(true)} />}
    {docs.length > 0 && review && <Card style={{ backgroundColor: colors.bg }}>
      <Small>{t("Врач", "Дәрігер")}: <Label>{task.doctor_name}</Label></Small>
      <Small>{t("Клиника", "Емхана")}: <Label>{task.clinic_name}</Label></Small>
      <Small>{t("Назначение", "Тағайындау")}: <Label>{task.prescription}</Label></Small>
      <Small>{t("Файл", "Файл")}: <Label>{docs[0].name} · {date(docs[0].date)}</Label></Small>
      {text.trim() ? <Small>{t("Комментарий", "Түсініктеме")}: <Label>{text.trim()}</Label></Small> : null}
      <Small>{t("Файл будет привязан к этому назначению. Старая запись в медкарте сама по себе задачу не закрывает.",
        "Файл осы тағайындауға байланады. Медкартадағы ескі жазба тапсырманы өзі жаппайды.")}</Small>
      <ErrorLine text={error} />
      <Row><Button style={{ flex: 1 }} disabled={busy} label={busy ? t("Проверяем отправку…", "Жіберу тексерілуде…") : t("Отправить на проверку", "Тексеруге жіберу")} onPress={() => void submit()} />
        <Button tone="quiet" label={t("Изменить", "Өзгерту")} onPress={() => setReview(false)} /></Row>
    </Card>}
  </Card>;
}

/* ───────────── Doctor review ───────────── */

function DoctorTask({ task }: { task: Task }) {
  const { t, go, post, refresh, features } = useApp();
  const review = lastReview(task);
  const pending = task.status === "pending_review" && review && !review.decision ? review : undefined;
  const [decision, setDecision] = useState<"accepted" | "clarification">();
  const [comment, setComment] = useState("");
  const [saved, setSaved] = useState<Receipt>();
  const { run, busy, error, setError } = useAction();
  const decide = () => run(async () => {
    if (!pending || !decision) return;
    if (decision === "clarification" && !comment.trim()) { setError(t("Для уточнения нужен комментарий.", "Нақтылау үшін түсініктеме қажет.")); return }
    const body: { decision: string; comment?: string } = { decision };
    if (comment.trim()) body.comment = comment.trim();
    setSaved(await post<Receipt>(`/doctor/reviews/${id(pending.id)}/decision`, body));
    refresh();
  });
  return <>
    {features.includes("messages") && <DoctorCheckIn task={task} />}
    {features.includes("chart") && <Button tone="secondary" icon="user" label={t("Карта пациента", "Пациент картасы")}
      onPress={() => go({ name: "chart", patientId: task.patient_id, visitId: task.visit_id })} />}
    {saved && <Card><Badge tone={saved.task_status === "completed" ? "green" : "amber"}>
      {saved.task_status === "completed" ? t("Результат принят", "Нәтиже қабылданды") : t("Запрошено уточнение", "Нақтылау сұралды")}</Badge></Card>}
    {pending && !saved && <Card style={{ borderColor: colors.purple }}>
      <Heading style={{ fontSize: 17 }}>{t("Проверка результата", "Нәтижені тексеру")}</Heading>
      <Small>{t("Подано", "Жіберілді")} {when(pending.submitted_at)}</Small>
      {pending.text ? <Label>{pending.text}</Label> : null}
      <DocButton documentId={pending.document_id} patientId={task.patient_id} />
      <Hint>{t("Открытие файла не считается проверкой. Сохраните решение отдельно.", "Файлды ашу тексеру болып саналмайды. Шешімді бөлек сақтаңыз.")}</Hint>
      <Group>
        <Choice label={t("Принять", "Қабылдау")} active={decision === "accepted"} onPress={() => setDecision("accepted")} />
        <Choice label={t("Нужно уточнение", "Нақтылау қажет")} active={decision === "clarification"} onPress={() => setDecision("clarification")} />
      </Group>
      {decision && <Field multiline maxLength={4000} value={comment} onChangeText={setComment}
        placeholder={decision === "clarification" ? t("Что нужно уточнить или прислать (обязательно)", "Нені нақтылау не жіберу керек (міндетті)") : t("Комментарий для пациента", "Пациентке түсініктеме")} />}
      <ErrorLine text={error} />
      <Button disabled={busy || !decision || (decision === "clarification" && !comment.trim())} icon="check-circle"
        label={busy ? t("Сохраняем…", "Сақталуда…") : t("Проверил — сохранить решение", "Тексердім — шешімді сақтау")} onPress={() => void decide()} />
    </Card>}
  </>;
}
