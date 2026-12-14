import { useEffect, useState } from 'react';
import { CalendarDays, Send, ChartNoAxesCombined } from 'lucide-react';
import { money, useApp, useQuery } from './core';
import { values, active } from './platform';

type Color = 'red' | 'yellow' | 'green';
type Visit = {
  id: string;
  time: string;
  doctor: string;
  service: string;
  patient: string;
  risk: number;
  color: Color;
  reasons: string[];
  status: string;
  can_send: boolean;
  price: number;
  expected_loss: number;
  slots: string[];
};
type Board = {
  day: string;
  expected_loss: number;
  at_risk: number;
  visits: Visit[];
  history: { red: number | null; green: number | null };
  delivery: 'demo' | 'whatsapp' | 'disabled';
};
type Report = {
  confirmed: number;
  moved: number;
  cancelled: number;
  refilled: number;
  forecast: number;
  actual: number;
  saved: number;
};
type Settings = Record<'prepaid' | 'confirmed' | 'recent_change' | 'off_hours' | 'yellow' | 'red', number>;
const root = '/clinic/radar';
const dateText = (iso: string) => iso.split('-').reverse().join('.');
const percent = (n: number | null) => (n === null ? '—' : String(n).replace('.', ',') + ' %');
const validDate = (day: string) =>
  /^\d{4}-\d\d-\d\d$/.test(day) &&
  Number.isFinite(Date.parse(day)) &&
  new Date(day).toISOString().slice(0, 10) === day;
const before = (date: string, days: number) =>
  new Date(Date.parse(date) - days * 86400000).toISOString().slice(0, 10);

function EffectReport({ today }: { today: string }) {
  const { t } = useApp();
  const [from, start] = useState(before(today, 29)),
    [to, end] = useState(today);
  const [period, apply] = useState({ from, to });
  const { data, loading } = useQuery<Report>(root + '/report?from=' + period.from + '&to=' + period.to);
  const valid = validDate(from) && validDate(to) && from <= to && before(to, 90) <= from;
  const items = data
    ? [
        [t('Подтверждено', 'Расталды'), data.confirmed],
        [t('Перенесено', 'Ауыстырылды'), data.moved],
        [t('Отменено заранее', 'Алдын ала жойылды'), data.cancelled],
        [t('Занято из листа ожидания', 'Күту тізімінен алынды'), data.refilled],
        [t('Неявки · прогноз / факт', 'Келмеу · болжам / нақты'), data.forecast + ' / ' + data.actual],
        [t('Сохранено, оценка', 'Сақталған сома, бағалау'), money(data.saved)],
      ]
    : [];
  return (
    <section className="card stack">
      <h2>{t('Результаты подтверждений', 'Растау нәтижелері')}</h2>
      <div className="fields">
        <label>
          {t('С', 'Басталуы')}
          <input type="date" value={from} onChange={(e) => start(e.target.value)} />
        </label>
        <label>
          {t('По', 'Аяқталуы')}
          <input type="date" value={to} onChange={(e) => end(e.target.value)} />
        </label>
        <button disabled={!valid || loading} onClick={() => apply({ from, to })}>
          {t('Показать', 'Көрсету')}
        </button>
      </div>
      {!valid && (
        <small>
          {t('Проверьте даты. Интервал до 90 дней.', 'Күндерді тексеріңіз. Аралығы 90 күнге дейін.')}
        </small>
      )}
      <small>
        {dateText(period.from)} – {dateText(period.to)}
      </small>
      <div className="fields">
        {items.map(([label, value]) => (
          <div key={label}>
            <div className="small muted">{label}</div>
            <div className="metric">{value}</div>
          </div>
        ))}
      </div>
      <p className="small muted">
        {t(
          'Оценка учитывает риск и стоимость подтверждённых и перенесённых визитов, а также окна, занятые из листа ожидания.',
          'Бағалауға расталған және ауыстырылған қабылдаулардың қаупі мен құны, сондай-ақ күту тізімінен алынған уақыттар кіреді.',
        )}
      </p>
    </section>
  );
}

function Preferences() {
  const { api, t, run, busy } = useApp();
  const { data } = useQuery<Settings>(root + '/settings');
  const fields: [keyof Settings, string, number, number][] = [
    ['prepaid', t('Предоплата', 'Алдын ала төлем'), 0.01, 1],
    ['confirmed', t('Подтверждение', 'Растау'), 0.01, 1],
    ['recent_change', t('Изменение за 30 дней', '30 күндегі өзгеріс'), 1, 5],
    ['off_hours', t('До 9 или после 19', '9-ға дейін не 19-дан кейін'), 1, 5],
    ['yellow', t('Средний риск от, %', 'Орташа қауіп, % бастап'), 1, 99],
    ['red', t('Высокий риск от, %', 'Жоғары қауіп, % бастап'), 1, 99],
  ];
  return data ? (
    <form
      key={JSON.stringify(data)}
      className="card stack"
      inert={busy}
      onSubmit={(e) => {
        e.preventDefault();
        const form = values(e.currentTarget);
        const body = Object.fromEntries(
          fields.map(([key]) => [key, Number(String(form.get(key)).replace(',', '.'))]),
        );
        void run(() => api(root + '/settings', body), t('Настройки сохранены', 'Баптаулар сақталды'));
      }}
    >
      <h2>{t('Множители и пороги филиала', 'Бөлімше көбейткіштері мен шектері')}</h2>
      <div className="fields">
        {fields.map(([key, label, min, max]) => (
          <label key={key}>
            {label}
            <input
              type="number"
              required
              min={min}
              max={max}
              step={max === 99 ? 1 : 0.01}
              name={key}
              defaultValue={data[key]}
            />
          </label>
        ))}
      </div>
      <small>
        {t(
          'Порог высокого риска должен быть выше среднего.',
          'Жоғары қауіп шегі орташа шектен жоғары болуы керек.',
        )}
      </small>
      <button>{t('Сохранить настройки', 'Баптауларды сақтау')}</button>
    </form>
  ) : null;
}

function DemoReply({ visit, day }: { visit: Visit; day: string }) {
  const { api, run, t, busy } = useApp();
  const actions =
    visit.status === 'select'
      ? visit.slots
      : [t('Приду', 'Келемін'), t('Перенести', 'Ауыстыру'), t('Отменить', 'Бас тарту')];
  return (
    <div className="row radar-reply">
      <strong className="small">
        {visit.status === 'select'
          ? t('Новое время', 'Жаңа уақыт')
          : t('Демо · ответ пациента', 'Демо · пациент жауабы')}
      </strong>
      {actions.map((label, i) => (
        <button
          key={i}
          className="secondary"
          disabled={busy}
          onClick={() =>
            run(
              () => api(root + '/demo-reply?day=' + day, { visit_id: visit.id, answer: String(i + 1) }),
              t('Ответ обработан', 'Жауап өңделді'),
            )
          }
        >
          {i + 1}. {label}
        </button>
      ))}
    </div>
  );
}

export default function Radar() {
  const { t, role, api, run, busy } = useApp();
  const [date, setDate] = useState(''),
    [draft, edit] = useState('');
  const [filter, pick] = useState<Color | 'all'>('all');
  const [panel, open] = useState<'report' | 'settings' | null>(null);
  const [receipt, show] = useState('');
  const language = t('ru', 'kk');
  const { data, loading, reload } = useQuery<Board>(
    root + '?language=' + language + (date ? '&day=' + date : ''),
  );
  const [tomorrow, remember] = useState('');
  useEffect(() => {
    if (data && !date) remember(data.day);
  }, [data, date]);
  useEffect(() => {
    if (
      !data ||
      loading ||
      busy ||
      data.delivery !== 'whatsapp' ||
      !data.visits.some((v) => ['queued', 'sent', 'select'].includes(v.status))
    )
      return;
    const timer = setInterval(() => {
      if (active()) reload();
    }, 30000);
    return () => clearInterval(timer);
  }, [data, busy, loading, reload]);
  const labels: Record<string, string> = {
    pending: t('Без ответа', 'Жауап жоқ'),
    queued: t('В очереди', 'Кезекте'),
    sent: t('Запрос отправлен', 'Сұрау жіберілді'),
    confirmed: t('Подтверждено', 'Расталды'),
    call: t('Позвонить', 'Қоңырау шалу'),
    select: t('Выбор окна', 'Уақытты таңдау'),
    failed: t('Ошибка отправки', 'Жіберу қатесі'),
    moved: t('Перенесено', 'Ауыстырылды'),
    cancelled: t('Отменено', 'Бас тартылды'),
  };
  const groups = {
    all: t('Все', 'Барлығы'),
    red: t('Высокий', 'Жоғары'),
    yellow: t('Средний', 'Орташа'),
    green: t('Низкий', 'Төмен'),
  };
  const tabs = (
    <div className="row">
      <button className={panel === null ? '' : 'secondary'} onClick={() => open(null)}>
        <CalendarDays size={17} />
        {t('Визиты', 'Қабылдаулар')}
      </button>
      <button className={panel === 'report' ? '' : 'secondary'} onClick={() => open('report')}>
        <ChartNoAxesCombined size={17} />
        {t('Отчёт', 'Есеп')}
      </button>
      {role === 'manager' && (
        <button className={panel === 'settings' ? '' : 'secondary'} onClick={() => open('settings')}>
          {t('Настройки', 'Баптаулар')}
        </button>
      )}
    </div>
  );
  if (panel === 'settings')
    return (
      <>
        {tabs}
        <Preferences />
      </>
    );
  if (panel === 'report' && tomorrow)
    return (
      <>
        {tabs}
        <EffectReport today={before(tomorrow, 1)} />
      </>
    );
  const change = (day: string) => {
    setDate(day);
    edit(day);
    show('');
    pick('all');
  };
  const calendar = (
    <div className="row">
      <input
        type="date"
        aria-label={t('День визита', 'Қабылдау күні')}
        value={draft || data?.day || ''}
        onChange={(e) => edit(e.target.value)}
      />
      {draft && draft !== date && (
        <button disabled={!validDate(draft)} onClick={() => change(draft)}>
          {t('Показать', 'Көрсету')}
        </button>
      )}
      {(date || draft) && (
        <button className="secondary" onClick={() => change('')}>
          {t('Завтра', 'Ертең')}
        </button>
      )}
    </div>
  );
  if (!data)
    return (
      <>
        {tabs}
        {calendar}
        {loading && (
          <p>{t('Проверяем журнал и историю визитов…', 'Журнал мен қабылдау тарихын тексерудеміз…')}</p>
        )}
      </>
    );
  const candidates = data.visits.filter((v) => v.can_send && v.color !== 'green');
  const rows = data.visits.filter((v) => filter === 'all' || filter === v.color);
  const send = (visits: Visit[]) =>
    run(async () => {
      show('');
      const result = await api<{ queued: number; skipped: number }>(
        root + '/confirm?day=' + data.day + '&language=' + language,
        { visit_ids: visits.map((v) => v.id) },
      );
      show(
        t('Принято запросов', 'Қабылданған сұраулар') +
          ' · ' +
          result.queued +
          '  /  ' +
          t('Пропущено', 'Өткізілді') +
          ' · ' +
          result.skipped,
      );
    });
  return (
    <>
      <div className="between">
        {tabs}
        {calendar}
      </div>
      <section className="card stack radar-summary">
        <div className="between">
          <div>
            <p>
              {data.day === tomorrow
                ? t('Ожидаемые потери завтра', 'Ертеңгі болжамды шығын')
                : t('Ожидаемые потери', 'Болжамды шығын')}
            </p>
            <div className="metric">≈ {money(data.expected_loss)}</div>
            <small>
              {t('В зоне риска визиты на', 'Қауіп тобындағы қабылдау құны')} {money(data.at_risk)}
            </small>
          </div>
          <button disabled={!candidates.length || busy || loading} onClick={() => send(candidates)}>
            <Send size={17} />
            {t('Подтвердить всех в зоне риска', 'Қауіп тобындағыларды растау')} · {candidates.length}
          </button>
        </div>
        <div className="small muted">
          {data.delivery === 'demo'
            ? t(
                'Демо · WhatsApp не отправляется. Выберите ответ пациента под визитом.',
                'Демо · WhatsApp жіберілмейді. Қабылдау астында пациент жауабын таңдаңыз.',
              )
            : data.delivery === 'disabled'
              ? t('WhatsApp отключён', 'WhatsApp өшірулі')
              : t(
                  'Запрос в WhatsApp для среднего и высокого риска. Повтор через 12 часов.',
                  'Орташа және жоғары қауіпке WhatsApp сұрауы. Қайта жіберу 12 сағаттан кейін.',
                )}
        </div>
        {!!receipt && <strong role="status">{receipt}</strong>}
        <div className="row small">
          <span>{t('Неявки за 60 дней', '60 күндегі келмеу')}</span>
          <span className="badge red">
            {groups.red} · {percent(data.history.red)}
          </span>
          <span className="badge green">
            {groups.green} · {percent(data.history.green)}
          </span>
        </div>
      </section>
      <div className="row">
        {(Object.keys(groups) as (keyof typeof groups)[]).map((key) => (
          <button
            key={key}
            className={filter === key ? '' : 'secondary'}
            aria-pressed={filter === key}
            onClick={() => pick(key)}
          >
            {groups[key]} · {data.visits.filter((v) => key === 'all' || v.color === key).length}
          </button>
        ))}
      </div>
      {!rows.length && <p>{t('Нет визитов для выбранного фильтра', 'Таңдалған сүзгіге сай қабылдау жоқ')}</p>}
      {rows.map((v) => (
        <section key={v.id} className="card stack radar-visit">
          <div className="radar-line">
            <div>
              <h3>
                {v.time} · {v.patient}
              </h3>
              <p>{v.doctor}</p>
              <small className="muted">
                {v.service} · {money(v.price)}
              </small>
            </div>
            <div>
              <span className={'badge ' + (v.color === 'yellow' ? 'amber' : v.color)}>
                {groups[v.color]} · {percent(v.risk)}
              </span>
              <p className="small muted">{v.reasons.join(' · ')}</p>
            </div>
            <div>
              <small>{t('Потери', 'Шығын')}</small>
              <h3>≈ {money(v.expected_loss)}</h3>
            </div>
            <div className="radar-action">
              <small>{labels[v.status]}</small>
              {v.can_send && (
                <button className="secondary" disabled={busy || loading} onClick={() => send([v])}>
                  {t('Подтвердить', 'Растау')}
                </button>
              )}
            </div>
          </div>
          {data.delivery === 'demo' && ['sent', 'select'].includes(v.status) && (
            <DemoReply day={data.day} visit={v} />
          )}
        </section>
      ))}
    </>
  );
}
