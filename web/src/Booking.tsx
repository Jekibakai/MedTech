import * as platform from './platform'
import { useState } from 'react'
import {
  ArrowRight,
  BellRing,
  CalendarDays,
  Check,
  Clock3,
  FlaskConical,
  MapPin,
  RefreshCw,
} from 'lucide-react'
import { useApp, money, useQuery } from './core'
import { DemandForm } from './Demand'

type Slot = {
  slot_id: string
  start: string
  price: number | null
  duration: number
  doctor: string
  service: string
}
type Visit = Slot & { id: string; blocked: boolean; forecast?: Option }
type Offer = Slot & {
  operation_id?: string
  status: string
  id: string
  version: number
  expires: string
  original: Slot | null
  prepaid: number | null
}
type RequestRow = {
  id: string
  version: number
  day: string
  start: string
  finish: string
  max_price: number | null
  preferred: string | null
  expires: string
  visit_id: string | null
}
type Home = {
  contact: boolean
  visits: Visit[]
  offers: Offer[]
  request: RequestRow | null
  lab: Forecast | null
}
type QueueRow = RequestRow & { service: string; options: Slot[]; state: string; waiting: number }
type Match = {
  id: string
  version: number
  queue: Record<string, Slot>
  best: Record<string, Slot>
  unresolved: string[]
}
type Move = {
  id: string
  visit_id: string
  original: Slot
  prepaid: number
  version: number
  status: string
  owner: string
  due: string
  target: Slot | null
  contact: { time: string; reason: string } | null
  options: Slot[]
}
type Absence = { id: string; visits: Move[]; offers: string[] }
type Rule = {
  expected_version: number
  unit: string
  duration: number | null
  upper: number | null
  preparation_known: boolean
  source: string
  buffer_minutes: number
  valid_from: string
  valid_to: string
  allow_late: boolean
  publication: string | null
  closed: string[] | null
  cutoff: string | null
  exclude_collection: boolean
  start: string
  transfer_minutes: number
  publication_minutes: number
}
type Option = Slot & {
  state: string
  margin_minutes: number | null
  reason: string
  ready_at: string | null
  ready_from: string | null
  ready_to: string | null
}
type Forecast = { rule: Rule; rule_version: number; deadline: string | null; options: Option[] }
type T = (ru: string, kk: string) => string
const hh = (s: string) => s.slice(11, 16)
const stamp = (s: string) => s.slice(8, 10) + '.' + s.slice(5, 7) + ' · ' + hh(s)
const price = (s: Slot, t: T) =>
  s.price === null ? t('Цену уточнит клиника', 'Бағаны клиника нақтылайды') : money(s.price)
const full = (v: string) => v + '+05:00'
const control = 'demo-control-23'
const day = '2026-12-22'
function status(t: T, key: string) {
  const values: Record<string, string> = {
    open: t('Открыта', 'Ашық'),
    offered: t('Отправлено', 'Жіберілді'),
    manual: t('Связаться', 'Хабарласу'),
    confirmed: t('Записан', 'Жазылды'),
    moved: t('Перенесено', 'Ауыстырылды'),
    resolved: t('Закрыто', 'Жабық'),
    withdrawn: t('Отозвана', 'Қайтарылды'),
    expired: t('Срок истёк', 'Мерзімі өтті'),
    fits: t('По расчёту успевает', 'Есеп бойынша үлгереді'),
    late: t('Позже срока', 'Кешігеді'),
    unknown: t('Нужно уточнить', 'Нақтылау керек'),
    pending: t('Проверяем статус', 'Күйді тексереміз'),
  }
  return (
    <span
      className={
        'badge ' + (['fits', 'moved', 'confirmed'].includes(key) ? 'green' : key === 'late' ? 'red' : 'amber')
      }
    >
      {values[key]}
    </span>
  )
}
function timing(t: T, o: Option) {
  const m = o.margin_minutes,
    n = Math.abs(m ?? 0)
  const minutes = (n >= 60 ? Math.floor(n / 60) + t(' ч ', ' сағ ') : '') + (n % 60) + t(' мин', ' мин')
  if (o.state === 'unknown') {
    const reasons: Record<string, string> = {
      deadline: t('Выберите визит', 'Қабылдауды таңдаңыз'),
      calendar: t('Не хватает данных календаря', 'Күнтізбе деректері жеткіліксіз'),
      preparation: t('Подготовка неизвестна', 'Дайындық белгісіз'),
      uncertain: t('Диапазон пересекает срок', 'Аралық мерзімнен асады'),
    }
    return reasons[o.reason] ?? t('Нет правила лаборатории', 'Зертхана ережесі жоқ')
  }
  return (m !== null && m >= 0 ? t('Запас ', 'Қор ') : t('Опоздание ', 'Кешігу ')) + minutes
}
const ready = (o: Option) =>
  o.ready_at
    ? stamp(o.ready_at)
    : o.ready_from && o.ready_to
      ? stamp(o.ready_from) + ' – ' + stamp(o.ready_to)
      : '—'
function Offers({ home }: { home: Home }) {
  const { t, run, api, busy, go } = useApp()
  const [result, setResult] = useState('')
  const answer = (o: Offer, action: string) =>
    run(async () => {
      const r = await api<{ visit_id?: string; status: string }>('/patient/offers/' + o.id + '/respond', {
        action,
        expected_version: o.version,
      })
      setResult(
        r.status === 'pending'
          ? t('Проверяем статус', 'Күйді тексереміз')
          : r.visit_id
            ? t('Подтверждено. Визит ', 'Расталды. Қабылдау ') + r.visit_id
            : t('Регистратура уведомлена', 'Тіркеу бөліміне хабарланды'),
      )
    })
  return (
    <>
      {result && (
        <div className="notice" role="status">
          {result}
        </div>
      )}
      {home.offers.map((o) => (
        <article className="card stack" key={o.id}>
          <div className="between">
            <h2 className="row">
              <BellRing size={20} />
              {o.original
                ? t('Перенос визита', 'Қабылдауды ауыстыру')
                : t('Предложение клиники', 'Клиника ұсынысы')}
            </h2>
            <span className="badge amber">
              {t('Ответ до ', 'Жауап ')}
              {stamp(o.expires)}
            </span>
          </div>
          {o.original && (
            <p>
              {t('Было', 'Бұрын')} · {stamp(o.original.start)} · {price(o.original, t)} ·{' '}
              {t('Предоплата', 'Алдын ала төлем')} {money(o.prepaid ?? 0)}
            </p>
          )}
          <div className="item selected">
            <h3>
              {stamp(o.start)} · {price(o, t)}
            </h3>
            <p>
              {o.doctor === 'dana' ? 'Дана Омарова' : t('Процедурный кабинет', 'Емшара кабинеті')} ·{' '}
              {t('ул. Абая, 10', 'Абай к-сі, 10')}
            </p>
          </div>
          {o.status === 'pending' ? (
            <button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  const reply = await api<{ status: number; result: { visit_id?: string } }>(
                    '/web/operations/' + o.operation_id,
                  )
                  setResult(
                    reply.status === 202
                      ? t('Проверяем статус', 'Күйді тексереміз')
                      : reply.result.visit_id
                        ? t('Визит ', 'Қабылдау ') + reply.result.visit_id
                        : t('Нужен новый выбор', 'Қайта таңдаңыз'),
                  )
                })
              }
            >
              {t('Проверить статус', 'Күйді тексеру')}
            </button>
          ) : (
            <>
              <small>
                {t(
                  'Без резерва. Перед подтверждением проверим окно ещё раз.',
                  'Орын сақталмайды. Растау алдында қайта тексереміз.',
                )}
              </small>
              <div className="row">
                <button disabled={busy} onClick={() => answer(o, 'accept')}>
                  {o.original ? t('Подтвердить перенос', 'Ауыстыруды растау') : t('Принять', 'Қабылдау')}
                </button>
                <button disabled={busy} className="secondary" onClick={() => answer(o, 'decline')}>
                  {o.original
                    ? t('Выбрать другое время', 'Басқа уақыт таңдау')
                    : t('Отказаться', 'Бас тарту')}
                </button>
                {o.original ? (
                  <button className="link" disabled={busy} onClick={() => answer(o, 'contact')}>
                    {t('Связаться с клиникой', 'Клиникаға хабарласу')}
                  </button>
                ) : (
                  <button className="link" onClick={() => go('/patient/booking')}>
                    {t('Изменить условия', 'Шарттарды өзгерту')}
                  </button>
                )}
              </div>
            </>
          )}
        </article>
      ))}
    </>
  )
}
function Contact({ home }: { home: Home }) {
  const { api, busy, run, t } = useApp()
  return home.contact ? (
    <small>{t('Ожидайте звонка регистратуры', 'Тіркеу бөлімінің қоңырауын күтіңіз')}</small>
  ) : (
    <button
      className="secondary"
      disabled={busy}
      onClick={() =>
        run(
          () => api('/patient/lab-contact', { consent: true }),
          t('Запрос на звонок отправлен', 'Қоңырауға өтініш жіберілді'),
        )
      }
    >
      {t('Попросить клинику перезвонить по сроку', 'Мерзім бойынша қоңырау сұрау')}
    </button>
  )
}
function Visits({ home, reload }: { home: Home; reload: () => void }) {
  const { t, go } = useApp()
  const best =
    home.visits.find((v) => v.forecast)?.forecast ?? home.lab?.options.find((o) => o.state === 'fits')
  return (
    <div className="stack">
      <Offers home={home} />
      <div className="grid">
        <section className="card stack">
          <div className="between">
            <h2>{t('Предстоящие визиты', 'Келесі қабылдаулар')}</h2>
            <button className="link" onClick={reload}>
              <RefreshCw size={14} />
              {t('Обновить', 'Жаңарту')}
            </button>
          </div>
          {!home.visits.length && <p>{t('Нет визитов', 'Қабылдаулар жоқ')}</p>}
          {home.visits.map((v) => (
            <div className="item" key={v.id}>
              <div className="between">
                <h3 className="row">
                  {v.service === 'arai-lab' ? <FlaskConical size={18} /> : <CalendarDays size={18} />}
                  {stamp(v.start)}
                </h3>
                <span className={'badge ' + (v.blocked ? 'red' : 'green')}>
                  {v.blocked ? t('Нужен перенос', 'Ауыстыру қажет') : t('Записаны', 'Жазылдыңыз')}
                </span>
              </div>
              <p>
                {v.service === 'arai-lab'
                  ? t('Контрольный анализ крови', 'Бақылау қан талдауы')
                  : t('Терапевт · Дана Омарова', 'Терапевт · Дана Омарова')}
              </p>
              <div className="row small muted">
                <MapPin size={14} />
                {t('ул. Абая, 10', 'Абай к-сі, 10')} · {v.duration} мин · {price(v, t)}
              </div>
            </div>
          ))}
        </section>
        <aside className="stack">
          <section className="card stack">
            <h2 className="row">
              <FlaskConical size={20} />
              {t('Контрольный анализ крови', 'Бақылау қан талдауы')}
            </h2>
            {home.lab?.deadline && (
              <p>
                {t('Результат нужен к ', 'Нәтиже қажет ')}
                {stamp(home.lab.deadline)}
              </p>
            )}
            {best && (
              <div className="notice">
                <h3>{stamp(best.start)}</h3>
                <p>
                  {t('Прогноз', 'Болжам')} · {ready(best)}
                </p>
                {timing(t, best)}
                {best.state !== 'fits' && (
                  <div className="actions">
                    <Contact home={home} />
                  </div>
                )}
              </div>
            )}
            <button onClick={() => go('/patient/booking')}>
              {t('Подобрать время', 'Уақытты таңдау')} <ArrowRight size={17} />
            </button>
            <button className="secondary" onClick={() => go('/patient/trip')}>
              {t('За один приезд', 'Бір сапарда')}
            </button>
          </section>
          {home.request && (
            <div className="card">
              <h3>
                {t('Заявка', 'Өтініш')} № {home.request.id}
              </h3>
              <p>
                {home.request.start.slice(0, 5)} – {home.request.finish.slice(0, 5)} · {t('до ', 'дейін ')}
                {stamp(home.request.expires)}
              </p>
              <button className="link" onClick={() => go('/patient/booking')}>
                {t('Изменить условия', 'Шарттарды өзгерту')}
              </button>
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}
function Waitlist({ home, visit, date }: { home: Home; visit: string; date: string }) {
  const { t, run, api, busy } = useApp()
  const r = home.request
  const [consent, setConsent] = useState(false)
  return (
    <details className="card" key={r?.version ?? 0}>
      <summary>
        {r
          ? t('Изменить условия заявки', 'Өтініш шарттарын өзгерту') + ' № ' + r.id
          : t('Сообщить о подходящем времени', 'Қолайлы уақытты хабарлау')}
      </summary>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault()
          const f = platform.values(e.currentTarget)
          const data = {
            start: f.get('start'),
            finish: f.get('finish'),
            day: date,
            preferred: f.get('preferred') || null,
            max_price: f.get('limit') ? Number(f.get('limit')) : null,
            expires: full(String(f.get('expires'))),
            doctor_id: 'lab-arai',
            visit_id: visit || null,
            consent,
          }
          run(
            async () => {
              if (r) await api('/patient/requests/' + r.id, { expected_version: r.version, data }, 'PATCH')
              else await api('/patient/requests', data)
              setConsent(false)
            },
            t('Заявка сохранена', 'Өтініш сақталды'),
          )
        }}
      >
        <p>
          {t('Обязательно', 'Міндетті')} · {date} ·{' '}
          {t('Центральный филиал • Процедурный кабинет', 'Орталық филиал • Емшара кабинеті')}
        </p>
        <div className="fields">
          <label>
            {t('Начало от', 'Басталуы')}
            <input name="start" type="time" defaultValue={r?.start.slice(0, 5) ?? '09:00'} required />
          </label>
          <label>
            {t('Не позже', 'Дейін')}
            <input name="finish" type="time" defaultValue={r?.finish.slice(0, 5) ?? '16:00'} required />
          </label>
          <label>
            {t('Цена до, ₸', 'Шекті баға, ₸')}
            <input name="limit" type="number" min={0} defaultValue={r?.max_price ?? ''} />
          </label>
          <label>
            {t('Заявка до', 'Мерзімі')}
            <input
              name="expires"
              type="datetime-local"
              defaultValue={r?.expires.slice(0, 16) ?? '2026-12-22T08:00'}
              required
            />
          </label>
          <label>
            {t('Пожелание по времени', 'Қалаған уақыт')}
            <input name="preferred" type="time" defaultValue={r?.preferred?.slice(0, 5)} />
          </label>
        </div>
        <label className="row">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} required />
          {t('Согласен на связь по заявке', 'Өтініш бойынша хабарласуға келісемін')}
        </label>
        <div className="row">
          <button disabled={busy || !consent}>{t('Сохранить', 'Сақтау')}</button>
          {r && (
            <button
              type="button"
              className="danger"
              disabled={busy}
              onClick={() =>
                run(
                  async () => {
                    await api(
                      '/patient/requests/' + r.id,
                      { withdraw: true, expected_version: r.version },
                      'PATCH',
                    )
                  },
                  t('Заявка отозвана', 'Өтініш қайтарылды'),
                )
              }
            >
              {t('Отозвать', 'Қайтару')}
            </button>
          )}
        </div>
      </form>
    </details>
  )
}
function Lab({ home }: { home: Home }) {
  const { t, api, run, busy, go } = useApp()
  const [date, setDate] = useState(day)
  const [visit, setVisit] = useState(home.lab?.deadline ? control : '')
  const [res, setRes] = useState(home.lab)
  const [selected, pick] = useState('')
  const [confirmed, book] = useState('')
  const opts = res?.options ?? []
  const current = opts.find((o) => o.slot_id === selected) ?? opts[0]
  const refresh = (d: string, v: string) => {
    setDate(d)
    setVisit(v)
    pick('')
    setRes(null)
    run(async () => setRes(await api<Forecast>('/patient/lab-options', { day: d, visit_id: v || null })))
  }
  if (confirmed)
    return (
      <div className="card stack">
        <h2>
          <Check /> {t('Визит подтверждён', 'Қабылдау расталды')} · {confirmed}
        </h2>
        <button onClick={() => go('/patient/visits')}>{t('Мои визиты', 'Қабылдауларым')}</button>
      </div>
    )
  return (
    <div className="stack">
      <div className="grid">
        <div className="card stack">
          <h2 className="row">
            <FlaskConical size={20} />
            {t('Контрольный анализ крови', 'Бақылау қан талдауы')}
          </h2>
          <div className="fields">
            <label>
              {t('Дата сдачи', 'Тапсыру күні')}
              <input
                disabled={busy}
                type="date"
                value={date}
                onChange={(e) => e.target.value && refresh(e.target.value, visit)}
              />
            </label>
            <label>
              {t('К какому визиту', 'Қай қабылдауға')}
              <select disabled={busy} value={visit} onChange={(e) => refresh(date, e.target.value)}>
                <option value="">{t('Без срока', 'Мерзімсіз')}</option>
                {home.visits
                  .filter((v) => v.service === 'arai-therapist' && !v.blocked)
                  .map((v) => (
                    <option key={v.id} value={v.id}>
                      {stamp(v.start)} · {t('терапевт', 'терапевт')}
                    </option>
                  ))}
              </select>
            </label>
          </div>
          <div className="between">
            <span className="muted">
              {t('Подходящих окон', 'Қолайлы уақыт')} · {opts.filter((o) => o.state === 'fits').length} /{' '}
              {opts.length}
            </span>
            <button className="link" disabled={busy} onClick={() => refresh(date, visit)}>
              <RefreshCw size={14} />
              {t('Обновить', 'Жаңарту')}
            </button>
          </div>
          {opts.map((o) => (
            <button
              className={'item wide between secondary ' + (o === current ? 'selected' : '')}
              key={o.slot_id}
              aria-pressed={o === current}
              onClick={() => pick(o.slot_id)}
            >
              <strong>{hh(o.start)}</strong> {price(o, t)} {status(t, o.state)}
            </button>
          ))}
          {res && !opts.length && (
            <p>{t('Нет свободных окон. Выберите другой день.', 'Бос уақыт жоқ. Басқа күнді таңдаңыз.')}</p>
          )}
          {res && (
            <small className="muted">
              {res.rule.source} · {t('правило', 'ереже')} № {res.rule_version} ·{' '}
              {t('Запас клиники', 'Клиника қоры')} {res.rule.buffer_minutes} мин
            </small>
          )}
        </div>
        <aside className="stack">
          {current && res && (
            <section className="card stack">
              <div className="between">
                <h2 className="row">
                  <Clock3 size={18} /> {hh(current.start)} · {current.duration} мин
                </h2>
                {status(t, current.state)}
              </div>
              <p>{t('ул. Абая, 10 · Процедурный кабинет', 'Абай к-сі, 10 · Емшара кабинеті')}</p>
              <div className="notice">
                <p>
                  {t('Результат нужен к', 'Нәтиже қажет')} · {res.deadline ? stamp(res.deadline) : '—'}
                </p>
                <p>
                  {t('Ожидаем', 'Болжам')} · {ready(current)}
                </p>
                <h3>{timing(t, current)}</h3>
              </div>
              <div className="between">
                <b>{price(current, t)}</b>
                <small>
                  {res.rule.preparation_known
                    ? t('Без особой подготовки', 'Арнайы дайындықсыз')
                    : t('Уточните подготовку', 'Дайындықты нақтылаңыз')}
                </small>
              </div>
              {current.state !== 'fits' && (
                <p>
                  {t(
                    'Визит к врачу сохраняется. Уточните срок у клиники.',
                    'Қабылдау сақталады. Мерзімін клиникадан нақтылаңыз.',
                  )}
                </p>
              )}
              {current.state !== 'fits' && <Contact home={home} />}
              {current.price !== null &&
                (current.state === 'fits' || (current.state === 'late' && res.rule.allow_late)) && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        const r = await api<{ visit_id: string }>('/patient/lab-options/confirm', {
                          day: date,
                          visit_id: visit || null,
                          slot_id: current.slot_id,
                          expected_version: res.rule_version,
                          expected_deadline: res.deadline,
                          price: current.price,
                          start: current.start,
                          acknowledge_late: current.state === 'late',
                        })
                        if (r.visit_id) book(r.visit_id)
                        else go('/patient/visits')
                      })
                    }
                  >
                    {current.state === 'late'
                      ? t('Записаться с риском опоздания', 'Кешігу қаупімен жазылу')
                      : t('Подтвердить запись', 'Жазылуды растау')}
                  </button>
                )}
            </section>
          )}
          {res && !opts.some((o) => o.state === 'fits') && <DemandForm />}
        </aside>
      </div>
      <Waitlist home={home} visit={visit} date={date} />
    </div>
  )
}

function Queue() {
  const { t, api, busy, run } = useApp()
  const { data: contacts, reload: reloadContacts } =
    useQuery<{ id: string; user: string; version: number; created: string }[]>('/clinic/lab-contact')
  const { data, reload } = useQuery<QueueRow[]>('/clinic/requests')
  const [date, setDate] = useState(day)
  const [svc, setSvc] = useState('arai-lab')
  const [filter, setFilter] = useState('')
  const [match, setMatch] = useState<Match | null>(null)
  const [strategy, choose] = useState<'best' | 'queue'>('best')
  const [omit, skip] = useState<string[]>([])
  const rows = (data ?? []).filter(
    (r) => r.service === svc && (!date || r.day === date) && (!filter || r.state === filter),
  )
  const open = rows.filter((r) => r.state === 'open')
  const selected = match ? Object.keys(match[strategy]).filter((k) => !omit.includes(k)) : []
  return (
    <div className="grid">
      <section className="card stack">
        <div className="between">
          <h2>
            {svc === 'arai-lab'
              ? t('Контрольный анализ крови', 'Бақылау қан талдауы')
              : t('Приём терапевта', 'Терапевт қабылдауы')}
          </h2>
          <button
            className="link"
            onClick={() => {
              setMatch(null)
              reloadContacts()
              reload()
            }}
          >
            <RefreshCw size={14} />
            {t('Обновить', 'Жаңарту')}
          </button>
        </div>
        {contacts?.map((c) => (
          <div className="item stack" key={c.id}>
            <h3>
              {t('Уточнить срок', 'Мерзімді нақтылау')} · № {c.id} · {stamp(c.created)}
            </h3>
            <p>
              {t('Пациент в демо-МИС', 'Демо пациенті')} · {c.user}
            </p>
            <button
              className="secondary"
              disabled={busy}
              onClick={() => run(() => api('/clinic/lab-contact/' + c.id, { expected_version: c.version }))}
            >
              {t('Отметить звонок', 'Қоңырауды белгілеу')}
            </button>
          </div>
        ))}
        <div className="muted">
          {svc === 'arai-lab'
            ? t('Процедурный кабинет · 15 минут', 'Емшара кабинеті · 15 минут')
            : 'Дана Омарова'}
        </div>
        <div className="fields">
          <label>
            {t('Услуга', 'Қызмет')}
            <select
              value={svc}
              onChange={(e) => {
                setMatch(null)
                setSvc(e.target.value)
                setDate('')
              }}
            >
              <option value="arai-lab">{t('Анализ', 'Талдау')}</option>
              <option value="arai-therapist">{t('Терапевт', 'Терапевт')}</option>
            </select>
          </label>
          <label>
            {t('Дата', 'Күні')}
            <input
              type="date"
              value={date}
              onChange={(e) => {
                setMatch(null)
                setDate(e.target.value)
              }}
            />
          </label>
          <label>
            {t('Статус', 'Күйі')}
            <select
              value={filter}
              onChange={(e) => {
                setFilter(e.target.value)
                setMatch(null)
              }}
            >
              <option value="">{t('Все заявки', 'Барлық өтініштер')}</option>
              <option value="open">{t('Открытые', 'Ашық')}</option>
              <option value="offered">{t('Отправленные', 'Жіберілді')}</option>
              <option value="confirmed">{t('Подтверждённые', 'Расталған')}</option>
            </select>
          </label>
        </div>
        <div className="between">
          <b>
            {t('Без окна', 'Уақытсыз')} · {open.length}
          </b>
          <small>
            {t('Свободных мест', 'Бос орын')} ·{' '}
            {new Set(open.flatMap((o) => o.options.map((s) => s.slot_id))).size}
          </small>
        </div>
        {rows.map((r) => (
          <article key={r.id} className="item">
            <div className="between">
              <h3>
                № {r.id} · {r.start.slice(0, 5)} — {r.finish.slice(0, 5)}
              </h3>{' '}
              {status(t, r.state)}
            </div>
            <p className="muted small">
              {t('Ожидание', 'Күту')} · {Math.floor(r.waiting / 60)} {t('ч', 'сағ')} {r.waiting % 60} мин
            </p>
            {r.state === 'open' && (
              <div className="row">
                {r.options.length
                  ? r.options.map((o) => (
                      <span className="badge" key={o.slot_id}>
                        {hh(o.start)}
                      </span>
                    ))
                  : t('Нет подходящих окон', 'Қолайлы уақыт жоқ')}
              </div>
            )}
          </article>
        ))}
        {data && !rows.length && <p>{t('Нет заявок', 'Өтініш жоқ')}</p>}
      </section>
      <aside className="card stack">
        <h2>{t('Распределение мест', 'Орындарды бөлу')}</h2>
        {!match ? (
          <>
            <p>
              {t(
                'Сравните подбор по очереди с распределением Angime. Все ограничения сохранятся.',
                'Кезекпен таңдауды Angime бөлуімен салыстырыңыз. Барлық шектеулер сақталады.',
              )}
            </p>
            <button
              disabled={busy || !open.length}
              onClick={() =>
                run(async () => {
                  const r = await api<Match>('/clinic/matches/preview', { ids: open.map((o) => o.id) })
                  setMatch(r)
                  skip([])
                  choose('best')
                })
              }
            >
              {t('Распределить', 'Бөлу')} <ArrowRight size={16} />
            </button>
          </>
        ) : (
          <>
            <div className="fields">
              {(['queue', 'best'] as const).map((k) => (
                <button
                  key={k}
                  className={'secondary item ' + (k === strategy ? 'selected' : '')}
                  aria-pressed={k === strategy}
                  onClick={() => {
                    choose(k)
                    skip([])
                  }}
                >
                  {k === 'best' ? 'Angime' : t('По очереди', 'Кезекпен')} · {Object.keys(match[k]).length}/
                  {open.length}
                </button>
              ))}
            </div>
            {open.map((r) => (
              <div key={r.id} className="item">
                <label className="row">
                  <input
                    type="checkbox"
                    disabled={!match[strategy][r.id]}
                    checked={selected.includes(r.id)}
                    onChange={(e) =>
                      skip(e.target.checked ? omit.filter((k) => k !== r.id) : [...omit, r.id])
                    }
                  />
                  № {r.id}
                  <span>
                    {t('Очередь', 'Кезек')} · {match.queue[r.id] ? hh(match.queue[r.id].start) : '—'}
                  </span>
                  <strong>Angime · {match.best[r.id] ? hh(match.best[r.id].start) : '—'}</strong>
                </label>
              </div>
            ))}
            <button
              disabled={busy || !selected.length}
              onClick={() =>
                run(
                  async () => {
                    await api('/clinic/matches/' + match.id + '/send', {
                      selected,
                      strategy,
                      expected_version: match.version,
                    })
                    setMatch(null)
                  },
                  t('Предложения отправлены', 'Ұсыныстар жіберілді'),
                )
              }
            >
              {t('Отправить предложения', 'Ұсыныстарды жіберу')} · {selected.length}
            </button>
            <button className="link" onClick={() => setMatch(null)}>
              {t('Отменить подбор', 'Бөлуді тоқтату')}
            </button>
          </>
        )}
        <small className="muted">
          {t(
            'Демо · Отправка внутри сайта. Запись появится после согласия пациента.',
            'Демо · Сайт ішінде жіберу. Жазба пациент келіскенде жасалады.',
          )}
        </small>
      </aside>
    </div>
  )
}

function RuleEditor({ initial }: { initial: Rule }) {
  const { api, t, run, busy } = useApp()
  const [r, set] = useState(initial)
  const change = (edit: Partial<Rule>) => set({ ...r, ...edit })
  function num(
    key: 'duration' | 'upper' | 'buffer_minutes' | 'transfer_minutes' | 'publication_minutes',
    title: string,
  ) {
    const required = !['duration', 'upper'].includes(key)
    return (
      <label>
        {title}
        <input
          type="number"
          min={0}
          max={required ? 1440 : 365}
          required={required}
          value={r[key] ?? ''}
          onChange={(e) => change({ [key]: e.target.value === '' ? null : Number(e.target.value) })}
        />
      </label>
    )
  }
  return (
    <form
      className="grid"
      onSubmit={(e) => {
        e.preventDefault()
        run(
          async () => {
            await api('/clinic/lab-rules/arai-lab', r, 'PUT')
          },
          t('Правило обновлено', 'Ереже жаңартылды'),
        )
      }}
    >
      <section className="card stack">
        <div className="between">
          <h2>{t('Лаборатория', 'Зертхана')}</h2>
          <span className="badge">v{initial.expected_version}</span>
        </div>
        <p>{t('Контрольный анализ крови · 15 минут', 'Бақылау қан талдауы · 15 минут')}</p>
        <label>
          {t('Источник', 'Дереккөз')}
          <input
            value={r.source}
            required
            maxLength={80}
            onChange={(e) => change({ source: e.target.value })}
          />
        </label>
        <div className="fields">
          <label>
            {t('Действует с', 'Басталуы')}
            <input
              type="date"
              value={r.valid_from}
              required
              onChange={(e) => change({ valid_from: e.target.value })}
            />
          </label>
          <label>
            {t('По', 'Соңы')}
            <input
              type="date"
              value={r.valid_to}
              required
              onChange={(e) => change({ valid_to: e.target.value })}
            />
          </label>
        </div>
        <div className="row">
          {[18, 24, 30, null].map((n) => (
            <button
              className={'secondary item ' + (r.duration === n && r.unit === 'hours' ? 'selected' : '')}
              type="button"
              key={String(n)}
              onClick={() => change({ duration: n, unit: 'hours', upper: null })}
            >
              {n === null ? t('Без срока', 'Мерзімсіз') : n + t(' ч', ' сағ')}
            </button>
          ))}
        </div>
        <div className="fields">
          <label>
            {t('Единица', 'Өлшем')}
            <select value={r.unit} onChange={(e) => change({ unit: e.target.value })}>
              <option value="hours">{t('Часы', 'Сағат')}</option>
              <option value="working_days">{t('Рабочие дни', 'Жұмыс күндері')}</option>
              <option value="calendar_days">{t('Календарные дни', 'Күнтізбелік күндер')}</option>
            </select>
          </label>
          {num('duration', t('Срок от', 'Мерзімі'))}
          {num('upper', t('До (необязательно)', 'Дейін (міндетті емес)'))}
        </div>
        {r.unit !== 'hours' && (
          <>
            <label>
              {t('Публикация в', 'Жариялау уақыты')}
              <input
                type="time"
                value={r.publication ?? ''}
                onChange={(e) => change({ publication: e.target.value || null })}
              />
            </label>
            <label className="row">
              <input
                type="checkbox"
                checked={r.exclude_collection}
                onChange={(e) => change({ exclude_collection: e.target.checked })}
              />
              {t('Исключить день забора', 'Талдау күнін қоспау')}
            </label>
            {r.unit === 'working_days' && (
              <>
                <label className="row">
                  <input
                    type="checkbox"
                    checked={!!r.closed}
                    onChange={(e) => change({ closed: e.target.checked ? [] : null })}
                  />
                  {t('Календарь пн–пт', 'Дс–жм күнтізбесі')}
                </label>
                {r.closed && (
                  <>
                    <label>
                      {t('Дополнительный выходной', 'Қосымша демалыс')}
                      <input
                        type="date"
                        onChange={(e) =>
                          e.target.value &&
                          change({ closed: [...new Set([...(r.closed ?? []), e.target.value])] })
                        }
                      />
                    </label>
                    <div className="row">
                      {r.closed.map((d) => (
                        <button
                          className="secondary"
                          key={d}
                          type="button"
                          onClick={() => change({ closed: r.closed?.filter((v) => v !== d) })}
                        >
                          {d} ×
                        </button>
                      ))}
                    </div>
                  </>
                )}
              </>
            )}
          </>
        )}
      </section>
      <aside className="card stack">
        <h2>{t('Условия расчёта', 'Есеп шарттары')}</h2>
        <label>
          {t('Отсчёт', 'Есептеу')}
          <select value={r.start} onChange={(e) => change({ start: e.target.value })}>
            <option value="finish">{t('От окончания', 'Аяқталғаннан')}</option>
            <option value="collection">{t('От начала', 'Басталғаннан')}</option>
          </select>
        </label>
        <label>
          {t('Приём материала до', 'Материалды қабылдау')}
          <input
            type="time"
            value={r.cutoff ?? ''}
            onChange={(e) => change({ cutoff: e.target.value || null })}
          />
        </label>
        <div className="fields">
          {num('buffer_minutes', t('Запас, мин', 'Қор, мин'))}
          {num('transfer_minutes', t('Передача, мин', 'Жеткізу, мин'))}
          {num('publication_minutes', t('Публикация, мин', 'Жариялау, мин'))}
        </div>
        <label className="row">
          <input
            type="checkbox"
            checked={r.preparation_known}
            onChange={(e) => change({ preparation_known: e.target.checked })}
          />
          {t('Условия подготовки известны', 'Дайындық шарттары белгілі')}
        </label>
        <label className="row">
          <input
            type="checkbox"
            checked={r.allow_late}
            onChange={(e) => change({ allow_late: e.target.checked })}
          />
          {t('Разрешить запись с предупреждением об опоздании', 'Кешігу туралы ескертумен жазылуға рұқсат')}
        </label>
        <button disabled={busy}>{t('Сохранить правило', 'Ережені сақтау')}</button>
      </aside>
    </form>
  )
}

function MoveCard({ m }: { m: Move }) {
  const { t, run, busy, api } = useApp()
  const [reason, set] = useState('')
  const act = (action: string) =>
    run(
      async () => {
        await api('/clinic/moves/' + m.id + '/actions', { action, expected_version: m.version, reason })
        set('')
      },
      t('Дело обновлено', 'Іс жаңартылды'),
    )
  return (
    <article className="item stack">
      <div className="between">
        <b>
          {stamp(m.original.start)} · {price(m.original, t)}
        </b>
        {status(t, m.status)}
      </div>
      {m.target && (
        <div className="row">
          <ArrowRight size={16} />
          {stamp(m.target.start)} · {price(m.target, t)} · Дана Омарова
        </div>
      )}
      <small>
        {t('Предоплата', 'Алдын ала төлем')} {money(m.prepaid)} · {t('Регистратор до ', 'Тіркеуші ')}
        {stamp(m.due)}
      </small>
      {m.contact && (
        <p>
          {stamp(m.contact.time)} · {m.contact.reason}
        </p>
      )}
      {['open', 'manual'].includes(m.status) && (
        <>
          <div className="row">
            {m.status === 'open' && (
              <button disabled={busy} onClick={() => act('send')}>
                {t('Предложить перенос', 'Ауыстыруды ұсыну')}
              </button>
            )}
            <button className="secondary" disabled={busy} onClick={() => act('match')}>
              {t('Повторить подбор', 'Қайта таңдау')}
            </button>
          </div>
          <details>
            <summary>{t('Связь с пациентом', 'Пациентпен байланыс')}</summary>
            <label>
              {t('Итог разговора без медицинских данных', 'Медициналық дерексіз әңгіме нәтижесі')}
              <input value={reason} maxLength={250} onChange={(e) => set(e.target.value)} />
            </label>
            <div className="actions">
              <button disabled={busy || !reason.trim()} onClick={() => act('contact')}>
                {t('Отметить контакт', 'Байланысты белгілеу')}
              </button>
              <button className="secondary" disabled={busy || !reason.trim()} onClick={() => act('resolve')}>
                {t('Закрыть дело', 'Істі жабу')}
              </button>
            </div>
          </details>
        </>
      )}
    </article>
  )
}
function Changes() {
  const { t, busy, api, run } = useApp()
  const { data, reload } = useQuery<Move[]>('/clinic/absences')
  const [preview, set] = useState<Absence | null>(null)
  const [start, from] = useState('2026-12-24T09:00')
  const [finish, to] = useState('2026-12-24T11:30')
  return (
    <div className="grid">
      <section className="card stack">
        <div className="between">
          <h2>{t('Дела по визитам', 'Қабылдау істері')}</h2>
          <button className="link" onClick={reload}>
            <RefreshCw size={15} />
            {t('Обновить', 'Жаңарту')}
          </button>
        </div>
        {data?.length ? (
          <>
            <div className="row">
              <span className="badge green">
                {t('Перенесено', 'Ауыстырылды')} · {data.filter((m) => m.status === 'moved').length}
              </span>
              <span className="badge amber">
                {t('Требуют решения', 'Шешім қажет')} ·{' '}
                {data.filter((m) => !['resolved', 'moved'].includes(m.status)).length}
              </span>
            </div>
            {data.map((m) => (
              <MoveCard m={m} key={m.id} />
            ))}
          </>
        ) : (
          <p className="muted">
            {t(
              'Нет открытых дел. Выберите период отсутствия врача.',
              'Ашық істер жоқ. Дәрігер жоқ кезеңді таңдаңыз.',
            )}
          </p>
        )}
      </section>
      <aside className="card stack">
        <h2>{t('Отметить отсутствие', 'Болмауын белгілеу')}</h2>
        <h3>Дана Омарова · {t('терапевт', 'терапевт')}</h3>
        <label>
          {t('Начало', 'Басталуы')}
          <input
            type="datetime-local"
            value={start}
            onChange={(e) => {
              set(null)
              from(e.target.value)
            }}
          />
        </label>
        <label>
          {t('Окончание', 'Аяқталуы')}
          <input
            type="datetime-local"
            value={finish}
            onChange={(e) => {
              set(null)
              to(e.target.value)
            }}
          />
        </label>
        <button
          disabled={busy || !start || start >= finish}
          onClick={() =>
            run(async () =>
              set(
                await api<Absence>('/clinic/absences/preview', { start: full(start), finish: full(finish) }),
              ),
            )
          }
        >
          {t('Проверить визиты', 'Қабылдауды тексеру')}
        </button>
        {preview && (
          <>
            <p>
              {t('Визиты', 'Қабылдаулар')} · {preview.visits.length} / {t('Предложения', 'Ұсыныстар')} ·{' '}
              {preview.offers.length}
            </p>
            {preview.visits.map((v) => (
              <div className="item" key={v.visit_id}>
                <b>
                  {stamp(v.original.start)} · {t('Предоплата', 'Алдын ала төлем')} {money(v.prepaid)}
                </b>
                <p>
                  {t('Окна замены', 'Ауыстыру уақыты')} ·{' '}
                  {v.options.map((o) => stamp(o.start)).join(', ') || '—'}
                </p>
              </div>
            ))}
            <small>
              {t(
                'Демо · Закроем окна в тестовом расписании. Перенос требует согласия пациента.',
                'Демо · Сынақ кестесінде уақыт жабылады. Ауыстыруға пациенттің келісімі керек.',
              )}
            </small>
            <button
              disabled={busy || !(preview.visits.length + preview.offers.length)}
              onClick={() =>
                run(
                  async () => {
                    await api('/clinic/absences', { id: preview.id })
                    set(null)
                  },
                  t('Отсутствие зарегистрировано', 'Болмауы тіркелді'),
                )
              }
            >
              {t('Подтвердить отсутствие', 'Болмауын растау')}
            </button>
          </>
        )}
      </aside>
    </div>
  )
}
export default function Booking() {
  const { path } = useApp()
  const { data, reload } = useQuery<Home>(path.startsWith('/patient/') ? '/patient/offers' : null)
  const { data: rules } = useQuery<Record<string, Rule>>(
    path === '/clinic/settings' ? '/clinic/lab-rules' : null,
  )
  if (path === '/clinic/settings')
    return rules ? <RuleEditor key={rules['arai-lab'].expected_version} initial={rules['arai-lab']} /> : null
  if (path === '/clinic/queue') return <Queue />
  if (path === '/clinic/changes') return <Changes />
  if (!data) return null
  return path === '/patient/booking' ? <Lab home={data} /> : <Visits home={data} reload={reload} />
}
