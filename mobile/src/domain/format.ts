/**
 * Форматирование дат и сумм без Intl: Hermes на Android поддерживает локали kk/ru не везде.
 * Время берётся из строки МИС как есть — это местное время клиники, а не телефона.
 */

/** «2026-12-16» → «16.12.2026»; нераспознанное значение возвращается без изменений. */
export function formatDate(value: string | null | undefined): string | null {
  if (!value) return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  return match ? `${match[3]}.${match[2]}.${match[1]}` : value;
}

/** «2026-12-16T10:30:00+05:00» → «10:30». */
export function formatTime(value: string): string {
  const match = /T(\d{2}):(\d{2})/.exec(value);
  return match ? `${match[1]}:${match[2]}` : value;
}

/** «2026-12-16T10:30:00+05:00» → «16.12.2026, 10:30». */
export function formatDateTime(value: string): string {
  return `${formatDate(value)}, ${formatTime(value)}`;
}

/** Десятичная строка МИС «12500.00» → «12 500 ₸»; знак сохраняется. */
export function formatMoney(value: string | null | undefined): string | null {
  if (value === null || value === undefined || value === '') return null;
  const match = /^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(value);
  if (!match) return value;
  const [, sign, whole, fraction] = match;
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  const cents = fraction && Number(fraction) !== 0 ? `,${fraction.padEnd(2, '0')}` : '';
  return `${sign === '-' ? '−' : ''}${grouped}${cents} ₸`;
}

/** Дата в формате API (YYYY-MM-DD) в местном времени телефона. */
export function isoDate(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function addDays(date: Date, days: number): Date {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}
