import type { components } from '../api/schema';

type Schemas = components['schemas'];
export type Intake = Schemas['Intake'];
export type IntakeInput = Schemas['IntakeInput'];
export type IntakeSummary = Schemas['IntakeSummary'];
export type SummaryItem = Schemas['SummaryItem'];
export type Section = SummaryItem['section'];

/** Черновик анкеты живёт только на телефоне; на сервер уходит то, что пациент отправил. */
export type IntakeForm = {
  goal: string;
  complaints: string;
  medications: string;
  noMedications: boolean;
  allergies: string;
  noAllergies: boolean;
  questions: string;
  aiConsent: boolean;
};

/** Файл анкеты: сначала загрузка в МИС (`POST /patient/uploads`), потом ссылка в анкете. */
export type IntakeFile = {
  key: string;
  name: string;
  status: 'uploading' | 'done' | 'failed';
  documentId?: string;
  /** Ошибка не исправится повтором (размер, тип) — файл можно только убрать. */
  final?: boolean;
};

export const SECTIONS: Section[] = [
  'goal', 'complaints', 'medications', 'allergies', 'questions', 'attachments',
];

export function emptyForm(): IntakeForm {
  return {
    goal: '', complaints: '', medications: '', noMedications: false,
    allergies: '', noAllergies: false, questions: '', aiConsent: false,
  };
}

export function formFrom(intake: Intake | undefined): IntakeForm {
  const a = intake?.answers;
  if (!a) return emptyForm();
  return {
    goal: a.goal,
    complaints: a.complaints ?? '',
    medications: a.medications ?? '',
    noMedications: a.no_medications ?? false,
    allergies: a.allergies ?? '',
    noAllergies: a.no_allergies ?? false,
    questions: a.questions ?? '',
    aiConsent: a.ai_consent ?? false,
  };
}

/** Тело отправки: отметка «нет» очищает поле, файлы — только загруженные. */
export function toInput(form: IntakeForm, files: IntakeFile[], version: number): IntakeInput {
  return {
    expected_version: version,
    goal: form.goal.trim(),
    complaints: form.complaints.trim(),
    medications: form.noMedications ? '' : form.medications.trim(),
    no_medications: form.noMedications,
    allergies: form.noAllergies ? '' : form.allergies.trim(),
    no_allergies: form.noAllergies,
    questions: form.questions.trim(),
    attachment_ids: files.flatMap((f) => (f.status === 'done' && f.documentId ? [f.documentId] : [])),
    ai_consent: form.aiConsent,
  };
}

export const MAX_FILES = 10;

/** «Отправить врачу» доступна, когда есть цель и все выбранные файлы уже в МИС. */
export function canSubmit(form: IntakeForm, files: IntakeFile[]): boolean {
  return (
    form.goal.trim().length > 0 &&
    files.length <= MAX_FILES &&
    files.every((f) => f.status === 'done')
  );
}

export type SectionView = { section: Section; items: SummaryItem[]; missing: boolean };

/** Сводка для врача по разделам в постоянном порядке; пропуски — отдельной пометкой. */
export function summarySections(summary: IntakeSummary): SectionView[] {
  return SECTIONS.flatMap((section) => {
    const items = summary.items.filter((i) => i.section === section);
    const missing = summary.missing.includes(section);
    return items.length || missing ? [{ section, items, missing }] : [];
  });
}

/** Полный ответ пациента для раздела — врач раскрывает его из строки сводки. */
export function answerOf(intake: Intake, section: Section): string | null {
  const a = intake.answers;
  if (!a) return null;
  switch (section) {
    case 'goal': return a.goal;
    case 'complaints': return a.complaints || null;
    case 'medications': return a.medications || null;
    case 'allergies': return a.allergies || null;
    case 'questions': return a.questions || null;
    default: return null;
  }
}
