export type Plan = {
  id: string;
  doctor: 'doctorA' | 'doctorB';
  clinic: 'clinicA' | 'clinicB';
  date: string;
  published: boolean;
  active: boolean;
  source: 'journalText' | 'prepareText';
  followUp: string;
  tasks: { id: string; title: 'journal' | 'prepare' | 'list'; time: string; day: string }[];
};

export function dailyPlans(day: string, plans: Plan[]) {
  const visible = plans.filter(plan => plan.active && plan.published);
  const tasks = visible.flatMap(plan => plan.tasks.filter(task => task.day === day)
    .map(task => ({ ...task, key: plan.id + '/' + task.id, plan })))
    .sort((a, b) => a.time.localeCompare(b.time));
  const next = visible.filter(plan => plan.followUp.slice(0, 10) > day)
    .sort((a, b) => a.followUp.localeCompare(b.followUp));
  return { tasks, next };
}

export function validTime(time: string) {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(time);
}

export function samplePlans(day: string): Plan[] {
  return [
    {
      id: 'central', doctor: 'doctorA', clinic: 'clinicA', date: '2026-12-10',
      published: true, active: true, source: 'journalText', followUp: '2026-12-19T10:00',
      tasks: [
        { id: 'morning', title: 'journal', time: '08:00', day },
        { id: 'evening', title: 'list', time: '19:00', day },
      ],
    },
    {
      id: 'north', doctor: 'doctorB', clinic: 'clinicB', date: '2026-12-09',
      published: true, active: true, source: 'prepareText', followUp: '2026-12-24T14:00',
      tasks: [{ id: 'noon', title: 'prepare', time: '13:00', day }],
    },
  ];
}
