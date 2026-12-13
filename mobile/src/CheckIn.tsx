import React, { useEffect, useState } from "react";
import { AppState, Pressable, View } from "react-native";
import { ApiError } from "./http";
import { useAction, useApp } from "./context";
import { date, dayOffset, money, when } from "./format";
import type { Case, Message, Receipt, Task } from "./types";
import { Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Icon, Label, Row, Small, colors } from "./ui";

type CheckIn = NonNullable<Case["check_in"]>;

// No medical details leave the inbox. The banner opens the authenticated thread.
export function CheckInNotice() {
  const { t, go, get, revision } = useApp();
  const [caseId, setCaseId] = useState<string>();
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      if (AppState.currentState !== "background") {
        try {
          const cases = await get<Case[]>("/patient/cases");
          if (active) setCaseId(cases.find(c => c.check_in && c.unread > 0)?.id);
        } catch {
          if (active) setCaseId(undefined);
        }
      }
      if (active) timer = setTimeout(poll, 15000);
    }
    void poll();
    return () => { active = false; clearTimeout(timer) };
  }, [get, revision]);
  if (!caseId) return null;
  return <Pressable accessibilityRole="button" onPress={() => go({ name: "thread", id: caseId })}>
    <Row style={{ backgroundColor: colors.lavender, paddingVertical: 12, paddingHorizontal: 18 }}>
      <Icon name="bell" color={colors.purple} size={18} />
      <Label accessibilityLiveRegion="polite" style={{ flex: 1, fontWeight: "600" }}>{t("У вас новое сообщение", "Сізге жаңа хабар келді")}</Label>
      <Icon name="chevron-right" color={colors.purple} size={18} />
    </Row>
  </Pressable>;
}

function LinkedBooking({ item }: { item: CheckIn }) {
  const { t, role, go } = useApp();
  if (!item.booking_id || !item.booking_at) return null;
  const cancelled = item.booking_status === "cancelled";
  const title = cancelled ? t("Запись отменена", "Жазылу тоқтатылды")
    : item.booking_status === "completed" ? t("Приём завершён", "Қабылдау аяқталды")
    : item.booking_status === "no_show" ? t("Неявка", "Келмеді")
    : t("Запись в MyDoc", "MyDoc-тағы жазылу");
  return <View style={{ gap: 6 }}>
    <Badge tone={cancelled ? "grey" : "green"}>{title} · {when(item.booking_at)}</Badge>
    {role === "patient" && <Button icon="calendar" tone="secondary" label={t("Открыть запись", "Жазылуды ашу")}
      onPress={() => go({ name: "visit", id: item.booking_id! })} />}
  </View>;
}

export function DoctorCheckIn({ task }: { task: Task }) {
  const { t, go, post, refresh } = useApp();
  const [mode, setMode] = useState<"now" | "three" | "date">("three");
  const today = dayOffset(task.due_date, -task.days_left);
  const thirdDay = dayOffset(today, 3);
  const [day, setDay] = useState(thirdDay);
  const [at, setAt] = useState("09:00");
  const [text, setText] = useState(task.service_id
    ? t(`${task.patient_name}, удалось ли записаться на ${task.prescription.replace(/[.!?]+$/, "").toLowerCase()}?`,
        `${task.patient_name}, «${task.prescription}» қызметіне жазыла алдыңыз ба?`)
    : t(`${task.patient_name}, удалось ли выполнить назначение?`, `${task.patient_name}, тағайындауды орындай алдыңыз ба?`));
  const { run, busy, error, setError } = useAction();
  const item = task.check_in;
  if (item && !item.cancelled) return <Card>
    <Badge tone="purple">Angime · {item.case_id ? t("Отправлено", "Жіберілді") : t("Запланировано", "Жоспарланған")}</Badge>
    <Small>{when(item.scheduled_at)}</Small>
    <Label>{item.text}</Label>
    <LinkedBooking item={item} />
    {item.question && <>
      <Small>{t("Вопрос пациента", "Пациент сұрағы")}</Small>
      <Label style={{ fontWeight: "600" }}>{item.question}</Label>
    </>}
    {item.case_id && <Button icon="message-circle" label={t("Открыть диалог", "Диалогты ашу")}
      onPress={() => go({ name: "thread", id: item.case_id! })} />}
  </Card>;
  if (!task.is_current || !["active", "awaiting_result"].includes(task.status)) return null;
  const send = () => run(async () => {
    const body = mode === "now" ? { text } : { text, day: mode === "three" ? thirdDay : day, at };
    try {
      await post<Receipt>(`/doctor/tasks/${encodeURIComponent(task.id)}/check-in`, body);
      refresh();
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) {
        setError(t("Выберите будущую дату и время в пределах срока общения после визита.", "Қабылдаудан кейінгі байланыс мерзіміне сай алдағы күн мен уақытты таңдаңыз."));
      } else if (e instanceof ApiError && e.status === 403) {
        setError(t("Проверьте права и условия чата. Angime доступен в период бесплатного общения.", "Чат құқықтары мен шарттарын тексеріңіз. Angime тегін байланыс мерзімінде қолжетімді."));
      } else throw e;
    }
  });
  return <Card>
    <Row><Icon name="zap" color={colors.purple} /><Heading>{t("Поручить Angime", "Angime-ге тапсыру")}</Heading></Row>
    {item?.cancelled && <Small>{t("Отправка отменена. Проверьте условия чата.", "Жіберу тоқтатылды. Чат шарттарын тексеріңіз.")}</Small>}
    <Label>{t("Когда написать пациенту?", "Пациентке қашан жазу керек?")}</Label>
    <Group>
      <Choice label={t("Сейчас", "Қазір")} active={mode === "now"} onPress={() => setMode("now")} />
      <Choice label={t("Через 3 дня", "3 күннен кейін")} active={mode === "three"} onPress={() => setMode("three")} />
      <Choice label={t("Другая дата", "Басқа күн")} active={mode === "date"} onPress={() => setMode("date")} />
    </Group>
    {mode !== "now" && <>
      <Small>{t("Местное время филиала", "Филиалдың жергілікті уақыты")}</Small>
      <Row>
        {mode === "three" ? <Label style={{ flex: 1 }}>{date(thirdDay)}</Label>
          : <Field style={{ flex: 2 }} value={day} onChangeText={setDay} maxLength={10} placeholder={t("ГГГГ-ММ-ДД", "ЖЖЖЖ-АА-КК")} />}
        <Field style={{ flex: 1 }} value={at} onChangeText={setAt} maxLength={5} placeholder={t("ЧЧ:ММ", "СС:ММ")} />
      </Row>
    </>}
    <Label>{t("Что уточнить?", "Нені нақтылау керек?")}</Label>
    <Field multiline maxLength={4000} value={text} onChangeText={setText} placeholder={t("Текст сообщения Angime", "Angime хабарламасы")} />
    <Small>{t("Пациент получит сообщение в MyDoc. В уведомлении будет только «У вас новое сообщение».",
      "Пациент MyDoc-та хабар алады. Хабарландыруда тек «Сізге жаңа хабар келді» деп жазылады.")}</Small>
    <ErrorLine text={error} />
    <Button icon={mode === "now" ? "send" : "clock"} disabled={busy || !text.trim()}
      label={mode === "now" ? t("Отправить сейчас", "Қазір жіберу") : t("Запланировать", "Жоспарлау")} onPress={() => void send()} />
  </Card>;
}

export function ReplyToAngime({ c }: { c: Case }) {
  const { t, post, refresh } = useApp();
  const [text, setText] = useState("");
  const { run, busy, error } = useAction();
  const reply = () => run(async () => {
    await post<Receipt>(`/patient/cases/${encodeURIComponent(c.id)}/check-in`, { text: text.trim() });
    refresh();
  });
  return <Card>
    <Field multiline maxLength={4000} value={text} onChangeText={setText} placeholder={t("Ответить Angime", "Angime-ге жауап беру")} />
    <Small>{t("Укажите удобное время и напишите, что хотите уточнить у врача. Вопрос и запись вы подтвердите отдельно.",
      "Ыңғайлы уақыт пен дәрігерге сұрағыңызды жазыңыз. Сұрақ пен жазылуды бөлек растайсыз.")}</Small>
    <ErrorLine text={error} />
    <Button icon="zap" disabled={busy || !text.trim()} label={t("Ответить Angime", "Angime-ге жауап беру")} onPress={() => void reply()} />
  </Card>;
}

export function CheckInActions({ c, message }: { c: Case; message: Message }) {
  const { t, role, go, features, post, refresh } = useApp();
  const { run, busy, error } = useAction();
  const [all, setAll] = useState(false);
  const item = c.check_in;
  if (!item) return null;
  if (role === "doctor") return <LinkedBooking item={item} />;
  if (!item.reply) return null;
  const slots = item.slots ?? [];
  const filtered = slots.filter(s => !item.preference || (Number(s.start.slice(11, 13)) >= 12) === (item.preference === "afternoon"));
  const showAll = all || !filtered.length;
  const selection = showAll ? slots : filtered;
  const existing = message.existing_visit_ids ?? [];
  const link = (visitId: string) => run(async () => {
    await post<Receipt>(`/patient/cases/${encodeURIComponent(c.id)}/repeat-visits`, { sequence: message.sequence, visit_id: visitId });
    refresh();
  });
  return <>
    <Card style={{ alignSelf: "flex-end", maxWidth: "92%", padding: 14, backgroundColor: colors.soft, gap: 6 }}>
      <Small>{t("Только вы и Angime", "Тек сіз және Angime")}</Small>
      <Label>{item.reply}</Label>
    </Card>
    {item.booking_id ? <LinkedBooking item={item} />
      : item.service_id && c.prescription_current && c.status !== "resolved" && <Card>
        <Badge tone="purple">Angime · MyDoc</Badge>
        <Heading>{t("Свободное время", "Бос уақыт")}</Heading>
        {existing.map(v => <View key={v} style={{ gap: 6 }}>
          <Small>{t("Вы уже записаны на эту услугу.", "Бұл қызметке жазылып қойғансыз.")}</Small>
          <Button tone="secondary" label={t("Показать запись врачу", "Жазылуды дәрігерге көрсету")} disabled={busy} onPress={() => void link(v)} />
          <Button tone="quiet" label={t("Проверить запись", "Жазылуды тексеру")} onPress={() => go({ name: "visit", id: v })} />
        </View>)}
        {selection.length ? <>
          {item.preference && !showAll && <Small>{item.preference === "afternoon" ? t("После обеда", "Түстен кейін") : t("До обеда", "Түске дейін")}</Small>}
          {!filtered.length && <Small>{t("В это время свободных окон нет. Другие варианты", "Осы уақытта бос орындар жоқ. Басқа нұсқалар")}</Small>}
          {selection.slice(0, 6).map(slot => <Button key={slot.id} tone="secondary" icon="clock"
            label={when(slot.start) + " · " + money(slot.price, t)}
            onPress={() => go({ name: "confirm", slotId: slot.id, repeat: { caseId: c.id, sequence: message.sequence } })} />)}
          {!showAll && slots.length > filtered.length && <Button tone="quiet" label={t("Все варианты", "Барлық нұсқалар")} onPress={() => setAll(true)} />}
          <Small>{t("После подтверждения врач увидит запись у этого назначения.", "Растаған соң дәрігер жазылуды тағайындау жанынан көреді.")}</Small>
        </> : !existing.length && <Small>{t("Нет доступного времени. Уточните у администратора клиники.", "Бос уақыт жоқ. Емхана әкімшісінен нақтылаңыз.")}</Small>}
        {selection.length > 6 && features.includes("booking") && <Button tone="quiet" label={t("Другие даты", "Басқа күндер")}
          onPress={() => go({ name: "slots", serviceId: item.service_id!, repeat: { caseId: c.id, sequence: message.sequence } })} />}
        <ErrorLine text={error} />
      </Card>}
  </>;
}
