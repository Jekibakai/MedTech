import { useState } from 'react'
import { CalendarDays, Check, ClipboardCheck, FileText, Mic, Plus, Send } from 'lucide-react'
import { useApp, money, useQuery, type T } from './core'
import { ShiftRequests } from './Demand'

type Result = {
  id: string
  version: number
  code: string | null
  collected: string
  method: string
  material: string
  lab: string
  result: string
  match: string
}
type Review = {
  id: string
  version: number
  status: string
  reason?: string
  answer?: string
  recheck?: 'order' | 'document'
  document_id: string
  document_version: number
  order_version: number
  line_id: string
  document: Result
  match: string
  method: string
  price: number | null
}
type Line = {
  id: string
  price: number | null
  paid: number
  method: string
  new_only: boolean
  documents: Result[]
  review: Review | null
  status: string
}
type Plan = {
  lines: Line[]
  doctor_id: string
  order_id: string
  order_version: number
  total: number | null
  remaining: number | null
  potential: number | null
  history: {
    status: string
    line_id: string
    document_id: string
    document_version: number
    at: string
    reason: string
    after: number | null
  }[]
}
type Channel = 'call' | 'message' | 'internal'
type Task = {
  id: string
  version: number
  status: string
  due?: string
  channel?: Channel
  title?: string
  hint?: string
  suggested_day?: string
  suggestion?: string
  published: boolean
  recipient: string
  quotes: { id: number; start: number; text: string }[]
  visit_id: string
  linked_to?: string
  overdue: boolean
  history: { at: string; action: string; reason: string }[]
}
type Episode = {
  id: string
  start: string
  now: string
  name: string
  draft_id: string | null
  status: string
  messages: { id: string; due: string; title: string }[]
  protocol: { label: string; value: string }[]
}
type Tasks = { tasks: Task[]; visits: Episode[] }

function label(t: T, id: string) {
  const terms: Record<string, [string, string]> = {
    blood: ['Общий анализ крови', 'Жалпы қан талдауы'],
    glucose: ['Глюкоза', 'Глюкоза'],
    panel: ['Биохимический профиль', 'Биохимиялық профиль'],
    open: ['К проверке', 'Тексеруге'],
    accepted: ['Подходит', 'Жарамды'],
    submitted: ['У врача', 'Дәрігерде'],
    repeat: ['Нужен новый анализ', 'Жаңа талдау қажет'],
    clarification: ['Нужны сведения', 'Мәлімет қажет'],
    changed: ['Версия изменилась', 'Нұсқа өзгерді'],
    candidate: ['Данные совпадают', 'Деректер сәйкес'],
    manual: ['Нет кода исследования', 'Зерттеу коды жоқ'],
    method: ['Другой метод', 'Басқа әдіс'],
    call: ['Звонок', 'Қоңырау'],
    message: ['Сообщение', 'Хабарлама'],
    internal: ['Внутренняя задача', 'Ішкі тапсырма'],
    scheduled: ['Запланировано', 'Жоспарланды'],
    in_progress: ['В работе', 'Орындалуда'],
    done: ['Выполнено', 'Орындалды'],
    cancelled: ['Отменено', 'Бас тартылды'],
    draft: ['Черновик', 'Жоба'],
    linked: ['Связано', 'Байланыстырылды'],
    rejected: ['Отклонено', 'Қабылданбады'],
    time: ['Уточните время и канал', 'Уақыт пен байланыс тәсілін нақтылаңыз'],
    condition: ['Условие без срока. Укажите время проверки', 'Мерзімі жоқ шарт. Тексеру уақытын таңдаңыз'],
    conflict: ['Названы две даты. Выберите одну', 'Екі күн аталды. Бірін таңдаңыз'],
    speaker: ['Уточните, кто говорил', 'Сөйлеген адамды нақтылаңыз'],
    finish: ['Завершить', 'Аяқтау'],
    reschedule: ['Перенести', 'Уақытын ауыстыру'],
    cancel: ['Отменить', 'Бас тарту'],
  }
  return terms[id] ? t(...terms[id]) : id
}

function stamp(date: string) {
  return date.slice(8, 10) + '.' + date.slice(5, 7) + '.' + date.slice(0, 4) + ' · ' + date.slice(11, 16)
}
function price(t: T, value: number | null) {
  return value == null ? t('Сумму уточнит клиника', 'Соманы клиника нақтылайды') : money(value)
}
function Status({ id }: { id: string }) {
  const { t } = useApp()
  const variant = ['accepted', 'done'].includes(id)
    ? 'green'
    : ['method', 'manual', 'repeat', 'changed', 'clarification', 'draft'].includes(id)
      ? 'amber'
      : ''
  return <span className={'badge ' + variant}>{label(t, id)}</span>
}

function Document({ doc }: { doc: Result }) {
  const { t } = useApp()
  return (
    <details className="small">
      <summary style={{ cursor: 'pointer' }}>
        {t('Посмотреть результат', 'Нәтижені көру')} · {doc.id} v{doc.version}
      </summary>
      <p>
        {doc.lab} · {stamp(doc.collected)} · {doc.code || '—'} / {doc.method} / {doc.material}
      </p>
      <strong>{doc.result}</strong>
    </details>
  )
}

function PlanCard({ plan }: { plan: Plan }) {
  const { t, api, run, busy, go } = useApp()
  const [chosen, setChosen] = useState<Record<string, string>>({})
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [consent, setConsent] = useState(false)
  const canChoose = (line: Line) =>
    ['open', 'clarification', 'changed'].includes(line.status) && !line.new_only
  const pairs = plan.lines
    .filter((line) => canChoose(line) && chosen[line.id])
    .flatMap((line) => {
      const doc = line.documents.find((d) => d.id === chosen[line.id])
      return doc
        ? [
            {
              line_id: line.id,
              document_id: doc.id,
              document_version: doc.version,
              answer: answers[line.id]?.trim() || '',
              expected_version: line.review?.version ?? 0,
            },
          ]
        : []
    })
  const incomplete = pairs.some((p) =>
    plan.lines.some(
      (l) =>
        l.id === p.line_id &&
        l.status === 'clarification' &&
        l.review?.document_id === p.document_id &&
        !p.answer,
    ),
  )
  function send() {
    run(
      async () => {
        await api('/patient/reuse', {
          doctor_id: plan.doctor_id,
          order_id: plan.order_id,
          order_version: plan.order_version,
          pairs,
          consent,
        })
        setChosen({})
        setConsent(false)
        setAnswers({})
      },
      t('Отправлено врачу', 'Дәрігерге жіберілді'),
    )
  }
  return (
    <div className="grid">
      <section className="card stack">
        <div className="between">
          <h2>{t('Прошлые результаты', 'Бұрынғы нәтижелер')}</h2>
          <span className="badge">
            {t('Назначение', 'Тағайындау')} · v{plan.order_version}
          </span>
        </div>
        <p className="muted">
          {t(
            'Выберите документы для проверки. Заменить назначенное исследование может только врач.',
            'Тексеру үшін құжаттарды таңдаңыз. Тағайындалған зерттеуді тек дәрігер ауыстыра алады.',
          )}
        </p>
        {plan.lines.map((line) => (
          <div className="item stack" key={line.id}>
            <div className="between">
              <h3>{label(t, line.id)}</h3>
              <strong>{price(t, line.price)}</strong>
            </div>
            <div className="row">
              {line.new_only ? (
                <span className="badge">{t('Только новое исследование', 'Тек жаңа зерттеу')}</span>
              ) : (
                <Status id={line.status} />
              )}
              <span className="muted small">
                {t('Метод', 'Әдіс')} · {line.method}
              </span>
              {line.paid > 0 && (
                <span>
                  {t('Оплачено', 'Төленді')} · {money(line.paid)}
                </span>
              )}
            </div>
            {line.review && (
              <div className="small">
                {line.review.document_id} v{line.review.document_version}
                {line.review.reason && <p>Дана Омарова · {line.review.reason}</p>}
              </div>
            )}
            {line.status === 'repeat' && (
              <button className="secondary" onClick={() => go('/patient/booking')}>
                {t('Подобрать время', 'Уақыт таңдау')}
              </button>
            )}
            {line.status === 'changed' && (
              <p className="notice">
                {t(
                  'Нужна повторная проверка документа или назначения.',
                  'Құжатты немесе тағайындауды қайта тексеру қажет.',
                )}
              </p>
            )}
            {canChoose(line) &&
              line.documents.map((doc) => (
                <div key={doc.id}>
                  <label className="row">
                    <input
                      type="checkbox"
                      checked={chosen[line.id] === doc.id}
                      onChange={(event) => {
                        setChosen({ ...chosen, [line.id]: event.target.checked ? doc.id : '' })
                        setConsent(false)
                      }}
                    />
                    {doc.lab} · {stamp(doc.collected)} · {doc.method}
                    <Status id={doc.match} />
                  </label>
                  <Document doc={doc} />
                </div>
              ))}
            {line.status === 'clarification' && (
              <label>
                {t('Ответ врачу или другой документ', 'Дәрігерге жауап не басқа құжат')}
                <input
                  value={answers[line.id] || ''}
                  maxLength={500}
                  onChange={(e) => setAnswers({ ...answers, [line.id]: e.target.value })}
                />
              </label>
            )}
          </div>
        ))}
      </section>
      <aside className="stack">
        <section className="card stack">
          <h2>{t('Осталось оплатить', 'Төлеуге қалды')}</h2>
          <strong className="metric">{price(t, plan.remaining)}</strong>
          <div className="between">
            <span>{t('Стоимость набора', 'Жиынтық құны')}</span>
            <b>{price(t, plan.total)}</b>
          </div>
          <div className="between">
            <span>{t('Уже оплачено', 'Төленді')}</span>
            <b>{money(plan.lines.reduce((a, b) => a + b.paid, 0))}</b>
          </div>
          {!!plan.potential && (
            <p className="notice">
              {t('Возможная экономия до', 'Ықтимал үнем')} <strong>{money(plan.potential)}</strong>
            </p>
          )}
          <button className="secondary" onClick={() => go('/patient/booking')}>
            {t('Перейти к записи', 'Жазылуға өту')}
          </button>
        </section>
        <section className="card stack">
          <h3>{t('Передача документов', 'Құжаттарды беру')}</h3>
          <p>Дана Омарова · Арай</p>
          {!pairs.length && <span className="muted">{t('Документы не выбраны', 'Құжаттар таңдалмады')}</span>}
          {pairs.map((p) => (
            <div key={p.line_id} className="row small">
              <FileText size={16} />
              {label(t, p.line_id)} · {p.document_id} v{p.document_version}
            </div>
          ))}
          <label className="row">
            <input
              type="checkbox"
              checked={consent}
              disabled={!pairs.length}
              onChange={(e) => setConsent(e.target.checked)}
            />
            {t(
              'Разрешаю врачу проверить выбранные версии',
              'Дәрігерге таңдалған нұсқаларды тексеруге рұқсат беремін',
            )}
          </label>
          {incomplete && (
            <span className="small">{t('Заполните ответ врачу', 'Дәрігерге жауап беріңіз')}</span>
          )}
          <button onClick={send} disabled={!pairs.length || !consent || busy || incomplete}>
            <Send size={16} />
            {t('Передать врачу', 'Дәрігерге жіберу')}
          </button>
        </section>
        {!!plan.history.length && (
          <section className="card stack">
            <h3>{t('История решений', 'Шешімдер тарихы')}</h3>
            {plan.history.map((h, i) => (
              <div key={i} className="small">
                <Status id={h.status} /> {label(t, h.line_id)} · {h.document_id} v{h.document_version}
                <p>Дана Омарова · {stamp(h.at)}</p>
                <p>{h.reason}</p>
                <b>{price(t, h.after)}</b>
              </div>
            ))}
          </section>
        )}
      </aside>
    </div>
  )
}

function PatientPlan() {
  const { t } = useApp()
  const { data: plan, loading } = useQuery<Plan>('/patient/reuse')
  const { data: tasks } = useQuery<Task[]>('/patient/commitments')
  return (
    <div className="stack">
      {loading && !plan && <p role="status">{t('Загружаем план…', 'Жоспар жүктелуде…')}</p>}
      {!!tasks?.length && (
        <section className="card stack">
          <h2>{t('Договорённости с врачом', 'Дәрігермен келісімдер')}</h2>
          {tasks.map((task) => (
            <div className="between" key={task.id}>
              <strong>{task.title}</strong>
              {task.due && stamp(task.due)} · {task.channel && label(t, task.channel)}{' '}
              <Status id={task.status} />
            </div>
          ))}
        </section>
      )}
      {plan &&
        (plan.lines.length ? (
          <PlanCard
            key={JSON.stringify([
              plan.order_version,
              plan.lines.map((l) => [
                l.id,
                l.status,
                l.review?.version,
                l.documents.map((d) => [d.id, d.version]),
              ]),
            ])}
            plan={plan}
          />
        ) : (
          <p className="card">{t('Нет назначений для сверки', 'Салыстыруға тағайындаулар жоқ')}</p>
        ))}
    </div>
  )
}

function DecisionCard({ review }: { review: Review }) {
  const { t, api, run, busy } = useApp()
  const [reason, setReason] = useState('')
  const [action, setAction] = useState('')
  function decide() {
    run(
      async () => {
        await api('/doctor/reuse/' + review.id + '/decision', {
          action,
          reason,
          expected_version: review.version,
        })
      },
      t('Решение опубликовано', 'Шешім жарияланды'),
    )
  }
  return (
    <div className="item stack">
      <div className="between">
        <h3>
          {label(t, review.line_id)} · {price(t, review.price)}
        </h3>
        <Status id={review.match} />
      </div>
      <div className="small">
        {t('Алия · Назначение', 'Әлия · Тағайындау')} v{review.order_version} · {review.method}
        <p>
          {review.document.lab} · {stamp(review.document.collected)} · {review.document.method}
        </p>
        <Document doc={review.document} />
      </div>
      {review.answer && <p className="notice">{review.answer}</p>}
      {review.recheck && (
        <p className="notice">
          {review.recheck === 'order'
            ? t(
                'Назначение изменилось. Проверьте новую версию.',
                'Тағайындау өзгерді. Жаңа нұсқаны тексеріңіз.',
              )
            : t('Результат изменился. Нужна повторная проверка.', 'Нәтиже өзгерді. Қайта тексеру қажет.')}
        </p>
      )}
      {review.match !== 'candidate' && (
        <p className="notice">
          {t('Сверьте вручную. Совпадение не подтверждено.', 'Қолмен салыстырыңыз. Сәйкестік расталмады.')}
        </p>
      )}
      <label>
        {t('Решение по строке', 'Жол бойынша шешім')}
        <select value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">{t('Выберите решение', 'Шешімді таңдаңыз')}</option>
          <option value="accept">{label(t, 'accepted')}</option>
          <option value="repeat">{label(t, 'repeat')}</option>
          <option value="clarify">{label(t, 'clarification')}</option>
        </select>
      </label>
      <label>
        {t('Основание или вопрос пациенту', 'Негіздеме немесе пациентке сұрақ')}
        <textarea rows={2} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
      </label>
      <button disabled={busy || !reason.trim() || !action} onClick={decide}>
        <Check size={16} />
        {t('Опубликовать решение', 'Шешімді жариялау')}
      </button>
    </div>
  )
}

function TaskEditor({ visit, task, existing }: { visit: Episode; task?: Task; existing: Task[] }) {
  const { api, t, run, busy } = useApp()
  const [title, setTitle] = useState(
    task?.title ??
      (!task
        ? ''
        : task.suggestion === 'write'
          ? t('Написать пациенту', 'Пациентке жазу')
          : t('Связаться с пациентом', 'Пациентке хабарласу')),
  )
  const [day, setDay] = useState(task?.due?.slice(0, 10) || task?.suggested_day || '')
  const [time, setTime] = useState(task?.due?.slice(11, 16) || '')
  const [channel, setChannel] = useState<Channel | ''>(task?.channel ?? '')
  const [published, setPublished] = useState(task?.published || false)
  const [target, setTarget] = useState('')
  const choices = existing.filter(
    (other) => other.visit_id === visit.id && ['scheduled', 'in_progress'].includes(other.status),
  )
  const due = day + 'T' + time + ':00+05:00'
  const past = !!day && !!time && due <= visit.now
  const disabled = busy || !title.trim() || !day || !time || !channel || past
  const duplicate = choices.find(
    (item) =>
      item.title?.toLowerCase() === title.trim().toLowerCase() &&
      item.due === due &&
      item.channel === channel,
  )
  function submit(action: string) {
    run(
      async () => {
        const fields = { title, due, channel, published }
        if (task) {
          await api('/doctor/commitments/' + task.id + '/actions', {
            action,
            expected_version: task.version,
            ...(['edit', 'confirm'].includes(action) && { fields }),
            ...(action === 'link' && { target_id: target }),
          })
        } else {
          await api('/doctor/commitments', { visit_id: visit.id, ...fields })
          setTitle('')
          setDay('')
          setTime('')
          setChannel('')
          setPublished(false)
        }
      },
      t('Изменения сохранены', 'Өзгерістер сақталды'),
    )
  }
  return (
    <div className="item stack">
      {task && (
        <>
          <div className="between">
            <Status id="draft" />
            <span className="muted small">Angime · {t('локально', 'жергілікті')}</span>
          </div>
          {task.quotes.map((q) => (
            <div key={q.id}>
              <div className="muted small">
                #{q.id + 1} · {Math.floor(q.start / 60)}:{String(Math.floor(q.start % 60)).padStart(2, '0')}
              </div>
              <strong>«{q.text}»</strong>
            </div>
          ))}
          {task.hint && <p className="notice">{label(t, task.hint)}</p>}
        </>
      )}
      <div className="small">
        {t('Исполнитель', 'Орындаушы')} · Дана Омарова
        <br />
        {t('Пациент', 'Пациент')} · {visit.name}
      </div>
      <label>
        {t('Действие', 'Әрекет')}
        <input value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <div className="fields">
        <label>
          {t('Дата', 'Күн')}
          <input
            type="date"
            value={day}
            min={visit.now.slice(0, 10)}
            aria-invalid={past}
            onChange={(e) => setDay(e.target.value)}
          />
        </label>
        <label>
          {t('Время', 'Уақыт')} · UTC+5
          <input type="time" value={time} aria-invalid={past} onChange={(e) => setTime(e.target.value)} />
        </label>
        <label>
          {t('Способ связи', 'Байланыс тәсілі')}
          <select
            value={channel}
            onChange={(e) => {
              setChannel(e.target.value as Channel)
              if (e.target.value === 'internal') setPublished(false)
            }}
          >
            <option value="">{t('Выберите', 'Таңдаңыз')}</option>
            {['call', 'message', 'internal'].map((key) => (
              <option key={key} value={key}>
                {label(t, key)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {past && <p role="alert">{t('Выберите время в будущем.', 'Алдағы уақытты таңдаңыз.')}</p>}
      <label className="row">
        <input
          type="checkbox"
          checked={published}
          disabled={channel === 'internal'}
          onChange={(e) => setPublished(e.target.checked)}
        />
        {t('Показать пациенту после подтверждения', 'Растағаннан кейін пациентке көрсету')}
      </label>
      {duplicate && <a href={'#task-' + duplicate.id}>{t('Такая задача уже есть', 'Мұндай тапсырма бар')}</a>}
      <div className="row">
        <button disabled={!!disabled || !!duplicate} onClick={() => submit('confirm')}>
          <Plus size={16} />
          {t('Создать задачу', 'Тапсырма құру')}
        </button>
        {task && (
          <>
            <button className="secondary" disabled={!!disabled} onClick={() => submit('edit')}>
              {t('Сохранить правку', 'Өзгерісті сақтау')}
            </button>
            <button className="link" disabled={busy} onClick={() => submit('reject')}>
              {t('Отклонить', 'Қабылдамау')}
            </button>
          </>
        )}
      </div>
      {task && (!!choices.length || !!visit.messages.length) && (
        <details>
          <summary>
            {t('Связать с задачей или сообщением', 'Тапсырмамен не хабарламамен байланыстыру')}
          </summary>
          <div className="stack">
            <label>
              {t('Задача', 'Тапсырма')}
              <select value={target} onChange={(e) => setTarget(e.target.value)}>
                <option value="">{t('Выберите задачу', 'Тапсырманы таңдаңыз')}</option>
                {choices.map((other) => (
                  <option value={other.id} key={other.id}>
                    {other.title} · {other.due && stamp(other.due)}
                  </option>
                ))}
                {visit.messages.map((other) => (
                  <option value={other.id} key={other.id}>
                    {label(t, 'message')} · {stamp(other.due)}
                  </option>
                ))}
              </select>
            </label>
            <button className="secondary" disabled={!target || busy} onClick={() => submit('link')}>
              {t('Связать', 'Байланыстыру')}
            </button>
          </div>
        </details>
      )}
    </div>
  )
}

function TaskItem({ task }: { task: Task }) {
  const { api, t, run, busy } = useApp()
  const [action, setAction] = useState('')
  const [reason, setReason] = useState('')
  const [due, setDue] = useState('')
  function update(verb: string) {
    run(
      async () => {
        await api('/doctor/commitments/' + task.id + '/actions', {
          expected_version: task.version,
          action: verb,
          ...(verb !== 'start' && { reason }),
          ...(verb === 'reschedule' && { due: due + ':00+05:00' }),
        })
      },
      t('Задача обновлена', 'Тапсырма жаңартылды'),
    )
  }
  return (
    <div className="item stack" id={'task-' + task.id}>
      <div className="between">
        <strong>{task.title}</strong>
        <Status id={task.status} />
      </div>
      <div className="small">
        {task.recipient} · {task.channel && label(t, task.channel)} · {task.due && stamp(task.due)}
        <p>
          {task.published ? t('Видно пациенту', 'Пациентке көрінеді') : t('Только врачу', 'Тек дәрігерге')}
        </p>
      </div>
      {task.overdue && <span className="badge red">{t('Просрочено', 'Мерзімі өтті')}</span>}
      {['scheduled', 'in_progress'].includes(task.status) && (
        <>
          <div className="row">
            {task.status === 'scheduled' && (
              <button disabled={busy} onClick={() => update('start')}>
                {t('Взять в работу', 'Жұмысқа алу')}
              </button>
            )}
            {['finish', 'reschedule', 'cancel'].map((verb) => (
              <button
                key={verb}
                className="secondary"
                onClick={() => setAction(action === verb ? '' : verb)}
                aria-pressed={action === verb}
              >
                {label(t, verb)}
              </button>
            ))}
          </div>
          {action && (
            <>
              {action === 'reschedule' && (
                <label>
                  {t('Новый срок', 'Жаңа мерзім')} · UTC+5
                  <input type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
                </label>
              )}
              <label>
                {action === 'finish' ? t('Итог', 'Нәтиже') : t('Основание', 'Негіздеме')}
                <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
              </label>
              <button
                disabled={busy || !reason.trim() || (action === 'reschedule' && !due)}
                onClick={() => update(action)}
              >
                {t('Подтвердить', 'Растау')} · {label(t, action)}
              </button>
            </>
          )}
        </>
      )}
      {!!task.history.filter((h) => h.reason).length && (
        <details className="small">
          <summary>{t('История действий', 'Әрекеттер тарихы')}</summary>
          {task.history
            .filter((h) => h.reason)
            .map((h, i) => (
              <p key={i}>
                {stamp(h.at)} · Дана Омарова · {h.reason}
              </p>
            ))}
        </details>
      )}
    </div>
  )
}

function TasksList({ tasks }: { tasks: Task[] }) {
  const { t, go, path } = useApp()
  const active = tasks.filter((r) => !['rejected', 'draft', 'linked'].includes(r.status))
  return (
    <section className="card stack">
      <div className="between">
        <h2>{t('Поручения', 'Тапсырмалар')}</h2>
        <span className="badge">{active.length}</span>
      </div>
      {!active.length && (
        <p className="muted">{t('Нет подтверждённых поручений', 'Расталған тапсырмалар жоқ')}</p>
      )}
      {active.map((row) => (
        <TaskItem key={row.id + row.version} task={row} />
      ))}
      {tasks
        .filter((r) => r.status === 'linked')
        .map((r) =>
          r.linked_to?.startsWith('message-') ? (
            <button key={r.id} className="link" onClick={() => go('/doctor/visits/' + r.visit_id)}>
              {t('Связанное сообщение', 'Байланысты хабарлама')}
            </button>
          ) : (
            <a key={r.id} href={'#task-' + r.linked_to}>
              {t('Связанная задача', 'Байланысты тапсырма')}
            </a>
          ),
        )}
      {path === '/doctor/tasks' &&
        [...new Set(tasks.filter((r) => r.status === 'draft').map((r) => r.visit_id))].map((id) => (
          <button className="secondary" key={id} onClick={() => go('/doctor/visits/' + id)}>
            {t('Проверить черновики', 'Жобаларды тексеру')}
          </button>
        ))}
    </section>
  )
}

function DoctorVisit() {
  const { path, t, api, go, busy, run } = useApp()
  const visitId = path.split('/').at(-1) || ''
  const { data, loading } = useQuery<Tasks>('/doctor/commitments?visit_id=' + encodeURIComponent(visitId))
  const [generated, setGenerated] = useState(false)
  const visit = data?.visits[0]
  if (!data || !visit)
    return loading ? <p role="status">{t('Открываем приём…', 'Қабылдау жүктелуде…')}</p> : null
  const drafts = data.tasks.filter((row) => row.status === 'draft')
  function process(episode: Episode) {
    run(
      async () => {
        await api('/doctor/visits/' + encodeURIComponent(episode.id) + '/commitments/preview', {
          draft_id: episode.draft_id,
        })
        setGenerated(true)
      },
      t('Расшифровка проверена', 'Мәтін тексерілді'),
    )
  }
  return (
    <div className="grid">
      <div className="stack">
        <section className="card stack">
          <div className="between">
            <h2>{visit.name}</h2>
            <span className="badge">{stamp(visit.start)}</span>
          </div>
          {!!visit.protocol.length && (
            <details>
              <summary>{t('Черновик протокола', 'Хаттама жобасы')}</summary>
              {visit.protocol.map((field) => (
                <div key={field.label}>
                  <b>{field.label}</b>
                  <p>{field.value}</p>
                </div>
              ))}
            </details>
          )}
          {visit.messages.map((message) => (
            <div className="notice" key={message.id}>
              <strong>
                {t('Отложенное сообщение', 'Кейін жіберілетін хабарлама')} · {stamp(message.due)}
              </strong>
              <p>{message.title}</p>
            </div>
          ))}
          <details open>
            <summary>
              <strong>{t('Договорённости', 'Келісімдер')}</strong>
            </summary>
            <div className="stack" style={{ marginTop: 16 }}>
              {visit.draft_id ? (
                <>
                  <p className="muted">
                    {t(
                      'В демо есть согласие на запись, хранение и расшифровку. Внешние сервисы не используются.',
                      'Демода жазуға, сақтауға және мәтінге айналдыруға келісім бар. Сыртқы сервистер қолданылмайды.',
                    )}
                  </p>
                  <button disabled={busy} onClick={() => process(visit)}>
                    <Mic size={16} />
                    {t('Разобрать расшифровку', 'Мәтінді талдау')}
                  </button>
                </>
              ) : (
                <p className="notice">
                  {t(
                    'Разрешённой расшифровки нет. Создайте задачу вручную.',
                    'Рұқсат етілген мәтін жоқ. Тапсырманы қолмен құрыңыз.',
                  )}
                </p>
              )}
              {generated && !drafts.length && <p>{t('Новых черновиков нет', 'Жаңа жобалар жоқ')}</p>}
              {drafts.map((task) => (
                <TaskEditor key={task.id + task.version} task={task} visit={visit} existing={data.tasks} />
              ))}
            </div>
          </details>
          <details open={!visit.draft_id}>
            <summary>{t('Создать задачу вручную', 'Тапсырманы қолмен құру')}</summary>
            <TaskEditor visit={visit} existing={data.tasks} />
          </details>
          {visit.status === 'in_progress' && (
            <details>
              <summary>{t('Завершить приём', 'Қабылдауды аяқтау')}</summary>
              <p>
                {t(
                  'Черновики не публикуются. Непроверенные поручения не будут созданы.',
                  'Жобалар жарияланбайды. Тексерілмеген тапсырмалар құрылмайды.',
                )}
              </p>
              <button
                disabled={busy}
                onClick={() =>
                  run(
                    async () => {
                      await api('/doctor/visits/' + encodeURIComponent(visit.id) + '/commitments/finish', {
                        expected_status: visit.status,
                      })
                    },
                    t('Приём завершён', 'Қабылдау аяқталды'),
                  )
                }
              >
                {t('Подтвердить завершение', 'Аяқтауды растау')}
              </button>
            </details>
          )}
          {visit.status === 'completed' && (
            <span className="badge green">{t('Приём завершён', 'Қабылдау аяқталды')}</span>
          )}
          <button className="secondary" onClick={() => go('/doctor/tasks')}>
            {t('Вернуться к списку', 'Тізімге оралу')}
          </button>
        </section>
      </div>
      <TasksList tasks={data.tasks} />
    </div>
  )
}

function DoctorTasks() {
  const { t, go } = useApp()
  const { data: reviews } = useQuery<Review[]>('/doctor/reuse')
  const { data } = useQuery<Tasks>('/doctor/commitments')
  const queue = reviews?.filter((r) => r.status === 'submitted')
  return (
    <div className="grid">
      <div className="stack">
        <section className="card stack">
          <h2>{t('Сегодня на приёме', 'Бүгінгі қабылдау')}</h2>
          {data && !data.visits.length && (
            <p className="muted">{t('Сегодня приёмов нет', 'Бүгін қабылдау жоқ')}</p>
          )}
          {data?.visits.map((visit) => (
            <div className="between" key={visit.id}>
              <div className="row">
                <CalendarDays size={18} />
                <b>{visit.start.slice(11, 16)}</b>
                {visit.name}
              </div>
              <button onClick={() => go('/doctor/visits/' + visit.id)}>
                {t('Открыть приём', 'Қабылдауды ашу')}
              </button>
            </div>
          ))}
        </section>
        <section className="card stack">
          <div className="between">
            <h2>{t('Проверка результатов', 'Нәтижелерді тексеру')}</h2>
            <span className="badge">{queue?.length ?? '…'}</span>
          </div>
          {queue && !queue.length && (
            <div className="row muted">
              <ClipboardCheck size={18} />
              {t('Нет новых запросов', 'Жаңа сұраулар жоқ')}
            </div>
          )}
          {queue?.map((r) => (
            <DecisionCard review={r} key={r.id + r.version} />
          ))}
        </section>
        <ShiftRequests />
      </div>
      {data && <TasksList tasks={data.tasks} />}
    </div>
  )
}

export default function Clinical() {
  const { path } = useApp()
  if (path === '/patient/plan') return <PatientPlan />
  if (path === '/doctor/tasks') return <DoctorTasks />
  return <DoctorVisit key={path} />
}
