import type { components } from '@/api/schema';

type Schemas = components['schemas'];
export type WaitlistEntry = Schemas['WaitlistEntry'];
export type CareTask = Schemas['Task'];
export type ServiceOption = Schemas['ServiceOption'];
export type FamilyMember = Schemas['FamilyMember'];

/** Предложение листа ожидания, на которое ещё можно ответить (6.3). */
export function activeOffer(entry: WaitlistEntry, now: number) {
  const offer = entry.offer;
  if (entry.status !== 'offered' || !offer || offer.status !== 'active') return null;
  return Date.parse(offer.expires_at) > now ? offer : null;
}

/** Записи очереди с действующим предложением, о которых ещё не сообщили (нейтральный баннер). */
export function offersToShow(entries: WaitlistEntry[], now: number, seen: ReadonlySet<string>) {
  return entries.filter((e) => {
    const offer = activeOffer(e, now);
    return offer !== null && !seen.has(offer.id);
  });
}

const OPEN = new Set(['active', 'awaiting_result']);

export type TaskGroup = { key: string; doctor: string; clinic: string; visitId: string; tasks: CareTask[] };

/**
 * «Сегодня» (6.2): задачи всех действующих планов на этот день и просроченные, по врачам.
 * Только текущие редакции опубликованных назначений — черновики сервер не отдаёт.
 */
export function todayGroups(tasks: CareTask[], day: string): TaskGroup[] {
  const visible = tasks.filter(
    (task) =>
      task.is_current &&
      (task.due_date === day ||
        (OPEN.has(task.status) && task.due_date < day) ||
        (task.status === 'completed' && task.marked_at?.slice(0, 10) === day)),
  );
  const groups = new Map<string, TaskGroup>();
  for (const task of visible) {
    const key = `${task.doctor_id}/${task.clinic_id}`;
    const group = groups.get(key) ?? {
      key, doctor: task.doctor_name, clinic: task.clinic_name, visitId: task.visit_id, tasks: [],
    };
    group.tasks.push(task);
    groups.set(key, group);
  }
  const rank = (task: CareTask) => (task.queue === 'overdue' ? 0 : task.status === 'completed' ? 2 : 1);
  for (const group of groups.values()) {
    group.tasks.sort((a, b) => rank(a) - rank(b) || a.due_date.localeCompare(b.due_date) || a.id.localeCompare(b.id));
  }
  return [...groups.values()].sort((a, b) => a.doctor.localeCompare(b.doctor));
}

/** Контрольный анализ (6.6): сначала дешевле, без цены — в конце («уточните у администратора»). */
export function compareOptions(options: ServiceOption[]): ServiceOption[] {
  const price = (o: ServiceOption) => (o.price === null ? Number.POSITIVE_INFINITY : Number(o.price));
  return [...options].sort(
    (a, b) =>
      price(a) - price(b) ||
      (a.starts[0] ?? '').localeCompare(b.starts[0] ?? '') ||
      a.branch_id.localeCompare(b.branch_id),
  );
}

/** Полных лет ребёнку по году рождения — для подписи «Амина · 8 лет». */
export function childAge(birthYear: number, today: Date): number {
  return Math.max(0, today.getFullYear() - birthYear);
}
