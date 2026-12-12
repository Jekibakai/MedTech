import React, { useMemo, useState } from "react";
import { View } from "react-native";
import { useApp } from "../context";
import { date, dayOffset, money, taskLabel, when } from "../format";
import { Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Hint, Label, ListLink, Row, Small, State, Title } from "../ui";
import type { Language } from "../types";
import { Check, Divider, Line, Note, WordDiff, hhmm, isDate, isTime, useFetch, useSend, type Models } from "./common";

type Task = Models["Task"];
type Plan = Models["Plan"];
type Reminder = Models["Reminder"];
type Payment = Models["ConsultationPayment"];
type Preview = Models["RevisionPreview"];
type Receipt = Models["Receipt"];
type PolicyView = Models["PolicyView"];
type Policy = Models["ContactPolicy"];
type Report = Models["CareReport"];

export default function Stage3() {
  const { role } = useApp();
  return role === "patient" ? <PatientCalendar /> : <DoctorClinic />;
}

/* ───────────── Пациент: календарь лечения ───────────── */

function PatientCalendar() {
  const { t, features } = useApp();
  const care = features.includes("care");
  const plans = useFetch<Plan[]>(care ? "/patient/plans" : undefined);
  const [open, setOpen] = useState<string>();
  const days = useMemo(() => {
    const all = (plans.value ?? []).flatMap(p => p.tasks).filter(x => x.is_current !== false);
    const map = new Map<string, Task[]>();
    for (const task of all.sort((a, b) => a.due_date.localeCompare(b.due_date))) {
      map.set(task.due_date, [...(map.get(task.due_date) ?? []), task]);
    }
    return [...map.entries()];
  }, [plans.value]);
  return <>
    <Title>{t("Календарь лечения", "Ем күнтізбесі")}</Title>
    {!care ? <Card><Note text={t("В этом филиале календарь лечения недоступен.", "Бұл филиалда ем күнтізбесі қолжетімсіз.")} /></Card> : <>
      <Small>{t("Назначения врача по датам. Изменить назначение может только врач.", "Дәрігер тағайындаулары күндер бойынша. Тағайындауды тек дәрігер өзгерте алады.")}</Small>
      {plans.value ? days.length === 0 ? <State empty={t("Назначений пока нет.", "Әзірге тағайындаулар жоқ.")} /> :
        days.map(([day, tasks]) => <View key={day} style={{ gap: 8 }}>
          <Heading style={{ fontSize: 16 }}>{date(day)}</Heading>
          {tasks.map(task => <TaskCard key={task.id} task={task} open={open === task.id} toggle={() => setOpen(open === task.id ? undefined : task.id)} reload={plans.reload} />)}
        </View>) : <State error={plans.error} />}
      <Reminders />
    </>}
    {features.includes("payments") && <Payments />}
  </>;
}

function occurrenceText(task: Task, t: Language) {
  return task.repeat_count > 1 ? t(`${task.occurrence} из ${task.repeat_count}, каждые ${task.interval_days} дн.`, `${task.repeat_count} ішінен ${task.occurrence}, әр ${task.interval_days} күн`) : "";
}

function TaskCard({ task, open, toggle, reload }: { task: Task; open: boolean; toggle: () => void; reload: () => void }) {
  const { t, go } = useApp();
  return <Card>
    <ListLink icon="calendar" label={task.prescription} sub={[task.doctor_name, taskLabel(task, t), occurrenceText(task, t)].filter(Boolean).join(" · ")} onPress={toggle} />
    <Group>
      <Badge tone={task.status === "completed" ? "green" : task.days_left < 0 ? "red" : "grey"}>{taskLabel(task, t)}</Badge>
      <Badge tone="purple">{t("Редакция ", "Нұсқа ") + task.version}</Badge>
      <Badge tone={task.reminders_enabled ? "green" : "grey"}>{task.reminders_enabled ? t("Напомнить в ", "Еске салу ") + hhmm(task.reminder_time) : t("Без напоминаний", "Еске салусыз")}</Badge>
    </Group>
    {open && <>
      <Divider />
      <ReminderForm task={task} saved={reload} />
      <Divider />
      <TaskHistory id={task.id} />
      <Button tone="secondary" icon="external-link" label={t("Открыть задачу", "Тапсырманы ашу")} onPress={() => go({ name: "task", id: task.id })} />
    </>}
  </Card>;
}

function ReminderForm({ task, saved }: { task: Task; saved: () => void }) {
  const { t } = useApp();
  const [enabled, setEnabled] = useState(task.reminders_enabled);
  const [at, setAt] = useState(hhmm(task.reminder_time) || "09:00");
  const [done, setDone] = useState("");
  const { send, busy, error, setError } = useSend();
  async function save() {
    setDone("");
    if (!isTime(at)) { setError(t("Укажите время в формате ЧЧ:ММ, например 08:30.", "Уақытты СС:ММ түрінде енгізіңіз, мысалы 08:30.")); return; }
    const receipt = await send<Receipt>(`/patient/tasks/${encodeURIComponent(task.id)}/reminders`, { enabled, at });
    if (receipt) { setDone(t("Сохранено для всех задач назначения.", "Тағайындаудың барлық тапсырмалары үшін сақталды.")); saved(); }
  }
  return <View style={{ gap: 8 }}>
    <Label style={{ fontWeight: "700" }}>{t("Напоминание", "Еске салу")}</Label>
    <Check label={t("Напоминать в день задачи", "Тапсырма күні еске салу")} value={enabled} onChange={v => { setEnabled(v); setDone(""); }} />
    <Row>
      <Field style={{ flex: 1 }} value={at} onChangeText={v => { setAt(v); setDone(""); }} placeholder="08:30" keyboardType="numbers-and-punctuation" maxLength={5} editable={enabled} />
      <Button label={busy ? t("Сохраняем…", "Сақталуда…") : t("Сохранить", "Сақтау")} disabled={busy} onPress={() => void save()} />
    </Row>
    <Small>{t("Время местное для филиала. Текст уведомления нейтральный, без медицинских подробностей.", "Уақыт филиалдың жергілікті уақыты. Хабарлама бейтарап, медициналық мәліметсіз.")}</Small>
    <ErrorLine text={error} />
    <Note tone="ok" text={done} />
  </View>;
}

function TaskHistory({ id, role = "patient" }: { id: string; role?: "patient" | "doctor" }) {
  const { t } = useApp();
  const history = useFetch<Task[]>(`/${role}/tasks/${encodeURIComponent(id)}/history`);
  return <View style={{ gap: 8 }}>
    <Label style={{ fontWeight: "700" }}>{t("История редакций", "Нұсқалар тарихы")}</Label>
    {history.value ? history.value.length === 0 ? <Small>{t("Изменений не было.", "Өзгерістер болмады.")}</Small> :
      history.value.map(item => <View key={item.id + item.version} style={{ gap: 2 }}>
        <Row style={{ justifyContent: "space-between" }}>
          <Small style={{ fontWeight: "700" }}>{t("Редакция ", "Нұсқа ") + item.version} · {date(item.due_date)}</Small>
          <Badge tone={item.is_current ? "green" : "grey"}>{item.is_current ? t("Действует", "Қолданыста") : t("Заменена", "Ауыстырылды")}</Badge>
        </Row>
        <Small>{item.prescription}{item.status === "completed" ? " · " + t("выполнено", "орындалды") : ""}</Small>
        <Small>{t("Опубликовано ", "Жарияланды ") + when(item.published_at)}</Small>
      </View>) : history.error ? <ErrorLine text={history.error} /> : <Small>{t("Загружаем…", "Жүктелуде…")}</Small>}
  </View>;
}

function Reminders() {
  const { t } = useApp();
  const list = useFetch<Reminder[]>("/patient/reminders");
  return <Card>
    <Heading>{t("Ближайшие напоминания", "Жақын еске салулар")}</Heading>
    {list.value ? list.value.length === 0 ? <Small>{t("Запланированных напоминаний нет.", "Жоспарланған еске салу жоқ.")}</Small> :
      list.value.map(r => <Line key={r.event_id} left={t(r.text, r.text_kk)} right={when(r.scheduled_at)} />) :
      list.error ? <ErrorLine text={list.error} /> : <Small>{t("Загружаем…", "Жүктелуде…")}</Small>}
  </Card>;
}

function Payments() {
  const { t } = useApp();
  const list = useFetch<Payment[]>("/patient/consultation-payments");
  return <Card>
    <Heading>{t("Платные консультации", "Ақылы кеңестер")}</Heading>
    <Small>{t("Оплаты этой клиники по данным МИС.", "МАЖ деректері бойынша осы емхананың төлемдері.")}</Small>
    {list.value ? list.value.length === 0 ? <Small>{t("Оплаченных консультаций нет.", "Төленген кеңестер жоқ.")}</Small> :
      list.value.map(p => <View key={p.id} style={{ gap: 2 }}>
        <Line left={when(p.paid_at)} right={money(p.amount, t)} strong />
        <Group><Badge>{t("Оплачено", "Төленді")}</Badge>{p.demo && <Badge tone="amber">{t("Демо-оплата", "Демо-төлем")}</Badge>}</Group>
      </View>) : list.error ? <ErrorLine text={list.error} /> : <Small>{t("Загружаем…", "Жүктелуде…")}</Small>}
  </Card>;
}

/* ───────────── Врач: редакции, условия клиники, отчёт ───────────── */

function DoctorClinic() {
  const { t, features } = useApp();
  const [section, setSection] = useState<"tasks" | "policy" | "report">("tasks");
  const tabs = [
    features.includes("care") && { id: "tasks" as const, label: t("Назначения", "Тағайындаулар") },
    features.includes("clinic_settings") && { id: "policy" as const, label: t("Условия клиники", "Емхана шарттары") },
    features.includes("clinic_reports") && { id: "report" as const, label: t("Отчёт", "Есеп") },
  ].filter(Boolean) as { id: "tasks" | "policy" | "report"; label: string }[];
  const active = tabs.find(x => x.id === section)?.id ?? tabs[0]?.id;
  return <>
    <Title>{t("Назначения и клиника", "Тағайындаулар және емхана")}</Title>
    {tabs.length === 0 ? <Card><Note text={t("Нет прав на эти разделы в выбранном филиале.", "Таңдалған филиалда бұл бөлімдерге құқық жоқ.")} /></Card> : <>
      <Group>{tabs.map(x => <Choice key={x.id} label={x.label} active={active === x.id} onPress={() => setSection(x.id)} />)}</Group>
      {active === "tasks" && <Revisions />}
      {active === "policy" && <PolicyEditor />}
      {active === "report" && <CareReport />}
    </>}
  </>;
}

function Revisions() {
  const { t } = useApp();
  const list = useFetch<Task[]>("/doctor/follow-ups");
  const [selected, setSelected] = useState<string>();
  const [gone, setGone] = useState(false);
  const tasks = (list.value ?? []).filter(x => x.is_current !== false && x.queue !== "archived");
  const task = tasks.find(x => x.id === selected);
  if (selected && list.value && !task && !gone) setGone(true);
  if (task) return <>
    <Button tone="quiet" icon="arrow-left" label={t("К списку назначений", "Тағайындаулар тізіміне")} onPress={() => setSelected(undefined)} />
    <RevisionEditor key={task.id} task={task} published={() => { setSelected(undefined); list.reload(); }} />
  </>;
  return <>
    {gone && <Card><Note tone="warn" text={t("Назначение уже изменено другой редакцией. Выберите актуальную версию.", "Тағайындау басқа нұсқамен өзгертілген. Өзекті нұсқаны таңдаңыз.")} />
      <Button tone="secondary" label={t("Понятно", "Түсінікті")} onPress={() => { setGone(false); setSelected(undefined); }} /></Card>}
    <Small>{t("Выберите назначение, чтобы изменить будущие задачи. Выполненные задачи не меняются.", "Болашақ тапсырмаларды өзгерту үшін тағайындауды таңдаңыз. Орындалған тапсырмалар өзгермейді.")}</Small>
    {list.value ? tasks.length === 0 ? <State empty={t("Активных назначений нет.", "Белсенді тағайындаулар жоқ.")} /> :
      <Card>{tasks.map(x => <ListLink key={x.id} icon="edit-3" label={x.patient_name + " · " + x.prescription}
        sub={[date(x.due_date), t("редакция ", "нұсқа ") + x.version, occurrenceText(x, t)].filter(Boolean).join(" · ")} onPress={() => setSelected(x.id)} />)}</Card> :
      <State error={list.error} />}
  </>;
}

function RevisionEditor({ task, published }: { task: Task; published: () => void }) {
  const { t, today } = useApp();
  const [prescription, setPrescription] = useState(task.prescription);
  const [due, setDue] = useState(task.due_date);
  const [requires, setRequires] = useState(task.requires_result);
  const [count, setCount] = useState(String(task.repeat_count || 1));
  const [gap, setGap] = useState(String(task.interval_days || 1));
  const [preview, setPreview] = useState<Preview>();
  const [sure, setSure] = useState(false);
  const [receipt, setReceipt] = useState<Receipt>();
  const checking = useSend();
  const publishing = useSend();
  const [local, setLocal] = useState("");
  const edit = <V,>(setter: (v: V) => void) => (v: V) => { setter(v); setPreview(undefined); setSure(false); setLocal(""); };
  function body() {
    const repeat = Number(count), days = Number(gap);
    if (!prescription.trim()) return t("Заполните текст назначения.", "Тағайындау мәтінін толтырыңыз.");
    if (!isDate(due)) return t("Укажите дату в формате ГГГГ-ММ-ДД.", "Күнді ЖЖЖЖ-АА-КК түрінде енгізіңіз.");
    if (!Number.isInteger(repeat) || repeat < 1 || repeat > 90) return t("Повторов — от 1 до 90.", "Қайталау саны — 1-ден 90-ға дейін.");
    if (!Number.isInteger(days) || days < 1 || days > 365) return t("Интервал — от 1 до 365 дней.", "Аралық — 1-ден 365 күнге дейін.");
    return { prescription: prescription.trim(), due_date: due, requires_result: requires, service_id: task.service_id, repeat_count: repeat, interval_days: days };
  }
  async function check() {
    const data = body();
    if (typeof data === "string") { setLocal(data); return; }
    setLocal("");
    const result = await checking.send<Preview>(`/doctor/tasks/${encodeURIComponent(task.id)}/revisions/preview`, data);
    if (result) { setPreview(result); setSure(false); }
  }
  async function publish() {
    const data = body();
    if (typeof data === "string" || !preview) return;
    const result = await publishing.send<Receipt>(`/doctor/tasks/${encodeURIComponent(task.id)}/revisions/publish`,
      { ...data, expected_version: preview.expected_version, confirmed: true, preview_id: preview.preview_id },
      () => { setPreview(undefined); setSure(false); });
    if (result) setReceipt(result);
  }
  if (receipt) return <Card>
    <Note tone="ok" text={t(`Редакция ${receipt.version ?? ""} опубликована. Задач в календаре: ${receipt.task_ids?.length ?? 0}.`, `${receipt.version ?? ""} нұсқа жарияланды. Күнтізбедегі тапсырмалар: ${receipt.task_ids?.length ?? 0}.`)} />
    <Small>{t("Пациент увидит обновлённый календарь. Уведомление нейтральное.", "Пациент жаңартылған күнтізбені көреді. Хабарлама бейтарап.")}</Small>
    <Button label={t("Готово", "Дайын")} onPress={published} />
  </Card>;
  return <>
    <Card>
      <Heading>{task.patient_name}</Heading>
      <Small>{t("Текущая редакция ", "Ағымдағы нұсқа ") + task.version + " · " + date(task.due_date)}</Small>
      <Label>{t("Назначение", "Тағайындау")}</Label>
      <Field multiline value={prescription} onChangeText={edit(setPrescription)} placeholder={t("Текст назначения", "Тағайындау мәтіні")} />
      <Label>{t("Первая дата", "Бірінші күн")}</Label>
      <Field value={due} onChangeText={edit(setDue)} placeholder={today} maxLength={10} />
      <Row>
        <View style={{ flex: 1, gap: 6 }}><Label>{t("Сколько раз", "Неше рет")}</Label><Field value={count} onChangeText={edit(setCount)} keyboardType="number-pad" maxLength={2} /></View>
        <View style={{ flex: 1, gap: 6 }}><Label>{t("Каждые, дней", "Әр, күн")}</Label><Field value={gap} onChangeText={edit(setGap)} keyboardType="number-pad" maxLength={3} /></View>
      </Row>
      <Check label={t("Нужен результат (файл или документ)", "Нәтиже қажет (файл немесе құжат)")} value={requires} onChange={edit(setRequires)} />
      <ErrorLine text={local || checking.error} />
      <Button tone="secondary" icon="eye" label={checking.busy ? t("Проверяем…", "Тексерілуде…") : t("Проверить изменения", "Өзгерістерді тексеру")} disabled={checking.busy} onPress={() => void check()} />
    </Card>
    {preview && <Card>
      <Heading>{t("Что изменится", "Не өзгереді")}</Heading>
      <Small>{t("Было → стало", "Болды → болады")}</Small>
      <WordDiff before={preview.current_prescription} after={preview.proposed_prescription} />
      <Label style={{ fontWeight: "700" }}>{t("Даты новых задач", "Жаңа тапсырмалар күндері")}</Label>
      <Group>{preview.scheduled_dates.map(d => <Badge key={d} tone="purple">{date(d)}</Badge>)}</Group>
      <Line left={t("Будут заменены будущие задачи", "Ауыстырылатын болашақ тапсырмалар")} right={String(preview.replaced_task_ids.length)} />
      <Line left={t("Выполненные — не меняются", "Орындалғандар — өзгермейді")} right={String(preview.completed_count)} />
      {preview.pending_reviews > 0 && <Note tone="warn" text={t(`На проверке результатов: ${preview.pending_reviews}. Они останутся у вас в очереди.`, `Тексерудегі нәтижелер: ${preview.pending_reviews}. Олар кезекте қалады.`)} />}
      <Small>{t("Проверено по редакции ", "Тексерілген нұсқа ") + preview.expected_version}</Small>
      <Check label={t("Я проверил(а) изменения и публикую новую редакцию", "Өзгерістерді тексердім және жаңа нұсқаны жариялаймын")} value={sure} onChange={setSure} />
      <ErrorLine text={publishing.error} />
      <Button icon="send" label={publishing.busy ? t("Публикуем…", "Жариялануда…") : t("Опубликовать", "Жариялау")} disabled={!sure || publishing.busy} onPress={() => void publish()} />
    </Card>}
    <Card><TaskHistory id={task.id} role="doctor" /></Card>
  </>;
}

const ZONES: Policy["timezone"][] = ["Asia/Almaty", "Asia/Aqtau", "Asia/Aqtobe", "Asia/Atyrau", "Asia/Oral", "Asia/Qostanay", "Asia/Qyzylorda"];

function PolicyEditor() {
  const view = useFetch<PolicyView>("/doctor/contact-policy");
  if (!view.value) return <State error={view.error} />;
  return <PolicyForm key={view.value.version} view={view.value} saved={view.reload} />;
}

function PolicyForm({ view, saved }: { view: PolicyView; saved: () => void }) {
  const { t } = useApp();
  const [policy, setPolicy] = useState<Policy>({ ...view.policy, start: hhmm(view.policy.start), end: hhmm(view.policy.end) });
  const [hours, setHours] = useState(String(view.policy.response_hours));
  const [local, setLocal] = useState("");
  const [done, setDone] = useState("");
  const { send, busy, error } = useSend();
  const set = (patch: Partial<Policy>) => { setPolicy(p => ({ ...p, ...patch })); setDone(""); };
  async function save() {
    setDone("");
    const response = Number(hours);
    if (!isTime(policy.start) || !isTime(policy.end) || policy.start >= policy.end) { setLocal(t("Часы работы — ЧЧ:ММ, начало раньше конца.", "Жұмыс уақыты — СС:ММ, басы соңынан ерте.")); return; }
    if (!Number.isInteger(response) || response < 1 || response > 72) { setLocal(t("Срок ответа — от 1 до 72 часов.", "Жауап мерзімі — 1-ден 72 сағатқа дейін.")); return; }
    if (!/^(0|[1-9]\d{0,7})$/.test(policy.fee)) { setLocal(t("Стоимость — целое число тенге, 0 — бесплатно.", "Құны — бүтін теңге, 0 — тегін.")); return; }
    setLocal("");
    const receipt = await send<Receipt>("/doctor/contact-policy", { expected_version: view.version, policy: { ...policy, response_hours: response } });
    if (receipt) { setDone(t("Условия сохранены.", "Шарттар сақталды.")); saved(); }
  }
  return <Card>
    <Heading>{t("Условия обращений", "Өтініш шарттары")}</Heading>
    <Small>{t("Версия ", "Нұсқа ") + view.version + t(" · действуют для всего филиала", " · бүкіл филиалға қолданылады")}</Small>
    <Label>{t("Сколько дней после приёма можно писать", "Қабылдаудан кейін неше күн жазуға болады")}</Label>
    <Group>{([7, 14] as const).map(d => <Choice key={d} label={t(d + " дней", d + " күн")} active={policy.days === d} onPress={() => set({ days: d })} />)}</Group>
    <Label>{t("Часовой пояс филиала", "Филиалдың уақыт белдеуі")}</Label>
    <Group>{ZONES.map(z => <Choice key={z} label={z.replace("Asia/", "")} active={policy.timezone === z} onPress={() => set({ timezone: z })} />)}</Group>
    <Row>
      <View style={{ flex: 1, gap: 6 }}><Label>{t("Начало", "Басы")}</Label><Field value={policy.start} onChangeText={v => set({ start: v })} placeholder="09:00" maxLength={5} /></View>
      <View style={{ flex: 1, gap: 6 }}><Label>{t("Конец", "Соңы")}</Label><Field value={policy.end} onChangeText={v => set({ end: v })} placeholder="18:00" maxLength={5} /></View>
    </Row>
    <Row>
      <View style={{ flex: 1, gap: 6 }}><Label>{t("Ответ, рабочих часов", "Жауап, жұмыс сағаты")}</Label><Field value={hours} onChangeText={v => { setHours(v); setDone(""); }} keyboardType="number-pad" maxLength={2} /></View>
      <View style={{ flex: 1, gap: 6 }}><Label>{t("Стоимость, ₸", "Құны, ₸")}</Label><Field value={policy.fee} onChangeText={v => set({ fee: v })} keyboardType="number-pad" maxLength={8} /></View>
    </Row>
    <Check label={t("Принимать новые обращения", "Жаңа өтініштерді қабылдау")} value={policy.accepting_new} onChange={v => set({ accepting_new: v })} />
    <Check label={t("Пациент может отвечать в обращении", "Пациент өтініште жауап бере алады")} value={policy.allow_replies} onChange={v => set({ allow_replies: v })} />
    <Check label={t("Принимать запрошенные файлы после срока", "Мерзімнен кейін сұралған файлдарды қабылдау")} value={policy.allow_requested_files_after_expiry} onChange={v => set({ allow_requested_files_after_expiry: v })} />
    {policy.fee !== "0" && <Hint>{t("Платная консультация: пациент явно подтверждает сумму, списание — один раз.", "Ақылы кеңес: пациент соманы нақты растайды, төлем — бір рет.")}</Hint>}
    <ErrorLine text={local || error} />
    <Note tone="ok" text={done} />
    <Button label={busy ? t("Сохраняем…", "Сақталуда…") : t("Сохранить условия", "Шарттарды сақтау")} disabled={busy} onPress={() => void save()} />
  </Card>;
}

const BARRIERS: Record<string, [string, string]> = {
  cost: ["Стоимость", "Құны"], time: ["Нет времени", "Уақыт жоқ"], distance: ["Далеко ехать", "Алыс"],
  external_lab: ["Сдано в другой лаборатории", "Басқа зертханада тапсырылды"], unclear: ["Непонятно назначение", "Тағайындау түсініксіз"], change: ["Нужна замена", "Ауыстыру қажет"],
};

function CareReport() {
  const { t, today } = useApp();
  const first = today.slice(0, 8) + "01";
  const last = dayOffset(dayOffset(first, 32).slice(0, 8) + "01", -1);
  const [start, setStart] = useState(first);
  const [end, setEnd] = useState(last);
  const [query, setQuery] = useState({ start: first, end: last });
  const [local, setLocal] = useState("");
  const report = useFetch<Report>(`/doctor/care-report?start=${query.start}&end=${query.end}`);
  function show() {
    if (!isDate(start) || !isDate(end) || start > end) { setLocal(t("Укажите период ГГГГ-ММ-ДД, начало не позже конца.", "Кезеңді ЖЖЖЖ-АА-КК түрінде енгізіңіз, басы соңынан кеш емес.")); return; }
    setLocal(""); setQuery({ start, end });
  }
  const r = report.value;
  const n = (v?: number | null) => v == null ? "—" : String(v);
  const pct = (v?: number | null) => v == null ? "—" : Math.round((v <= 1 ? v * 100 : v)) + "%";
  return <>
    <Card>
      <Heading>{t("Обезличенный отчёт филиала", "Филиалдың иесіздендірілген есебі")}</Heading>
      <Row>
        <View style={{ flex: 1, gap: 6 }}><Label>{t("С", "Бастап")}</Label><Field value={start} onChangeText={setStart} maxLength={10} /></View>
        <View style={{ flex: 1, gap: 6 }}><Label>{t("По", "Дейін")}</Label><Field value={end} onChangeText={setEnd} maxLength={10} /></View>
      </Row>
      <ErrorLine text={local} />
      <Button tone="secondary" icon="bar-chart-2" label={t("Показать", "Көрсету")} onPress={show} />
    </Card>
    {r ? <Card>
      <Small>{t("Период ", "Кезең ") + date(r.start) + " — " + date(r.end)}</Small>
      {r.suppressed ? <>
        <Heading style={{ fontSize: 17 }}>{t("Недостаточно данных", "Деректер жеткіліксіз")}</Heading>
        <Small>{t(`Показываем только группы от ${r.minimum_patients} пациентов, чтобы никого нельзя было узнать.`, `Ешкімді тануға болмас үшін тек ${r.minimum_patients} пациенттен бастап топтарды көрсетеміз.`)}</Small>
      </> : <>
        <Line left={t("Назначений со сроком в периоде", "Кезеңде мерзімі бар тағайындаулар")} right={n(r.tasks_due)} />
        <Line left={t("Выполнено в срок", "Мерзімінде орындалды")} right={pct(r.on_time_share)} strong />
        <Line left={t("Отметили пациенты", "Пациенттер белгіледі")} right={n(r.marked_by_patient)} />
        <Line left={t("Подтвердил врач", "Дәрігер растады")} right={n(r.accepted_by_doctor)} />
        <Divider />
        <Line left={t("Результатов поступило", "Нәтижелер түсті")} right={n(r.received)} />
        <Line left={t("Проверено", "Тексерілді")} right={n(r.reviewed)} />
        <Line left={t("Среднее время до проверки", "Тексеруге дейінгі орташа уақыт")} right={r.mean_review_minutes == null ? "—" : Math.round(r.mean_review_minutes) + t(" мин", " мин")} />
        <Divider />
        <Label style={{ fontWeight: "700" }}>{t("Причины затруднений", "Қиындық себептері")}</Label>
        {r.barriers && Object.keys(r.barriers).length ? Object.entries(r.barriers).map(([k, v]) =>
          <Line key={k} left={BARRIERS[k] ? t(...BARRIERS[k]) : k} right={String(v)} />) : <Small>{t("Нет данных", "Дерек жоқ")}</Small>}
        <Divider />
        <Line left={t("Предложено повторных визитов", "Ұсынылған қайта қабылдаулар")} right={n(r.repeat_suggested)} />
        <Line left={t("Из них состоялись", "Оның ішінде өтті")} right={pct(r.repeat_completed_share)} />
      </>}
      <Small>{t("Без имён, текста сообщений и файлов. Отменённые и заменённые задачи не учитываются.", "Атсыз, хабарлама мәтінісіз және файлсыз. Бас тартылған және ауыстырылған тапсырмалар есептелмейді.")}</Small>
    </Card> : <State error={report.error} />}
  </>;
}
