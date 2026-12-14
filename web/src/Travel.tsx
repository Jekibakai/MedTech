import * as platform from './platform'
import { useEffect, useState, type FormEvent } from "react";
import {
  BusFront,
  CalendarCheck2,
  ChevronRight,
  Clock3,
  Copy,
  HandHeart,
  MapPin,
  Route,
  ShieldCheck,
  Wallet,
} from "lucide-react";
import { money, useApp, useQuery } from "./core";

type Step = {
  slot_id: string;
  service_id: string;
  address: string;
  doctor: string | null;
  earliest: string;
  start: string;
  end: string;
  travel: number;
  registration: number;
  price: string | null;
  visit_id: string | null;
};
type Plan = {
  id: string;
  version: number;
  steps: Step[];
  total: string | null;
  travel_cost: number | null;
  at_stop: string;
  margin_minutes: number;
};
type Search = {
  plans: Plan[];
  issue?: {
    reason: string;
    margin_minutes?: number;
    at?: string;
    at_stop?: string;
  };
  fixed_count: number;
  estimated_at: string;
};
type Result = {
  status: "completed" | "pending" | "partial" | "changed";
  version: number;
  steps: { slot_id: string; visit_id: string | null }[];
};
const hh = (iso: string) => iso.slice(11, 16);
const stamp = (iso: string) =>
  iso.slice(8, 10) + "." + iso.slice(5, 7) + " · " + hh(iso);
const amount = (n: string | number | null, unknown: string) =>
  n === null ? unknown : money(Number(n));

function Trip() {
  const { t, run, api, busy, go } = useApp();
  const [search, setSearch] = useState<Search>();
  const [result, setResult] = useState<Result>();
  const [selected, setSelected] = useState(0);
  const [consent, setConsent] = useState(false);
  const [arrival, setArrival] = useState("08:20");
  const [departure, setDeparture] = useState("11:40");
  const [services, setServices] = useState(["arai-lab", "arai-therapist"]);
  const [returnMinutes, setReturnMinutes] = useState("35");
  const [reserve, setReserve] = useState("20");
  const plan = search?.plans[selected],
    issue = search?.issue;
  const unit = t("мин", "мин");
  const service = (id: string) =>
    id === "arai-lab"
      ? t("Анализ крови", "Қан талдауы")
      : t("Приём терапевта", "Терапевт қабылдауы");
  function preview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(platform.values(event.currentTarget));
    const input = {
      ...values,
      service_ids: services,
      travel_cost: values.travel_cost || null,
    };
    run(async () => {
      const response = await api<Search>("/patient/trips/preview", input);
      setResult(undefined);
      setSearch(response);
      setSelected(0);
      setConsent(false);
    });
  }
  const confirm = () =>
    plan &&
    run(async () => {
      const value = await api<Result>(
        "/patient/trips/" + plan.id + "/confirm",
        {
          allow_partial: true,
          expected_version: result?.version ?? plan.version,
        },
      );
      setResult(value);
    });
  return (
    <div className="grid">
      <form
        className="card stack"
        inert={busy || result?.status === "pending"}
        onSubmit={preview}
        onChange={() => {
          setSearch(undefined);
          setResult(undefined);
        }}
      >
        <h2 className="row">
          <BusFront />
          {t("За один приезд", "Бір сапарда")}
        </h2>
        <div className="fields">
          <label>
            {t("Город", "Қала")}
            <select name="city">
              <option>Петропавловск</option>
            </select>
          </label>
          <label>
            {t("День поездки", "Сапар күні")}
            <input required name="day" type="date" defaultValue="2026-12-22" />
          </label>
        </div>
        <div className="fields">
          <label>
            {t("Пункт прибытия", "Келу орны")}
            <input
              required
              name="origin"
              maxLength={80}
              defaultValue={t("Автовокзал", "Автовокзал")}
            />
          </label>
          <label>
            {t("Прибытие", "Келу уақыты")}
            <input
              required
              type="time"
              name="arrival"
              value={arrival}
              onChange={(e) => setArrival(e.target.value)}
            />
          </label>
        </div>
        <div className="fields">
          <label>
            {t("Обратный рейс от", "Қайту орны")}
            <input
              required
              name="destination"
              maxLength={80}
              defaultValue="Автовокзал"
            />
          </label>
          <label>
            {t("Отправление", "Жөнелу уақыты")}
            <input
              required
              type="time"
              name="departure"
              value={departure}
              onChange={(e) => setDeparture(e.target.value)}
            />
          </label>
        </div>
        {arrival >= departure && (
          <p role="alert">
            {t(
              "Выберите более позднее отправление",
              "Кейінірек жөнелетін уақытты таңдаңыз",
            )}
          </p>
        )}
        <div className="fields">
          <label>
            {t("Запас перед отъездом, мин", "Жолға дейінгі қор, мин")}
            <input
              required
              type="number"
              min={0}
              max={720}
              name="reserve"
              value={reserve}
              onChange={(e) => setReserve(e.target.value)}
            />
          </label>
          <label>
            {t("Сортировка", "Сұрыптау")}
            <select name="sort">
              <option value="time">{t("По времени", "Уақыт бойынша")}</option>
              <option value="price">{t("По цене", "Баға бойынша")}</option>
              <option value="changes">
                {t("По переездам", "Ауысу саны бойынша")}
              </option>
            </select>
          </label>
        </div>
        <h3>{t("Услуги", "Қызметтер")}</h3>
        {["arai-lab", "arai-therapist"].map((s) => (
          <label className="row" key={s}>
            <input
              type="checkbox"
              checked={services.includes(s)}
              onChange={(e) =>
                setServices(
                  e.target.checked
                    ? [...services, s]
                    : services.filter((v) => v !== s),
                )
              }
            />
            {service(s)}
          </label>
        ))}
        <details open>
          <summary>
            {t(
              "Дорога по городу · ручная оценка",
              "Қаладағы жол · қолмен бағалау",
            )}
          </summary>
          <div className="stack" style={{ marginTop: 12 }}>
            <div className="fields">
              <label>
                {t("Транспорт", "Көлік")}
                <select name="transport">
                  <option value="taxi">{t("Такси", "Такси")}</option>
                  <option value="bus">{t("Автобус", "Автобус")}</option>
                  <option value="car">{t("Автомобиль", "Автокөлік")}</option>
                  <option value="walk">{t("Пешком", "Жаяу")}</option>
                </select>
              </label>
              <label>
                {t("Расходы на дорогу, ₸", "Жол шығыны, ₸")}
                <input
                  name="travel_cost"
                  type="number"
                  min={0}
                  max={1000000}
                  placeholder={t("Необязательно", "Міндетті емес")}
                />
              </label>
            </div>
            <div className="fields">
              <label>
                {t("До клиники, мин", "Емханаға дейін, мин")}
                <input
                  required
                  type="number"
                  name="to_first"
                  min={0}
                  max={720}
                  defaultValue={25}
                />
              </label>
              <label>
                {t("Между филиалами, мин", "Филиалдар арасында, мин")}
                <input
                  required
                  type="number"
                  name="between"
                  min={0}
                  max={720}
                  defaultValue={30}
                />
              </label>
              <label>
                {t("До остановки, мин", "Аялдамаға дейін, мин")}
                <input
                  required
                  type="number"
                  name="to_stop"
                  min={0}
                  max={720}
                  value={returnMinutes}
                  onChange={(e) => setReturnMinutes(e.target.value)}
                />
              </label>
            </div>
          </div>
        </details>
        <button disabled={busy || !services.length || arrival >= departure}>
          {t("Рассчитать маршрут", "Бағытты есептеу")}
          <ChevronRight size={17} />
        </button>
      </form>
      <div className="stack" aria-live="polite">
        <section className="card stack">
          <h2 className="row">
            <Route />
            {t("Маршрут", "Бағыт")}
          </h2>
          {search && (
            <p className="small muted">
              {t("Оценка вручную", "Қолмен бағалау")} ·{" "}
              {stamp(search.estimated_at)} ·{" "}
              {t("Сохранённые визиты", "Сақталған қабылдаулар")}{" "}
              {search.fixed_count}
            </p>
          )}
          {!search && (
            <>
              <div className="notice">
                {t(
                  "Учтём действующие записи, регистрацию, дорогу между филиалами и запас до автобуса.",
                  "Жазылуды, тіркеуді, филиалдар арасындағы жолды және автобусқа дейінгі қорды ескереміз.",
                )}
              </div>
              <p className="muted">
                {t(
                  "В этом примере терапевту не нужен результат анализа в день поездки. Билеты покупаются отдельно.",
                  "Бұл мысалда терапевтке сапар күні талдау нәтижесі қажет емес. Билеттер бөлек сатып алынады.",
                )}
              </p>
            </>
          )}
          {issue && (
            <>
              {issue.margin_minutes != null ? (
                <>
                  <span className="badge red">
                    {t("Не хватает", "Жетпейді")}{" "}
                    {Math.abs(issue.margin_minutes)} {unit}
                  </span>
                  <p>
                    {issue.reason === "return"
                      ? t("На остановке в ", "Аялдамада ") +
                        issue.at_stop +
                        " · " +
                        t("рейс", "рейс") +
                        " " +
                        departure +
                        " · " +
                        t("запас", "қор") +
                        " " +
                        reserve +
                        " " +
                        unit
                      : t(
                          "Не успеваете к приёму в ",
                          "Қабылдауға үлгермейсіз ",
                        ) + issue.at}
                  </p>
                </>
              ) : (
                <p>
                  {issue.reason === "missing_travel"
                    ? t("Укажите длительность дороги", "Жол уақытын көрсетіңіз")
                    : issue.reason === "order"
                      ? t(
                          "Услуги нужно пройти в другом порядке",
                          "Қызметтерді басқа ретпен өту керек",
                        )
                      : issue.reason === "preparation"
                        ? t(
                            "Время не подходит по условиям подготовки",
                            "Уақыт дайындық шартына сай емес",
                          )
                        : t(
                            "Нет подходящих окон с учётом сроков и записей",
                            "Мерзім мен жазылуды ескергенде бос уақыт жоқ",
                          )}
                </p>
              )}
              <p className="notice">
                {t(
                  "Действующие записи не изменятся. Измените время, дату или список услуг.",
                  "Қазіргі жазылулар өзгермейді. Уақытты, күнді немесе қызметтерді өзгертіңіз.",
                )}
              </p>
              <button
                className="secondary"
                onClick={() => go("/patient/booking")}
              >
                {t("Заявка в клинику", "Емханаға өтінім")}
              </button>
            </>
          )}
          {plan && (
            <>
              {search!.plans.length > 1 && (
                <div className="row">
                  {search!.plans.map((p, i) => (
                    <button
                      key={p.id}
                      className={selected === i ? "" : "secondary"}
                      disabled={!!result || busy}
                      onClick={() => {
                        setSelected(i);
                        setConsent(false);
                      }}
                    >
                      {p.at_stop}
                    </button>
                  ))}
                </div>
              )}
              <div className="between">
                <strong>
                  {arrival} — {departure}
                </strong>
                <span className="badge green">
                  +{plan.margin_minutes} {unit}{" "}
                  {t("сверх запаса", "қордан тыс")}
                </span>
              </div>
              {plan.steps.map((s, i) => {
                const visit = result?.steps[i].visit_id ?? s.visit_id;
                return (
                  <div className="stack" key={s.slot_id}>
                    <div className="row small muted">
                      <Clock3 size={16} />
                      {s.travel} {unit} {t("в пути", "жолда")} ·{" "}
                      {s.registration} {unit} {t("регистрация", "тіркеу")}
                    </div>
                    <div className="item">
                      <div className="between">
                        <strong>
                          {hh(s.start)} — {hh(s.end)}
                        </strong>
                        {amount(
                          s.price,
                          t("Цена по запросу", "Бағаны сұраңыз"),
                        )}
                      </div>
                      <h3>{service(s.service_id)}</h3>
                      <p className="row small muted">
                        <MapPin size={15} />
                        {s.address}
                      </p>
                      <p className="small muted">
                        {t("Можно начать с", "Бастауға болады")} {s.earliest}{" "}
                        {s.doctor && s.service_id !== "arai-lab"
                          ? "· " + s.doctor
                          : ""}
                      </p>
                      {visit ? (
                        <span className="badge green">
                          {t("Запись", "Жазылу")} {visit}
                        </span>
                      ) : (
                        result && (
                          <span className="badge amber">
                            {t("Не подтверждено", "Расталмады")}
                          </span>
                        )
                      )}
                    </div>
                  </div>
                );
              })}
              <p>
                {returnMinutes} {unit} · {t("На остановке", "Аялдамада")}{" "}
                {plan.at_stop}
              </p>
              <div className="notice">
                <div className="between">
                  {t("Услуги", "Қызметтер")}
                  <strong>
                    {amount(
                      plan.total,
                      t("Уточнит клиника", "Емхана нақтылайды"),
                    )}
                  </strong>
                </div>
                <div className="between">
                  {t("Дорога", "Жол")}
                  <strong>
                    {amount(plan.travel_cost, t("Не указано", "Көрсетілмеген"))}
                  </strong>
                </div>
              </div>
              {!result && plan.total !== null && (
                <>
                  <label className="row">
                    <input
                      type="checkbox"
                      checked={consent}
                      onChange={(e) => setConsent(e.target.checked)}
                    />
                    {t(
                      "Разрешаю сохранить подтверждённые записи, если часть окон займут.",
                      "Кейбір уақыттар бос болмаса, сәтті жазылуларды сақтауға келісемін.",
                    )}
                  </label>
                  <button disabled={busy || !consent} onClick={confirm}>
                    {t("Подтвердить маршрут", "Бағытты растау")}
                  </button>
                </>
              )}
              {result?.status === "pending" && (
                <button disabled={busy} onClick={confirm}>
                  {t("Проверить статус", "Күйін тексеру")}
                </button>
              )}
              {result?.status === "completed" && (
                <>
                  <p className="row">
                    <CalendarCheck2 />
                    {t("Все записи подтверждены", "Барлық жазылу расталды")}
                  </p>
                  <button onClick={() => go("/patient/helpers")}>
                    {t("Попросить о помощи", "Көмек сұрау")}
                  </button>
                </>
              )}
              {(result?.status === "partial" ||
                result?.status === "changed") && (
                <p className="notice">
                  {t(
                    "Часть окон недоступна. Пересчитайте маршрут, записи сохранятся.",
                    "Кейбір уақыттар бос емес. Бағытты қайта есептеңіз, жазылулар сақталады.",
                  )}
                </p>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}

type Ride = {
  time: string;
  address: string;
  meeting: string;
  departure?: string;
  meet?: boolean;
};
type Invoice = { amount: string; status: string; payee: string; due: string };
type Grant = {
  id: string;
  version: number;
  expires_at: string;
  status: string;
  visit_id?: string;
  invoice_id?: string;
  history: { at: string; action: string; departure?: string }[];
};
type Permissions = {
  now: string;
  adult: boolean;
  visits: Record<string, Ride>;
  bills: Record<string, Invoice>;
  grants: Grant[];
};
type Access = {
  id: string;
  owner: string;
  version: number;
  expires_at: string;
  ride?: Ride;
  invoice?: Invoice;
};

function PermissionsForm() {
  const { t, api, run, busy } = useApp();
  const { data, reload } = useQuery<Permissions>("/patient/grants");
  const [ride, setRide] = useState(false);
  const [pay, setPay] = useState(false);
  const [link, setLink] = useState<{ id: string; code: string }>();
  const [copied, setCopied] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [expires, setExpires] = useState("2026-12-24T18:00");
  const events: Record<string, string> = {
    invited: t("Приглашение создано", "Шақыру жасалды"),
    active: t("Приглашение принято", "Шақыру қабылданды"),
    expired: t("Срок истёк", "Мерзім аяқталды"),
    declined: t("Помощник отказался", "Көмекші бас тартты"),
    revoked: t("Доступ отозван", "Рұқсат қайтарылды"),
    depart: t("Предложен выезд", "Жолға шығу ұсынылды"),
    meet: t("Встреча подтверждена", "Кездесу расталды"),
    checkout: t("Открыта форма оплаты", "Төлем нысаны ашылды"),
    pay: t("Счёт оплачен в демо", "Демо шот төленді"),
    status: t("Проверен платёж", "Төлем тексерілді"),
  };
  if (!data) return null;
  const visits = Object.entries(data.visits);
  const bills = Object.entries(data.bills).filter(
    ([, b]) => b.status === "pending",
  );
  const invalid = expires <= data.now.slice(0, 16);
  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(platform.values(form));
    const pw = form.elements.namedItem("password") as HTMLInputElement;
    pw.value = "";
    run(async () => {
      const response = await api<{ id: string; code: string }>(
        "/patient/grants",
        {
          ...values,
          recipient: "helper",
          expires_at: expires + ":00+05:00",
          consent: confirmed,
        },
      );
      setLink(response);
      setCopied(false);
      setRide(false);
      setPay(false);
      setConfirmed(false);
    });
  }
  return (
    <div className="grid">
      <section className="card stack">
        <h2 className="row">
          <HandHeart />
          {t("Помощь близкого", "Жақын адамның көмегі")}
        </h2>
        {!data.adult ? (
          <p className="notice">
            {t(
              "Выдать доступ можно после подтверждения совершеннолетия в клинике.",
              "Рұқсат беру үшін емханада кәмелетке толғаныңызды растаңыз.",
            )}
          </p>
        ) : (
          <form className="stack" onSubmit={create}>
            <label>
              {t("Подтверждённый получатель", "Расталған алушы")}
              <select>
                <option>
                  {t("Помощник · демо", "Көмекші · демо")} (helper)
                </option>
              </select>
            </label>
            <div className="item stack">
              <label className="row">
                <input
                  type="checkbox"
                  disabled={!visits.length}
                  checked={ride}
                  onChange={(e) => {
                    setRide(e.target.checked);
                    setConfirmed(false);
                  }}
                />
                <MapPin size={18} />
                {t("Координация поездки", "Сапарды үйлестіру")}
              </label>
              {!visits.length && (
                <p className="muted small">
                  {t("Нет предстоящих визитов", "Алдағы қабылдаулар жоқ")}
                </p>
              )}
              {ride && (
                <>
                  <label>
                    {t("Визит", "Қабылдау")}
                    <select
                      required
                      name="visit_id"
                      onChange={() => setConfirmed(false)}
                    >
                      {visits.map(([id, b]) => (
                        <option key={id} value={id}>
                          {stamp(b.time)} · {b.address}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t("Точка встречи", "Кездесу орны")}
                    <input
                      name="meeting"
                      maxLength={100}
                      placeholder={t(
                        "Например, у входа",
                        "Мысалы, кіреберісте",
                      )}
                    />
                  </label>
                </>
              )}
            </div>
            <div className="item stack">
              <label className="row">
                <input
                  type="checkbox"
                  disabled={!bills.length}
                  checked={pay}
                  onChange={(e) => {
                    setPay(e.target.checked);
                    setConfirmed(false);
                  }}
                />
                <Wallet size={18} />
                {t("Оплата счёта · демо", "Шот төлеу · демо")}
              </label>
              {!bills.length && (
                <p className="muted small">
                  {t("Нет неоплаченных счетов", "Төленбеген шоттар жоқ")}
                </p>
              )}
              {pay && (
                <label>
                  {t("Счёт", "Шот")}
                  <select
                    required
                    name="invoice_id"
                    onChange={() => setConfirmed(false)}
                  >
                    {bills.map(([id, b]) => (
                      <option key={id} value={id}>
                        {money(Number(b.amount))} · {stamp(b.due)} · {id}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
            <label>
              {t(
                "До какого времени разрешить доступ",
                "Рұқсаттың аяқталу уақыты",
              )}
              <input
                required
                type="datetime-local"
                min={data.now.slice(0, 16)}
                value={expires}
                onChange={(e) => {
                  setExpires(e.target.value);
                  setConfirmed(false);
                }}
              />
            </label>
            {invalid && (
              <span role="alert">
                {t(
                  "Выберите будущую дату и время",
                  "Болашақ күн мен уақытты таңдаңыз",
                )}
              </span>
            )}
            {(ride || pay) && (
              <>
                <div className="notice stack">
                  <h3>
                    {t(
                      "Какие данные увидит помощник",
                      "Көмекші қандай деректерді көреді",
                    )}
                  </h3>
                  {ride && (
                    <p>
                      {t(
                        "Дата, время, адрес и точка встречи.",
                        "Күні, уақыты, мекенжайы мен кездесу орны.",
                      )}
                    </p>
                  )}
                  {pay && (
                    <p>
                      {t(
                        "Получатель, сумма, валюта, срок и статус счёта.",
                        "Алушы, сома, валюта, мерзім және шот күйі.",
                      )}
                    </p>
                  )}
                  <p className="small">
                    {t(
                      "Адрес или платёж могут указать на вид услуги. Карта и история закрыты. Отзыв доступа не отменяет платёж.",
                      "Мекенжай не төлем қызмет түрін білдіруі мүмкін. Карта мен тарих жабық. Рұқсатты қайтару төлемді тоқтатпайды.",
                    )}
                  </p>
                </div>
                <label>
                  {t("Подтвердите пароль MyDoc", "MyDoc құпиясөзін растаңыз")}
                  <input
                    required
                    name="password"
                    type="password"
                    autoComplete="current-password"
                  />
                </label>
                <label className="row">
                  <input
                    required
                    type="checkbox"
                    checked={confirmed}
                    onChange={(e) => setConfirmed(e.target.checked)}
                  />
                  {t(
                    "Разрешаю доступ к выбранным данным",
                    "Таңдалған деректерге рұқсат беремін",
                  )}
                </label>
              </>
            )}
            <button disabled={!confirmed || busy || invalid}>
              {t("Создать приглашение", "Шақыру жасау")}
            </button>
          </form>
        )}
      </section>
      <section className="card stack">
        <div className="between">
          <h2>{t("Доступ и журнал", "Рұқсат пен журнал")}</h2>
          <button className="link" onClick={() => reload()}>
            {t("Обновить", "Жаңарту")}
          </button>
        </div>
        {!data.grants.length && (
          <p className="notice">
            {t(
              "Пока нет приглашений. Для каждой поездки и счёта выберите права отдельно.",
              "Шақырулар әзірге жоқ. Әр сапар мен шотқа рұқсатты бөлек таңдаңыз.",
            )}
          </p>
        )}
        {[...data.grants].reverse().map((g) => {
          const url = platform.origin + "/helper#" + link?.code;
          return (
            <article className="item stack" key={g.id}>
              <h3>
                {[
                  g.visit_id && t("Поездка", "Сапар"),
                  g.invoice_id && t("Счёт", "Шот"),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </h3>
              {g.visit_id && data.visits[g.visit_id] && (
                <p>
                  {stamp(data.visits[g.visit_id].time)} ·{" "}
                  {data.visits[g.visit_id].address}
                </p>
              )}
              {g.invoice_id && data.bills[g.invoice_id] && (
                <p>{money(Number(data.bills[g.invoice_id].amount))}</p>
              )}
              <div className="between">
                <span className="badge">{events[g.status]}</span>
                <span className="muted small">
                  {t("Срок", "Мерзім")} · {stamp(g.expires_at)}
                </span>
              </div>
              {g.id === link?.id && g.status === "invited" && (
                <>
                  <label>
                    {t("Одноразовая ссылка", "Бір реттік сілтеме")}
                    <input
                      readOnly
                      value={url}
                      onFocus={(e) => e.target.select()}
                    />
                  </label>
                  <button
                    className="secondary"
                    onClick={async () => {
                      try {
                        await platform.share(url);
                        setCopied(true);
                      } catch {
                        setCopied(false);
                      }
                    }}
                  >
                    <Copy size={16} />
                    {!platform.clipboard ? t("Поделиться ссылкой", "Сілтемені бөлісу") : copied
                      ? t("Скопировано", "Көшірілді")
                      : t("Скопировать ссылку", "Сілтемені көшіру")}
                  </button>
                  <p className="small muted">
                    {t(
                      "Сохраните ссылку сейчас. Она предназначена только для выбранного получателя.",
                      "Сілтемені қазір сақтаңыз. Ол тек таңдалған алушыға арналған.",
                    )}
                  </p>
                </>
              )}
              <details>
                <summary>
                  {t("Действия", "Әрекеттер")} · {g.history.length}
                </summary>
                {g.history.map((e, i) => (
                  <p className="small" key={i}>
                    {stamp(e.at)} · {events[e.action]} {e.departure}
                  </p>
                ))}
              </details>
              {["active", "invited"].includes(g.status) && (
                <button
                  disabled={busy}
                  className="danger"
                  onClick={() =>
                    run(async () => {
                      await api("/patient/grants/" + g.id + "/revoke", {
                        expected_version: g.version,
                      });
                    })
                  }
                >
                  {t("Отозвать доступ", "Рұқсатты қайтару")}
                </button>
              )}
            </article>
          );
        })}
      </section>
    </div>
  );
}

function AccessCard({ grant: g }: { grant: Access }) {
  const { t, run, api, busy } = useApp();
  const [depart, setDepart] = useState(g.ride?.departure || "08:20");
  const [checkout, setCheckout] = useState<number>();
  function act(action: string) {
    run(
      async () => {
        const response = await api<{ version: number }>(
          "/helper/grants/" + g.id + "/actions",
          {
            action,
            expected_version: g.version,
            departure: action === "depart" ? depart : undefined,
          },
        );
        setCheckout(action === "checkout" ? response.version : undefined);
      },
      t("Статус обновлён", "Күй жаңартылды"),
    );
  }
  return (
    <article className="card stack">
      <div className="between">
        <h2>{g.owner}</h2>
        <span className="badge">
          {t("Доступ до", "Рұқсат мерзімі")} {stamp(g.expires_at)}
        </span>
      </div>
      {g.ride && (
        <>
          <h3 className="row">
            <MapPin size={18} />
            {t("Встреча", "Кездесу")} · {stamp(g.ride.time)}
          </h3>
          <p>
            {g.ride.address} · {g.ride.meeting}
          </p>
          <label>
            {t("Предложить время выезда", "Жолға шығу уақытын ұсыну")}
            <input
              type="time"
              value={depart}
              onChange={(e) => setDepart(e.target.value)}
            />
          </label>
          <div className="row">
            <button
              disabled={busy || !depart || depart >= hh(g.ride.time)}
              onClick={() => act("depart")}
            >
              {t("Предложить", "Ұсыну")}
            </button>
            <button
              className="secondary"
              disabled={busy || g.ride.meet}
              onClick={() => act("meet")}
            >
              {g.ride.meet
                ? t("Встреча подтверждена", "Кездесу расталды")
                : t("Встречу", "Қарсы аламын")}
            </button>
          </div>
        </>
      )}
      {g.invoice && (
        <>
          <h3 className="row">
            <Wallet size={18} />
            {g.invoice.payee} · {money(Number(g.invoice.amount))}
          </h3>
          <p>
            {t("Срок", "Мерзім")} {stamp(g.invoice.due)} ·{" "}
            {g.invoice.status === "paid"
              ? t("Оплачено", "Төленді")
              : t("Ожидает оплаты", "Төлем күтілуде")}
          </p>
          <p className="notice small">
            {t(
              "Демо. Деньги не списываются. Для реальной оплаты обратитесь в клинику.",
              "Демо. Ақша алынбайды. Нақты төлем үшін емханаға хабарласыңыз.",
            )}
          </p>
          {g.invoice.status === "pending" &&
            (checkout === g.version ? (
              <button disabled={busy} onClick={() => act("pay")}>
                {t("Оплатить в демо", "Демода төлеу")} ·{" "}
                {money(Number(g.invoice.amount))}
              </button>
            ) : (
              <button disabled={busy} onClick={() => act("checkout")}>
                {t("Перейти к оплате", "Төлемге өту")}
              </button>
            ))}
          <button
            className="secondary"
            disabled={busy}
            onClick={() => act("status")}
          >
            {t("Проверить платёж", "Төлемді тексеру")}
          </button>
        </>
      )}
      <button className="danger" disabled={busy} onClick={() => act("decline")}>
        {t("Отказаться от доступа", "Рұқсаттан бас тарту")}
      </button>
    </article>
  );
}

function Helper() {
  const { t, api, run, busy, invite } = useApp();
  const { data, reload } = useQuery<{ grants: Access[] }>("/helper/grants");
  const [code, setCode] = useState(invite || "");
  useEffect(() => {
    const refresh = () => {
      if (platform.active()) reload();
    };
    const timer = setInterval(refresh, 7000);
    const subscription = platform.focus(refresh);
    return () => {
      clearInterval(timer);
      subscription.remove();
    };
  }, [reload]);
  const value = code.trim().split("#").at(-1) || "";
  return (
    <div className="grid">
      <div className="stack">
        {data?.grants.map((grant) => (
          <AccessCard key={grant.id} grant={grant} />
        ))}
        {data && !data.grants.length && (
          <section className="card stack">
            <h2>{t("Нет действующих разрешений", "Белсенді рұқсат жоқ")}</h2>
            <p>
              {t(
                "Введите одноразовую ссылку владельца. Для продления доступа попросите новое приглашение.",
                "Иесінің бір реттік сілтемесін енгізіңіз. Рұқсат мерзімін ұзарту үшін жаңа шақыру сұраңыз.",
              )}
            </p>
          </section>
        )}
      </div>
      <section className="card stack">
        <h2 className="row">
          <ShieldCheck />
          {t("Приглашение", "Шақыру")}
        </h2>
        <label>
          {t("Одноразовая ссылка или код", "Бір реттік сілтеме не код")}
          <input
            value={code}
            autoComplete="off"
            onChange={(e) => setCode(e.target.value)}
          />
        </label>
        <button
          disabled={busy || !/^[a-f0-9]{64}$/.test(value)}
          onClick={() =>
            run(async () => {
              await api("/helper/grants/claim", { code: value });
              setCode("");
            })
          }
        >
          {t("Принять приглашение", "Шақыруды қабылдау")}
        </button>
        <p className="small muted">
          {t(
            "Доступны только выбранные владельцем поездка или счёт. Медкарта и история остаются закрытыми.",
            "Тек иесі таңдаған сапар не шот қолжетімді. Медициналық карта мен тарих жабық.",
          )}
        </p>
      </section>
    </div>
  );
}
export default function Travel() {
  const { path } = useApp();
  if (path === "/helper") return <Helper />;
  if (path === "/patient/helpers") return <PermissionsForm />;
  return <Trip />;
}
