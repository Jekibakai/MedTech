import type { Case, Language, Task, Topic } from './types';

export const date = (value: string) => value.slice(0,10).split('-').reverse().join('.');
export const when = (value: string) => date(value)+' · '+value.slice(11,16);
export const money = (value: string | null | undefined,t:Language) => value != null && value.trim() && Number.isFinite(Number(value))
  ? Number(value).toLocaleString('ru-RU')+' ₸' : t('Цена у регистратора','Бағаны тіркеушіден сұраңыз');
export function dayOffset(value:string, count:number) {
  const parsed=new Date(value+"T00:00:00Z");
  parsed.setUTCDate(parsed.getUTCDate()+count);
  return parsed.toISOString().slice(0,10);
}
export function taskLabel(task:Task,t:Language) {
  if (task.status==='pending_review') return t("Ожидает проверки врача","Дәрігер тексереді");
  if (task.status==='completed') return t("Выполнено","Орындалды");
  if (task.is_current===false) return t("Предыдущая версия","Алдыңғы нұсқа");
  if (task.status==='clarification') return t("Нужно уточнение","Нақтылау қажет");
  if (task.status==='awaiting_result') return t("Ждём результат","Нәтиже күтілуде");
  if (task.days_left<0) return t("Срок прошёл","Мерзімі өтті");
  if (task.days_left===0) return t("Сегодня","Бүгін");
  return t("Осталось дней — "+task.days_left, task.days_left+" күн қалды");
}
export const topicName=(topic:Topic,t:Language)=>({
  recommendation:t("Рекомендации после приёма","Қабылдаудан кейінгі кеңестер"),
  prescription:t("Уточнение назначения","Тағайындауды нақтылау"),
  result:t("Результат анализа","Талдау нәтижесі"),
  change:t("Изменение назначения","Тағайындауды өзгерту")
}[topic]);
export const caseLabel=(status:Case["status"],t:Language)=>({
  new:t("Новое","Жаңа"),in_progress:t("На рассмотрении","Қаралуда"),waiting_patient:t("Ждём пациента","Пациентті күтеміз"),resolved:t("Решено","Шешілді")
}[status]);
