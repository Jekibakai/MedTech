import React, { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { ApiError, newKey } from "../api";
import { useApp } from "../context";
import { date, dayOffset, money } from "../format";
import { Badge, Button, Card, Choice, ErrorLine, Field, Group, Heading, Hint, Label, Row, Small, State, Title, colors } from "../ui";
import { Check, Divider, Line, Note, clock, explain, isDate, isTime, useFetch, type Models } from "./common";

type Service = Models["Service"];
type Query = Models["PlanQuery"];
type Search = Models["PlanSearch"];
type Plan = Models["VisitPlan"];
type Step = Models["PlanStep"];
type Outcome = Models["PlanOutcome"];
type Duplicates = Models["DuplicateResult"];
type Warning = Models["VisitWarning"];

export default function Stage4() {
  const { t, role, features } = useApp();
  if (role !== "patient" || !features.includes("booking")) return <>
    <Title>{t("За один приезд", "Бір сапарда")}</Title>
    <Card><Note text={t("Планирование доступно пациенту в филиале с онлайн-записью.", "Жоспарлау онлайн-жазылуы бар филиалда пациентке қолжетімді.")} /></Card>
  </>;
  return <Planner />;
}

function Planner() {
  const { t, today, branch, post } = useApp();
  const services = useFetch<Service[]>("/patient/services");
  const [chosen, setChosen] = useState<string[]>([]);
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(dayOffset(today, 13));
  const [budget,setBudget]=useState("");
  const [gap,setGap]=useState("");
  const [morning, setMorning] = useState(true);
  const [latest, setLatest] = useState("");
  const [preferred, setPreferred] = useState("");
  const [priority, setPriority] = useState<Query["priority"]>("duration");
  const [result, setResult] = useState<Search>();
  const [plan, setPlan] = useState<Plan>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const lastQuery = useRef<Query | undefined>(undefined);

  function toggle(id: string) {
    setChosen(old => old.includes(id) ? old.filter(x => x !== id) : old.length >= 5 ? old : [...old, id]);
    setResult(undefined);
  }
  function build(): Query | string {
    if (chosen.length < 2 || chosen.length > 5) return t("Выберите от 2 до 5 разных услуг.", "2-ден 5-ке дейін әртүрлі қызмет таңдаңыз.");
    if (!isDate(from) || !isDate(to) || from > to) return t("Укажите период ГГГГ-ММ-ДД, начало не позже конца.", "Кезеңді ЖЖЖЖ-АА-КК түрінде енгізіңіз, басы соңынан кеш емес.");
    if (to > dayOffset(from, 30)) return t("Период — не больше 31 дня.", "Кезең — 31 күннен аспайды.");
    if ((latest && !isTime(latest)) || (preferred && !isTime(preferred))) return t("Время — в формате ЧЧ:ММ, например 11:00.", "Уақыт — СС:ММ түрінде, мысалы 11:00.");
    if (Number(gap)>1440 || Number(budget)>100000000) return t("Проверьте лимит суммы и перерыва.", "Сома мен үзіліс шегін тексеріңіз.");
    return { max_total:budget ? Number(budget):null,max_break:gap ? Number(gap):null, service_ids: chosen, date_from: from, date_to: to, morning_only: morning, latest_end: latest || null, preferred_end: preferred || null, priority };
  }
  async function search(query = build(), note = "") {
    if (typeof query === "string") { setError(query); return; }
    if (busy) return;
    setBusy(true); setError(""); setNotice(note); setPlan(undefined);
    try {
      lastQuery.current = query;
      setResult(await post<Search>("/patient/planner/search", query));
    } catch (err) {
      setError(explain(err, t));
    } finally { setBusy(false); }
  }
  const names = new Map((services.value ?? []).map(s => [s.id, s.name]));

  if (plan) return <Review key={plan.plan_id} plan={plan} back={() => setPlan(undefined)}
    research={(note) => void search(lastQuery.current ?? build(), note)} choose={setPlan} />;

  return <>
    <Title>{t("За один приезд", "Бір сапарда")}</Title>
    <Small>{t("Несколько процедур в один день в филиале «" + branch + "». Запись создаётся только после вашего подтверждения.", "«" + branch + "» филиалында бір күнде бірнеше емшара. Жазылу тек сіздің растауыңыздан кейін жасалады.")}</Small>
    <Card>
      <Heading>{t("Услуги", "Қызметтер")}</Heading>
      <Small>{t("Выберите от 2 до 5", "2-ден 5-ке дейін таңдаңыз")} · {t("выбрано ", "таңдалды ") + chosen.length}</Small>
      {services.value ? services.value.length === 0 ? <Small>{t("Услуг нет.", "Қызметтер жоқ.")}</Small> :
        <Group>{services.value.map(s => <Choice key={s.id} active={chosen.includes(s.id)} onPress={() => toggle(s.id)}
          label={s.name + " · " + money(s.price, t)} />)}</Group> : <State error={services.error} />}
    </Card>
    <Card>
      <Heading>{t("Когда", "Қашан")}</Heading>
      <Row>
        <View style={{ flex: 1, gap: 6 }}><Label>{t("С даты", "Бастап")}</Label><Field value={from} onChangeText={v => { setFrom(v); setResult(undefined); }} maxLength={10} placeholder={today} /></View>
        <View style={{ flex: 1, gap: 6 }}><Label>{t("По дату", "Дейін")}</Label><Field value={to} onChangeText={v => { setTo(v); setResult(undefined); }} maxLength={10} placeholder={today} /></View>
      </Row>
      <Check label={t("Только утром (обязательно)", "Тек таңертең (міндетті)")} value={morning} onChange={v=>{setMorning(v);setResult(undefined)}} />
      <Row>
        <View style={{ flex: 1, gap: 6 }}><Label>{t("Закончить не позже", "Кешіктірмей аяқтау")}</Label><Field value={latest} onChangeText={v=>{setLatest(v);setResult(undefined)}} placeholder="11:00" maxLength={5} keyboardType="numbers-and-punctuation" /></View>
        <View style={{ flex: 1, gap: 6 }}><Label>{t("Желательно до", "Жақсысы дейін")}</Label><Field value={preferred} onChangeText={v=>{setPreferred(v);setResult(undefined)}} placeholder="10:30" maxLength={5} keyboardType="numbers-and-punctuation" /></View>
      </Row>
      <Small>{t("«Не позже» — обязательное условие, «желательно» — предпочтение.", "«Кешіктірмей» — міндетті шарт, «жақсысы» — қалау.")}</Small>
      <Label>{t("Максимальная стоимость всей поездки, ₸", "Барлық қызметтің ең жоғары құны, ₸")}</Label>
      <Field value={budget} keyboardType="numeric" maxLength={9} placeholder={t("Без ограничения", "Шектеусіз")} onChangeText={v=>{setBudget(v.replace(/\D/g,""));setResult(undefined)}} />
      <Label>{t("Максимальный перерыв, мин", "Ең ұзақ үзіліс, мин")}</Label>
      <Field value={gap} keyboardType="numeric" maxLength={4} placeholder={t("Без ограничения", "Шектеусіз")} onChangeText={v=>{setGap(v.replace(/\D/g,""));setResult(undefined)}} />
      <Label>{t("Что важнее", "Не маңызды")}</Label>
      <Group>
        <Choice label={t("Меньше времени", "Аз уақыт")} active={priority === "duration"} onPress={() => setPriority("duration")} />
        <Choice label={t("Дешевле", "Арзанырақ")} active={priority === "price"} onPress={() => setPriority("price")} />
      </Group>
      <ErrorLine text={error} />
      <Button icon="search" label={busy ? t("Ищем…", "Іздеуде…") : t("Подобрать маршрут", "Бағыт таңдау")} disabled={busy} onPress={() => void search()} />
    </Card>
    <Note tone="warn" text={notice} />
    {result && <>
      <Small>{t(`Утро в филиале: ${result.morning_start.slice(0, 5)}–${result.morning_end.slice(0, 5)} (${result.timezone})`, `Филиалдағы таң: ${result.morning_start.slice(0, 5)}–${result.morning_end.slice(0, 5)} (${result.timezone})`)}</Small>
      {result.plans.length === 0 ? <Card>
        <Heading style={{ fontSize: 17 }}>{t("Подходящего маршрута нет", "Қолайлы бағыт жоқ")}</Heading>
        <Small>{t("Попробуйте другие даты, уберите ограничение по утру или времени окончания.", "Басқа күндерді таңдаңыз немесе таң не аяқталу уақыты шектеуін алып тастаңыз.")}</Small>
      </Card> : result.plans.map((p, i) => <PlanCard key={p.plan_id} plan={p} index={i} names={names} onChoose={() => setPlan(p)} />)}
    </>}
  </>;
}

function PlanCard({ plan, index, onChoose, names }: { plan: Plan; index: number; onChoose?: () => void; names?: Map<string, string> }) {
  const { t } = useApp();
  return <Card>
    <Row style={{ justifyContent: "space-between" }}>
      <Heading style={{ fontSize: 17 }}>{t("Вариант ", "Нұсқа ") + (index + 1)} · {plan.steps[0] ? date(plan.steps[0].start) : ""}</Heading>
      {plan.meets_preference ? <Badge>{t("Как вы хотели", "Қалағаныңыздай")}</Badge> : <Badge tone="amber">{t("Позже желаемого", "Қалағаннан кеш")}</Badge>}
    </Row>
    <Timetable plan={plan} names={names} />
    {onChoose && <Button label={t("Выбрать этот вариант", "Осы нұсқаны таңдау")} onPress={onChoose} />}
  </Card>;
}

function Timetable({ plan, names }: { plan: Plan; names?: Map<string, string> }) {
  const { t } = useApp();
  return <View style={{ gap: 8 }}>
    {plan.steps.map(step => <View key={step.slot_id} style={{ gap: 6 }}>
      {step.break_minutes > 0 && <Row style={{ paddingLeft: 4 }}>
        <Small>{t(`Перерыв ${step.break_minutes} мин`, `Үзіліс ${step.break_minutes} мин`)}{step.transfer_minutes > 0 ? t(` · переход ${step.transfer_minutes} мин`, ` · өту ${step.transfer_minutes} мин`) : ""}</Small>
      </Row>}
      <Row style={{ alignItems: "flex-start" }}>
        <View style={{ width: 92 }}><Label style={{ fontWeight: "700" }}>{clock(step.start)}–{clock(step.end)}</Label></View>
        <View style={{ flex: 1, gap: 2 }}>
          <Label style={{ fontWeight: "600" }}>{step.service || names?.get(step.service_id) || step.service_id}</Label>
          <Small>{[step.room && t("Кабинет: ", "Кабинет: ") + step.room, step.doctor].filter(Boolean).join(" · ")}</Small>
          {step.visit_id ? <Badge tone="purple">{t("Уже есть запись", "Жазылу бар")}</Badge> : <Badge tone="grey">{t("Новая запись", "Жаңа жазылу")}</Badge>}
        </View>
        <Label style={{ fontWeight: "600" }}>{step.price == null ? "—" : money(step.price, t)}</Label>
      </Row>
    </View>)}
    <Divider />
    <Line left={t(`Весь маршрут: ${plan.duration_minutes} мин`, `Бүкіл бағыт: ${plan.duration_minutes} мин`)} right={plan.total_price == null ? t("Итог уточняется", "Қорытынды нақтыланады") : money(plan.total_price, t)} strong />
    <Line left={t("Новые услуги", "Жаңа қызметтер")} right={plan.new_price == null ? t("Цену уточните", "Бағаны нақтылаңыз") : money(plan.new_price, t)} />
    <Small>{t("Стоимость маршрута — не сумма к оплате. Итог к оплате считает клиника.", "Бағыт құны — төлем сомасы емес. Төлемді емхана есептейді.")}</Small>
  </View>;
}

type Checked = { step: Step; result: Duplicates };

function Review({ plan, back, research, choose }: { plan: Plan; back: () => void; research: (note: string) => void; choose: (p: Plan) => void }) {
  const { t, post, raw, features, openIn } = useApp();
  const fresh = plan.steps.filter(s => !s.visit_id);
  const reused = plan.steps.filter(s => s.visit_id);
  const wide = features.includes("compare_visits");
  const [cross, setCross] = useState(false);
  const [checks, setChecks] = useState<Checked[]>();
  const [checking, setChecking] = useState(false);
  const [keepBoth, setKeepBoth] = useState(false);
  const [same, setSame] = useState(false);
  const [partial, setPartial] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [outcome, setOutcome] = useState<Outcome>();
  const [unknown, setUnknown] = useState(false);
  const keys = useRef(new Map<string, string>());

  async function check(wider = cross) {
    if (checking) return;
    setChecking(true); setError(""); setKeepBoth(false);
    try {
      const list: Checked[] = [];
      for (const step of fresh) list.push({ step, result: await post<Duplicates>("/patient/planner/check", { slot_id: step.slot_id, cross_clinic: wider }) });
      setChecks(list);
    } catch (err) { setError(explain(err, t)); }
    finally { setChecking(false); }
  }
  // Проверка похожих записей сразу при открытии варианта.
  useEffect(() => { void check(false); }, []);

  const warnings = (checks ?? []).flatMap(c => c.result.warnings.map(w => ({ step: c.step, w })));
  const limited = (checks ?? []).some(c => c.result.scope === "clinic");
  const ready = !!checks && (warnings.length === 0 || keepBoth) && (reused.length === 0 || same) && (!plan.partial_possible || partial);
  const body = { plan_id: plan.plan_id, reuse_visit_ids: reused.map(s => s.visit_id as string), allow_partial: plan.partial_possible && partial };
  const fingerprint = JSON.stringify(body);

  async function status(key: string): Promise<Outcome | null> {
    try {
      const response = await raw("/patient/planner/status", { headers: { "Idempotency-Key": key } });
      return await response.json() as Outcome;
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) return null;
      throw err;
    }
  }
  async function confirm() {
    if (busy || !ready) return;
    setBusy(true); setError(""); setUnknown(false);
    const key = keys.current.get(fingerprint) ?? newKey();
    keys.current.set(fingerprint, key);
    try {
      const result = await post<Outcome>("/patient/planner/confirm", body, key);
      if (result.status !== "pending") keys.current.delete(fingerprint);
      setOutcome(result);
    } catch (err) {
      if (err instanceof ApiError && err.uncertain) {
        // Итог неизвестен — сначала спрашиваем МИС по тому же ключу.
        try {
          const known = await status(key);
          if (known) { setOutcome(known); if (known.status !== "pending") keys.current.delete(fingerprint); }
          else { setUnknown(true); setError(explain(err, t, true)); }
        } catch (again) { setUnknown(true); setError(explain(again, t, true)); }
      } else {
        keys.current.delete(fingerprint);
        if (err instanceof ApiError && err.status === 409) research(t("Время успели занять. Мы обновили варианты — выберите снова.", "Уақыт бос емес болып қалды. Нұсқаларды жаңарттық — қайта таңдаңыз."));
        else setError(explain(err, t, true));
      }
    } finally { setBusy(false); }
  }
  async function recheck() {
    const key = keys.current.get(fingerprint);
    if (!key || busy) return;
    setBusy(true); setError("");
    try {
      const known = await status(key);
      if (known) { setOutcome(known); if (known.status !== "pending") keys.current.delete(fingerprint); }
      else setError(t("МИС ещё не получила запрос. Нажмите «Записаться» ещё раз — дубля не будет.", "МАЖ сұрауды әлі алмады. «Жазылу» батырмасын қайта басыңыз — қайталанбайды."));
    } catch (err) { setError(explain(err, t)); }
    finally { setBusy(false); }
  }

  if (outcome) return <OutcomeView plan={plan} outcome={outcome} back={back} research={research} choose={choose}
    recheck={() => void recheck()} busy={busy} error={error} />;

  return <>
    <Button tone="quiet" icon="arrow-left" label={t("Вернуться к вариантам", "Нұсқаларға оралу")} onPress={back} />
    <Title>{t("Проверьте перед записью", "Жазылар алдында тексеріңіз")}</Title>
    <Card><Timetable plan={plan} /></Card>
    <Card>
      <Heading style={{ fontSize: 17 }}>{t("Что произойдёт", "Не болады")}</Heading>
      {reused.map(s => <Line key={s.slot_id} left={clock(s.start) + " " + s.service} right={t("сохраним запись", "жазылу сақталады")} />)}
      {fresh.map(s => <Line key={s.slot_id} left={clock(s.start) + " " + s.service} right={t("новая запись", "жаңа жазылу")} />)}
      <Line left={t("Новых записей", "Жаңа жазылулар")} right={String(fresh.length) + " · " + (plan.new_price == null ? t("цену уточните", "бағаны нақтылаңыз") : money(plan.new_price, t))} strong />
      {reused.length > 0 && <Check value={same} onChange={setSame}
        label={t("Подтверждаю: имеющаяся запись — та же услуга, её время оставить как есть", "Растаймын: бар жазылу — сол қызмет, уақыты өзгермейді")} />}
      {plan.partial_possible && <>
        <Note tone="warn" text={t("Записи создаются по одной. Если одна не пройдёт, остальные сохранятся — мы покажем итог и подберём замену.", "Жазылулар бір-бірден жасалады. Біреуі өтпесе, қалғандары сақталады — қорытындыны көрсетіп, балама ұсынамыз.")} />
        <Check value={partial} onChange={setPartial} label={t("Согласен(на) на частичную запись", "Ішінара жазылуға келісемін")} />
      </>}
    </Card>
    <Card>
      <Heading style={{ fontSize: 17 }}>{t("Похожие записи", "Ұқсас жазылулар")}</Heading>
      {wide && <Check value={cross} disabled={checking} onChange={v => { setCross(v); void check(v); }}
        label={t("Проверить и в других моих клиниках", "Басқа емханаларымда да тексеру")} />}
      {!checks ? <Small>{checking ? t("Проверяем…", "Тексерілуде…") : ""}</Small> : warnings.length === 0 ?
        <Note tone="ok" text={limited ? t("В этой клинике похожих записей нет. Другие клиники не проверялись.", "Бұл емханада ұқсас жазылу жоқ. Басқа емханалар тексерілмеді.") : t("Похожих записей в доступных вам клиниках нет.", "Қолжетімді емханаларда ұқсас жазылу жоқ.")} /> : <>
          {warnings.map(({ step, w }) => <WarningRow key={step.slot_id + w.visit_id} step={step} w={w} open={() => openIn(w.clinic_id, w.branch_id, { name: "visit", id: w.visit_id })} />)}
          {limited && <Small>{t("Проверена только текущая клиника.", "Тек ағымдағы емхана тексерілді.")}</Small>}
          <Group>
            <Button tone={keepBoth ? "primary" : "secondary"} icon={keepBoth ? "check" : undefined} label={t("Оставить обе и продолжить", "Екеуін қалдырып жалғастыру")} onPress={() => setKeepBoth(true)} />
            <Button tone="quiet" label={t("Вернуться", "Оралу")} onPress={back} />
          </Group>
        </>}
    </Card>
    <ErrorLine text={error} />
    {unknown && <Button tone="secondary" icon="refresh-cw" label={t("Проверить статус записи", "Жазылу күйін тексеру")} disabled={busy} onPress={() => void recheck()} />}
    <Button icon="check-circle" disabled={!ready || busy}
      label={busy ? t("Записываем…", "Жазылуда…") : fresh.length ? t(`Записаться (${fresh.length})`, `Жазылу (${fresh.length})`) : t("Подтвердить маршрут", "Бағытты растау")}
      onPress={() => void confirm()} />
    {!ready && checks && <Small>{t("Отметьте подтверждения выше, чтобы продолжить.", "Жалғастыру үшін жоғарыдағы растауларды белгілеңіз.")}</Small>}
  </>;
}

function WarningRow({ step, w, open }: { step: Step; w: Warning; open: () => void }) {
  const { t } = useApp();
  const kind = w.match === "order" || w.match === "code" ? t("Такая же услуга уже записана", "Осындай қызметке жазылу бар")
    : w.match === "name" ? t("Похожее название — сверьте услугу", "Атауы ұқсас — қызметті тексеріңіз") : null;
  return <View style={{ gap: 6, padding: 12, borderRadius: 14, backgroundColor: colors.amberSoft }}>
    <Label style={{ fontWeight: "700" }}>{t("Для ", "Үшін: ") + clock(step.start) + " " + step.service}</Label>
    <Small style={{ color: colors.ink }}>{w.clinic} · {w.branch} · {date(w.start)} {clock(w.start)} · {w.service}</Small>
    {kind && <Note tone="warn" text={kind} />}
    {w.overlap && <Note tone="warn" text={t("Пересекается по времени", "Уақыты сәйкес келеді")} />}
    <Button tone="secondary" icon="eye" label={t("Посмотреть запись", "Жазылуды көру")} onPress={open} />
    <Small>{t("Просмотр не отменяет визит.", "Көру қабылдауды болдырмайды.")}</Small>
  </View>;
}

function OutcomeView({ plan, outcome, back, research, choose, recheck, busy, error }: {
  plan: Plan; outcome: Outcome; back: () => void; research: (note: string) => void; choose: (p: Plan) => void; recheck: () => void; busy: boolean; error: string;
}) {
  const { t } = useApp();
  const bySlot = new Map(plan.steps.map(s => [s.slot_id, s]));
  const remaining = outcome.remaining_slot_ids.map(id => bySlot.get(id)).filter(Boolean) as Step[];
  const created = outcome.created_visit_ids.length;
  const kept = outcome.visit_ids.length - created;
  return <>
    <Title>{t("Итог записи", "Жазылу қорытындысы")}</Title>
    {outcome.status === "completed" && <Card>
      <Note tone="ok" text={t(`Готово. Новых записей: ${created}, сохранено: ${Math.max(kept, 0)}.`, `Дайын. Жаңа жазылулар: ${created}, сақталды: ${Math.max(kept, 0)}.`)} />
      <Timetable plan={plan} />
      <Hint>{t("Записи видны в разделе визитов. Напоминание придёт без медицинских подробностей.", "Жазылулар қабылдаулар бөлімінде. Еске салу медициналық мәліметсіз келеді.")}</Hint>
      <Button label={t("Готово", "Дайын")} onPress={back} />
    </Card>}
    {outcome.status === "partial" && <Card>
      <Note tone="warn" text={t(`Записали частично: новых записей ${created}. Созданные записи сохранены.`, `Ішінара жазылды: жаңа жазылулар ${created}. Жасалғандары сақталды.`)} />
      <Label style={{ fontWeight: "700" }}>{t("Не удалось записать", "Жазылу мүмкін болмады")}</Label>
      {remaining.length ? remaining.map(s => <Line key={s.slot_id} left={clock(s.start) + " " + s.service} />) : <Small>{outcome.remaining_slot_ids.length + t(" услуг", " қызмет")}</Small>}
      <Button icon="search" label={t("Подобрать замену", "Балама іздеу")} onPress={() => research(t("Часть маршрута уже записана. Подберите время для оставшихся услуг.", "Бағыттың бір бөлігі жазылды. Қалған қызметтерге уақыт таңдаңыз."))} />
    </Card>}
    {outcome.status === "changed" && <>
      <Card>
        <Note tone="warn" text={t("Вариант изменился: время или цена уже другие. Ничего не записано — выберите заново.", "Нұсқа өзгерді: уақыт не баға басқа. Ештеңе жазылмады — қайта таңдаңыз.")} />
        {outcome.alternatives?.length ? null : <Button icon="search" label={t("Искать снова", "Қайта іздеу")} onPress={() => research("")} />}
      </Card>
      {outcome.alternatives?.map((p, i) => <PlanCard key={p.plan_id} plan={p} index={i} onChoose={() => choose(p)} />)}
    </>}
    {outcome.status === "pending" && <Card>
      <Note text={t("МИС ещё обрабатывает запись. Проверьте статус через минуту — повторной записи не будет.", "МАЖ жазылуды өңдеп жатыр. Бір минуттан кейін күйін тексеріңіз — қайта жазылу болмайды.")} />
      <ErrorLine text={error} />
      <Button icon="refresh-cw" label={busy ? t("Проверяем…", "Тексерілуде…") : t("Проверить статус", "Күйін тексеру")} disabled={busy} onPress={recheck} />
    </Card>}
  </>;
}
