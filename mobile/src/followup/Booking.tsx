import { router } from 'expo-router';
import React, { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { DuplicateCheck, useDuplicateCheck } from "../patient/DuplicateCheck";
import { sameTerms } from "../patient/extra/guards";
import { scopeOf } from "../patient/data";
import { ApiError, newKey } from "./api";
import { feedback, useAction, useApp, useLoad } from "./context";
import { date, dayOffset, money, when } from "./format";
import type { components } from "../api/schema";
import type { Chat, Doctor, Preview, Receipt, Repeat, Service, Slot, Visit } from "./types";
import { Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Hint, Label, ListLink, Row, Small, State, Title, colors } from "./ui";

type ChatMessage = components["schemas"]["ChatMessage"];
type Offer = components["schemas"]["Offer"];
type VisitPlan = components["schemas"]["VisitPlan"];
const id = (value: string) => encodeURIComponent(value);

function RepeatBanner({ repeat, reschedule }: { repeat?: Repeat; reschedule?: string }) {
  const { t } = useApp();
  if (reschedule) return <Hint>{t("Перенос записи: выберите новое время той же услуги в филиале визита.", "Жазылуды ауыстыру: қабылдау филиалында сол қызметтің жаңа уақытын таңдаңыз.")}</Hint>;
  if (repeat) return <Hint>{t("Повторный приём по предложению врача. Запись создаётся только после вашего подтверждения.", "Дәрігер ұсынған қайта қабылдау. Жазылу тек сіз растағаннан кейін жасалады.")}</Hint>;
  return null;
}

/* ───────────── Slots ───────────── */

export function Slots({ serviceId, repeat, reschedule }: { serviceId?: string; repeat?: Repeat; reschedule?: string }) {
  const { t, today, features, go, openIn, branchId } = useApp();
  const [query, setQuery] = useState("");
  const [service, setService] = useState<string | undefined>(serviceId);
  const [doctor, setDoctor] = useState<string>();
  const [day, setDay] = useState<string>();
  const enabled = features.includes("booking");
  const services = useLoad<Service[]>(enabled ? "/patient/services" + (query.trim() ? "?q=" + id(query.trim()) : "") : undefined);
  const doctors = useLoad<Doctor[]>(enabled && service ? `/patient/doctors?service_id=${id(service)}` : undefined);
  const dates = useLoad<string[]>(enabled && service && doctor
    ? `/patient/dates?service_id=${id(service)}&doctor_id=${id(doctor)}&date_from=${today}&date_to=${dayOffset(today, 30)}` : undefined);
  const slots = useLoad<Slot[]>(enabled && service && doctor && day
    ? `/patient/slots?service_id=${id(service)}&doctor_id=${id(doctor)}&date=${day}` : undefined);
  useEffect(() => { if (doctors.value?.length === 1 && !doctor) setDoctor(doctors.value[0].id) }, [doctors.value, doctor]);
  useEffect(() => { if (dates.value?.length && !day) setDay(dates.value[0]) }, [dates.value, day]);
  if (!enabled) return <State empty={t("Онлайн-запись недоступна в этом филиале.", "Бұл филиалда онлайн жазылу қолжетімсіз.")} />;
  const chosen = services.value?.find(s => s.id === service);
  const visible = (slots.value ?? []).filter(s => !reschedule || s.branch_id === branchId);
  const pick = (slot: Slot) => {
    const next = { name: "confirm" as const, slotId: slot.id, repeat, reschedule };
    if (slot.branch_id === branchId) go(next); else openIn(slot.clinic_id, slot.branch_id, next);
  };
  return <>
    <Title>{reschedule ? t("Перенос записи", "Жазылуды ауыстыру") : t("Запись на приём", "Қабылдауға жазылу")}</Title>
    <RepeatBanner repeat={repeat} reschedule={reschedule} />
    {!service ? <>
      <Field placeholder={t("Поиск услуги", "Қызметті іздеу")} value={query} onChangeText={setQuery} />
      {!services.value ? <State error={services.error} /> : !services.value.length
        ? <State empty={t("Услуги не найдены.", "Қызметтер табылмады.")} />
        : <Card>{services.value.map(s => <ListLink key={s.id} icon="activity" label={s.name}
          sub={`${s.duration_minutes} ${t("мин", "мин")} · ${money(s.price, t)}`} onPress={() => setService(s.id)} />)}</Card>}
    </> : <>
      <Card>
        <Small>{t("Услуга", "Қызмет")}</Small>
        <Heading style={{ fontSize: 17 }}>{chosen?.name ?? t("Выбранная услуга", "Таңдалған қызмет")}</Heading>
        {chosen && <Small>{chosen.duration_minutes} {t("мин", "мин")} · {money(chosen.price, t)}</Small>}
        {!serviceId && <Button tone="quiet" label={t("Другая услуга", "Басқа қызмет")} onPress={() => { setService(undefined); setDoctor(undefined); setDay(undefined) }} />}
      </Card>
      <Heading>{t("Врач", "Дәрігер")}</Heading>
      {!doctors.value ? <State error={doctors.error} /> : !doctors.value.length
        ? <State empty={t("Нет врачей для этой услуги. Уточните у администратора.", "Бұл қызметке дәрігер жоқ. Әкімшіден нақтылаңыз.")} />
        : <Group>{doctors.value.map(d => <Choice key={d.id} label={d.name} active={doctor === d.id} onPress={() => { setDoctor(d.id); setDay(undefined) }} />)}</Group>}
      {doctor && <>
        <Heading>{t("Дата", "Күні")}</Heading>
        {!dates.value ? <State error={dates.error} /> : !dates.value.length
          ? <State empty={t("В ближайшие 30 дней свободных дат нет.", "Жақын 30 күнде бос күн жоқ.")} />
          : <Group>{dates.value.map(d => <Choice key={d} label={date(d)} active={day === d} onPress={() => setDay(d)} />)}</Group>}
      </>}
      {day && <>
        <Heading>{t("Время", "Уақыт")}</Heading>
        {!slots.value ? <State error={slots.error} /> : !visible.length
          ? <State empty={t("На эту дату свободного времени нет.", "Бұл күнге бос уақыт жоқ.")} />
          : <Group>{visible.map(s => <Choice key={s.id} label={s.start.slice(11, 16) + (s.branch_id !== branchId ? " · " + t("другой филиал", "басқа филиал") : "")} onPress={() => pick(s)} />)}</Group>}
      </>}
    </>}
  </>;
}

/* ───────────── Confirm ───────────── */

export function Confirm({ slotId, repeat, reschedule }: { slotId: string; repeat?: Repeat; reschedule?: string }) {
  const { t, get, post, go, revision, refresh, features, clinicId, branchId, back } = useApp();
  const [preview, setPreview] = useState<Preview>();
  const [loadError, setLoadError] = useState("");
  const [alternatives, setAlternatives] = useState<Slot[]>();
  const [visit, setVisit] = useState<Visit>();
  const [linked, setLinked] = useState<Receipt>();
  const [linkError, setLinkError] = useState("");
  const [uncertain,setUncertain]=useState(false);
  const check = useDuplicateCheck(scopeOf({role:"patient",clinicId,branchId}),slotId,features.includes("compare_visits"),!!preview && !visit && !uncertain,reschedule);
  const rescheduleKey = useRef(newKey());
  const { run, busy, error, setError } = useAction();
  const linking = useAction();
  useEffect(() => {
    // After confirmation this slot is occupied by our own visit.
    if (visit) return;
    let valid = true;
    get<Preview>(`/patient/slots/${id(slotId)}`).then(v => { if (valid) { setPreview(v); setLoadError("") } }).catch(e => {
      if (!valid) return;
      if (e instanceof ApiError && e.status === 409) { setAlternatives(e.alternatives ?? []); setLoadError(t("Это время уже занято.", "Бұл уақыт бос емес.")) }
      else setLoadError(feedback(e, t));
    });
    return () => { valid = false };
  }, [slotId, get, revision, t, visit]);
  const link = (target: Visit) => linking.run(async () => {
    if (!repeat) return;
    setLinkError("");
    try {
      setLinked(await post<Receipt>(`/patient/cases/${id(repeat.caseId)}/repeat-visits`, { sequence: repeat.sequence, visit_id: target.id }));
    } catch (e) { setLinkError(feedback(e, t, true)); throw e }
  });
  const confirm = () => run(async () => {
    let submitted = uncertain;
    try {
      if (!uncertain) {
        const refreshed=await get<Preview>(`/patient/slots/${id(slotId)}`);
        if (!preview || !sameTerms(preview, refreshed) || refreshed.slot.id !== slotId ||
            refreshed.slot.clinic_id !== clinicId || refreshed.slot.branch_id !== branchId) {
          setPreview(refreshed);
          setError(t("Условия изменились. Проверьте ещё раз.","Шарттар өзгерді. Қайта тексеріңіз."));
          return;
        }
      }
      // Booking: the client keeps one key per slot and checks /patient/bookings/status after a lost answer.
      // Reschedule: the key lives until the outcome is known, MyDoc checks it before applying again.
      submitted = true;
      const result = reschedule
        ? await post<Visit>(`/patient/visits/${id(reschedule)}/reschedule`, { slot_id: slotId }, rescheduleKey.current)
        : await post<Visit>("/patient/bookings/confirm", { slot_id: slotId });
      rescheduleKey.current = newKey();
      setVisit(result);
      refresh();
      if (repeat) void link(result);
    } catch (e) {
      setUncertain(submitted && e instanceof ApiError && e.uncertain);
      if (e instanceof ApiError && e.status === 409) {
        setAlternatives(e.alternatives ?? []);
        setError(t("Это время уже заняли. Выберите другое.", "Бұл уақытты біреу алып қойды. Басқасын таңдаңыз."));
        return;
      }
      throw e;
    }
  });
  const others = alternatives && <Card>
    <Heading style={{ fontSize: 17 }}>{t("Другое свободное время", "Басқа бос уақыт")}</Heading>
    {alternatives.length ? <Group>{alternatives.map(s => <Choice key={s.id} label={when(s.start)}
      onPress={() => go({ name: "confirm", slotId: s.id, repeat, reschedule })} />)}</Group>
      : <Small>{t("Свободных вариантов нет. Обратитесь в регистратуру.", "Бос нұсқа жоқ. Тіркеу бөліміне хабарласыңыз.")}</Small>}
    <Button tone="quiet" label={t("Выбрать другую дату", "Басқа күн таңдау")} onPress={() => go({ name: "slots", serviceId: preview?.slot.service_id, repeat, reschedule })} />
  </Card>;
  if (visit) return <>
    <Title>{reschedule ? t("Запись перенесена", "Жазылу ауыстырылды") : t("Вы записаны", "Сіз жазылдыңыз")}</Title>
    <Card>
      <Badge tone="green">{t("Подтверждено в МИС", "МАЖ-де расталды")}</Badge>
      <Heading style={{ fontSize: 17 }}>{visit.service}</Heading>
      <Label>{when(visit.slot.start)} · {visit.doctor}</Label>
      <Small>{visit.clinic} · {visit.branch} · {visit.address}</Small>
      <Small>{money(visit.slot.price, t)}</Small>
    </Card>
    {repeat && (linked ? <Card><Label>{t("Запись связана с предложением врача.", "Жазылу дәрігер ұсынысымен байланыстырылды.")}</Label></Card>
      : linking.busy ? <State /> : linkError ? <Card>
        <ErrorLine text={linkError} />
        <Button tone="secondary" label={t("Связать с предложением врача", "Дәрігер ұсынысымен байланыстыру")} onPress={() => void link(visit)} />
      </Card> : null)}
    {features.includes("visits") && <Button tone="secondary" icon="calendar" label={t("Открыть запись", "Жазылуды ашу")} onPress={() => go({ name: "visit", id: visit.id })} />}
    {repeat && features.includes("messages") && <Button tone="quiet" icon="message-circle" label={t("Вернуться в диалог", "Диалогқа оралу")} onPress={() => go({ name: "thread", id: repeat.caseId })} />}
  </>;
  if (!preview) return <>{loadError ? <Card><ErrorLine text={loadError} /></Card> : <State />}{others}</>;
  return <>
    <Title>{t("Проверьте запись", "Жазылуды тексеріңіз")}</Title>
    <RepeatBanner repeat={repeat} reschedule={reschedule} />
    <Card>
      <Heading style={{ fontSize: 17 }}>{preview.service}</Heading>
      <Label>{when(preview.slot.start)} · {preview.slot.duration_minutes} {t("мин", "мин")}</Label>
      <Label>{preview.doctor}</Label>
      <Small>{preview.clinic} · {preview.branch}</Small>
      <Small>{preview.address}</Small>
      <Row style={{ justifyContent: "space-between" }}><Small>{t("Стоимость", "Құны")}</Small><Label style={{ fontWeight: "700" }}>{money(preview.slot.price, t)}</Label></Row>
    </Card>
    <ErrorLine text={error} />
    {!alternatives && !uncertain && <DuplicateCheck check={check} moving={!!reschedule} dismiss={back} move={id=>go({name:"confirm",slotId,repeat,reschedule:id})} />}
    {!alternatives && <Button icon="check" disabled={busy || (!uncertain && !check.ready)}
      label={busy ? t("Проверяем запись…", "Жазылу тексерілуде…") : reschedule ? t("Перенести на это время", "Осы уақытқа ауыстыру") : t("Подтвердить запись", "Жазылуды растау")}
      onPress={() => void confirm()} />}
    <Small>{t("Перед подтверждением МИС ещё раз проверит, что время свободно.", "Растау алдында МАЖ уақыттың бос екенін тағы тексереді.")}</Small>
    {others}
  </>;
}

/* ───────────── Angime ───────────── */

function OfferCard({ offer }: { offer: Offer }) {
  const { t, openIn } = useApp();
  return <Card style={{ backgroundColor: colors.bg, gap: 6 }}>
    <Label style={{ fontWeight: "700" }}>{offer.service}</Label>
    <Small>{offer.doctor} · {offer.specialty}</Small>
    <Small>{offer.clinic}{offer.branch ? " · " + offer.branch : ""}{offer.address ? " · " + offer.address : ""}</Small>
    <Row style={{ justifyContent: "space-between" }}>
      <Label>{date(offer.date)} · {offer.time.slice(0, 5)}</Label>
      <Label style={{ fontWeight: "700" }}>{money(offer.price, t)}</Label>
    </Row>
    <Button tone="secondary" label={t("Проверить и записаться", "Тексеріп жазылу")} onPress={() => openIn(offer.clinic_id, offer.branch_id, { name: "confirm", slotId: offer.slot_id })} />
  </Card>;
}

function PlanCard({ plan }: { plan: VisitPlan }) {
  const { t } = useApp();
  return <Card style={{ backgroundColor: colors.bg, gap: 6 }}>
    {plan.steps.map(s => <View key={s.slot_id}>
      <Label style={{ fontWeight: "600" }}>{s.start.slice(11, 16)}–{s.end.slice(11, 16)} · {s.service}</Label>
      <Small>{s.doctor}{s.room ? " · " + s.room : ""} · {money(s.price, t)}</Small>
    </View>)}
    <Small>{t("Всего", "Барлығы")}: {plan.duration_minutes} {t("мин", "мин")} · {money(plan.total_price, t)}</Small>
  </Card>;
}

export function Angime() {
  const { t, kk, post, get, go, features } = useApp();
  const [history, setHistory] = useState<ChatMessage[]>([]);
  const [text, setText] = useState("");
  const [reply, setReply] = useState<Chat>();
  const { run, busy, error } = useAction();
  const staffSeen = useRef(0);
  const [staffMode, setStaffMode] = useState<string | null>(null);
  // Опрашиваем, пока диалог открыт: режим «С проверкой» или «Ручной» включает администратор в панели.
  const waiting = history.length > 0;
  // Ответы администратора из панели Angime приходят сюда же, пока диалог у сотрудника.
  useEffect(() => {
    if (!waiting || !features.includes("chat")) return;
    let alive = true;
    const poll = async () => {
      try {
        const inbox = await get<components["schemas"]["StaffMessages"]>("/chat/inbox");
        if (!alive) return;
        setStaffMode(inbox.mode);
        const fresh = inbox.messages.slice(staffSeen.current);
        if (fresh.length) {
          staffSeen.current = inbox.messages.length;
          setHistory(old => [...old, ...fresh.map(m => ({ sender_type: "admin" as const, text: m.text }))]);
        }
      } catch { /* следующая попытка через интервал */ }
    };
    void poll();
    const timer = setInterval(() => void poll(), 8000);
    return () => { alive = false; clearInterval(timer); };
  }, [waiting]);
  if (!features.includes("chat")) return <State empty={t("Angime недоступен в этом филиале.", "Бұл филиалда Angime қолжетімсіз.")} />;
  const send = () => run(async () => {
    const message = text.trim();
    if (!message) return;
    const messages: ChatMessage[] = [...history, { sender_type: "patient", text: message }];
    const answer = await post<Chat>("/chat", { language: kk ? "kk" : "ru", messages });
    setHistory([...messages, { sender_type: "ai", text: answer.reply }]);
    setReply(answer);
    setText("");
  }, false);
  const plans = reply?.planner?.plans ?? [];
  return <>
    <Title>Angime</Title>
    {features.includes("voice_angime") && <Button icon="mic" tone="secondary" label={t("Позвонить в клинику","Емханаға қоңырау шалу")} onPress={()=>router.push('/patient/voice')}/>}
    <Hint>{t("Помощник подбирает время записи по данным клиники. Медицинских советов не даёт.", "Көмекші емхана деректері бойынша жазылу уақытын таңдайды. Медициналық кеңес бермейді.")}</Hint>
    {!history.length && <Card><Label>{t("Напишите, к какому врачу или на какую услугу хотите записаться и когда удобно.",
      "Қай дәрігерге немесе қызметке және қашан жазылғыңыз келетінін жазыңыз.")}</Label></Card>}
    {history.map((m, i) => <View key={i} style={{ alignItems: m.sender_type === "patient" ? "flex-end" : "flex-start" }}>
      <Card style={{ maxWidth: "92%", padding: 14, gap: 4, backgroundColor: m.sender_type === "patient" ? colors.soft : colors.lavender }}>
        <Small style={{ fontWeight: "600" }}>{m.sender_type === "patient" ? t("Вы", "Сіз") : m.sender_type === "admin" ? t("Администратор клиники", "Емхана әкімшісі") : "Angime"}</Small>
        <Label>{m.text}</Label>
      </Card>
    </View>)}
    {reply?.offers.length ? <>
      <Heading>{t("Варианты записи", "Жазылу нұсқалары")}</Heading>
      {reply.offers.map(o => <OfferCard key={o.slot_id} offer={o} />)}
    </> : null}
    {plans.length > 0 && <>
      <Heading>{t("За один приезд", "Бір сапарда")}</Heading>
      {plans.slice(0, 3).map(p => <PlanCard key={p.plan_id} plan={p} />)}
      {features.includes("visits") && <Button tone="secondary" icon="layers" label={t("Выбрать и подтвердить план", "Жоспарды таңдап растау")} onPress={() => go({ name: "stage4" })} />}
    </>}
    {reply?.planner?.reason ? <Small>{reply.planner.reason}</Small> : null}
    {staffMode === "review" || staffMode === "manual" ? <Small>{t("Диалог ведёт администратор клиники — ответ появится здесь.", "Диалогты емхана әкімшісі жүргізеді — жауап осында шығады.")}</Small> : null}
    {reply?.handoff_reason ? <Card><Label>{t("Этот вопрос лучше решить с администратором клиники.", "Бұл сұрақты емхана әкімшісімен шешкен дұрыс.")}</Label></Card> : null}
    <ErrorLine text={error} />
    {error ? <Button tone="secondary" icon="calendar" label={t("Открыть расписание", "Кестені ашу")} onPress={() => go({ name: "slots" })} /> : null}
    <Field multiline maxLength={2000} value={text} onChangeText={setText} placeholder={t("Сообщение для Angime", "Angime-ге хабар")} />
    <Button icon="send" disabled={busy || !text.trim()} label={busy ? t("Angime думает…", "Angime ойлануда…") : t("Отправить", "Жіберу")} onPress={() => void send()} />
    <Small>{t("Запись создаётся только после вашего подтверждения на следующем шаге.", "Жазылу тек келесі қадамда сіз растағаннан кейін жасалады.")}</Small>
  </>;
}
