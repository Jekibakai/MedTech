import { useQueryClient } from '@tanstack/react-query';
import { randomUUID } from 'expo-crypto';
import { useLocalSearchParams } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';

import { ApiError } from '@/api/errors';
import { formatDateTime } from '@/domain/format';
import { isUpcoming, usePatient, useVisit, type PatientScope, type Visit } from '@/patient/data';
import {
  fetchIntake, intakeKey, isFinalUploadError, pickFiles, submitIntake, uploadFile, useIntake, type PickedFile,
} from '@/patient/intakeApi';
import {
  canSubmit, formFrom, MAX_FILES, toInput, type Intake, type IntakeFile, type IntakeForm,
} from '@/patient/intakeForm';
import { isUncertain } from '@/patient/safeSubmit';
import { Chips, QueryState } from '@/patient/ui';
import { AppText, Button, Card, Field, InfoRow, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors, spacing } from '@/ui/theme';

export default function IntakeScreen() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const { t } = useTranslation();
  const patient = usePatient();
  if (!patient.has('visits') || typeof id !== 'string' || !id.trim()) return <Notice text={t('patient.noAccess')} />;
  return <VisitForm key={id} id={id} />;
}

function VisitForm({ id }: { id: string }) {
  const { t } = useTranslation();
  const patient = usePatient();
  const visit = useVisit(patient, id);
  const intake = useIntake(patient, id);
  return (
    <Screen>
      <QueryState query={visit}>
        {(v) => v.id === id && isUpcoming(v) ? (
          <QueryState query={intake}>
            {/* Форма строится один раз: после 409 черновик пациента остаётся на экране. */}
            {(data) => <Form visit={v} intake={data} patient={patient} />}
          </QueryState>
        ) : <Notice text={t('extra.closed')} />}
      </QueryState>
    </Screen>
  );
}

/** Отметка «да/нет» — для диктора это чекбокс, а не группа из одной радиокнопки. */
function Toggle({ label, detail, value, onChange }: {
  label: string; detail: string; value: boolean; onChange: (value: boolean) => void;
}) {
  return (
    <Pressable accessibilityRole="checkbox" accessibilityState={{ checked: value }} aria-checked={value}
      accessibilityLabel={`${label} · ${detail}`} onPress={() => onChange(!value)}
      style={({ pressed }) => [styles.toggle, value && styles.toggleOn, pressed && styles.pressed]}>
      <Ionicons aria-hidden name={value ? 'checkbox' : 'square-outline'} size={22}
        color={value ? colors.primary : colors.textMuted} />
      <View style={styles.toggleText}>
        <AppText>{label}</AppText>
        <AppText variant="caption" muted>{detail}</AppText>
      </View>
    </Pressable>
  );
}

function sentText(t: (key: 'extra.intakeSent', o: { date: string }) => string, at: string | null | undefined) {
  return at ? t('extra.intakeSent', { date: formatDateTime(at) }) : null;
}

function Form({ visit, intake, patient }: { visit: Visit; intake: Intake; patient: PatientScope }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<IntakeForm>(() => formFrom(intake));
  const [files, setFiles] = useState<IntakeFile[]>(() => intake.attachments.map((a) => ({
    key: a.document_id, name: a.name ?? t('extra.fileUnavailable'), status: 'done', documentId: a.document_id,
  })));
  const [mode, setMode] = useState<'edit' | 'review' | 'sent'>(intake.version > 0 ? 'sent' : 'edit');
  const [sent, setSent] = useState(intake);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [pickFailed, setPickFailed] = useState(false);
  const [picking, setPicking] = useState(false);
  const [changed, setChanged] = useState(false);
  // Один ключ на одно намерение: после потери ответа повтор идёт с ним же, правка — новый ключ.
  const key = useRef<string | null>(null);
  if (key.current == null) key.current = randomUUID();
  const picked = useRef(new Map<string, PickedFile>());
  // Ответ загрузки после ухода с экрана не пишем в состояние.
  const mounted = useRef(true);
  // true в теле эффекта: StrictMode в dev снимает и ставит эффект повторно.
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  function edit(patch: Partial<IntakeForm>) {
    setForm((current) => ({ ...current, ...patch }));
    key.current = randomUUID();
  }

  function setFile(fileKey: string, patch: Partial<IntakeFile>) {
    if (!mounted.current) return;
    setFiles((current) => current.map((f) => (f.key === fileKey ? { ...f, ...patch } : f)));
  }

  function upload(file: PickedFile) {
    setFile(file.key, { status: 'uploading', final: false });
    uploadFile(patient, file)
      .then((doc) => setFile(file.key, { status: 'done', documentId: doc.id }))
      .catch((caught: unknown) => setFile(file.key, { status: 'failed', final: isFinalUploadError(caught) }));
  }

  // Повтор загрузки — тот же ключ: если МИС уже приняла файл, шлюз вернёт его по статусу.
  function retry(fileKey: string) {
    const file = picked.current.get(fileKey);
    if (file) upload(file);
  }

  async function attach() {
    setPickFailed(false);
    setPicking(true);
    let chosen: PickedFile[];
    try {
      chosen = (await pickFiles()).slice(0, MAX_FILES - files.length);
    } catch {
      setPickFailed(true);
      return;
    } finally {
      setPicking(false);
    }
    chosen.forEach((file) => picked.current.set(file.key, file));
    setFiles((current) => [...current, ...chosen.map((f) => ({ key: f.key, name: f.name, status: 'uploading' as const }))]);
    key.current = randomUUID();
    chosen.forEach(upload);
  }

  function remove(fileKey: string) {
    setFiles((current) => current.filter((f) => f.key !== fileKey));
    picked.current.delete(fileKey);
    key.current = randomUUID();
  }

  function toEdit() {
    setError(null);
    setMode('edit');
  }

  async function send() {
    setPending(true);
    setError(null);
    try {
      const result = await submitIntake(patient, visit.id, toInput(form, files, sent.version), key.current ?? randomUUID());
      key.current = randomUUID();
      setSent(result);
      setChanged(false);
      queryClient.setQueryData(intakeKey(patient, visit.id), result);
      setMode('sent');
    } catch (caught) {
      setError(caught);
      if (!isUncertain(caught)) key.current = randomUUID();
      if (caught instanceof ApiError && caught.status === 409) {
        // Есть более новая отправка: черновик остаётся, база версии — свежая из МИС.
        // Запрос мимо наблюдаемого кеша: его ошибка не должна снять форму с черновиком.
        try {
          const latest = await fetchIntake(patient, visit.id);
          queryClient.setQueryData(intakeKey(patient, visit.id), latest);
          if (latest.version !== sent.version) {
            setSent(latest);
            setChanged(true);
          }
        } catch {
          // Свежую версию не получили — на экране остаётся ошибка 409, повтор снова спросит МИС.
        }
      }
    } finally {
      setPending(false);
    }
  }

  const header = (
    <Card>
      <AppText variant="subtitle">{visit.doctor}</AppText>
      <AppText>{visit.clinic} · {visit.branch} · {formatDateTime(visit.slot.start)}</AppText>
    </Card>
  );

  if (mode === 'sent') {
    return (
      <>
        {header}
        {sentText(t, sent.submitted_at) && <Notice text={sentText(t, sent.submitted_at) ?? ''} />}
        <Answers form={form} files={files} />
        <Button title={t('extra.edit')} variant="secondary" onPress={toEdit} />
      </>
    );
  }

  if (mode === 'review') {
    return (
      <>
        {header}
        <Answers form={form} files={files} />
        {error !== null && (
          <Notice tone="error" text={
            isUncertain(error) ? t('extra.intakeRetry')
              : error instanceof ApiError && error.status === 409 && changed ? t('extra.intakeChanged')
                : errorText(error, t)
          } />
        )}
        {changed && error === null && <Notice text={t('extra.intakeChanged')} />}
        <Button title={t('extra.edit')} variant="secondary" disabled={pending} onPress={toEdit} />
        <Button title={t('extra.toDoctor')} loading={pending} disabled={!canSubmit(form, files)} onPress={send} />
      </>
    );
  }

  return (
    <>
      {header}
      <Chips label={t('extra.goal')} value={form.goal || null} onChange={(goal) => edit({ goal })}
        options={[t('extra.consult'), t('extra.testReview'), t('extra.followUp')].map((label) => ({ label, value: label }))} />
      <Field label={t('extra.goal')} value={form.goal} maxLength={300} onChangeText={(goal) => edit({ goal })} />
      <Field label={t('extra.complaints')} value={form.complaints} multiline maxLength={2000}
        onChangeText={(complaints) => edit({ complaints })} />
      {/* Отметка «нет» прячет поле, но не стирает введённое: случайное нажатие обратимо. */}
      <Toggle label={t('extra.noMedicines')} detail={t('extra.statedNone')} value={form.noMedications}
        onChange={(noMedications) => edit({ noMedications })} />
      {!form.noMedications && (
        <Field label={t('extra.medicines')} value={form.medications} multiline maxLength={2000}
          onChangeText={(medications) => edit({ medications })} />
      )}
      <Toggle label={t('extra.noAllergies')} detail={t('extra.statedNone')} value={form.noAllergies}
        onChange={(noAllergies) => edit({ noAllergies })} />
      {!form.noAllergies && (
        <Field label={t('extra.allergies')} value={form.allergies} multiline maxLength={2000}
          onChangeText={(allergies) => edit({ allergies })} />
      )}
      <Field label={t('extra.doctorQuestions')} value={form.questions} multiline maxLength={2000}
        onChangeText={(questions) => edit({ questions })} />
      {files.map((file) => (
        <Card key={file.key}>
          <AppText>{file.name}</AppText>
          <AppText variant="caption" muted>{t(`extra.file_${file.status}`)}</AppText>
          {file.status === 'failed' && file.final && (
            <AppText variant="caption" muted>{t('extra.badFile')}</AppText>
          )}
          {file.status === 'failed' && !file.final && (
            <Button title={t('common.retry')} accessibilityLabel={`${t('common.retry')}: ${file.name}`}
              variant="secondary" onPress={() => retry(file.key)} />
          )}
          <Button title={t('extra.remove')} accessibilityLabel={`${t('extra.remove')}: ${file.name}`}
            variant="secondary" disabled={file.status === 'uploading'} onPress={() => remove(file.key)} />
        </Card>
      ))}
      {pickFailed && <Notice tone="error" text={t('extra.badFile')} />}
      {patient.has('documents') && files.length < MAX_FILES && (
        <Button variant="secondary" title={t('extra.attach')} loading={picking} onPress={attach} />
      )}
      <Toggle label={t('extra.aiConsent')} detail={t('extra.aiConsentDetail')} value={form.aiConsent}
        onChange={(aiConsent) => edit({ aiConsent })} />
      <Button title={t('extra.review')} disabled={!canSubmit(form, files)} onPress={() => setMode('review')} />
    </>
  );
}

function Answers({ form, files }: { form: IntakeForm; files: IntakeFile[] }) {
  const { t } = useTranslation();
  const none = t('extra.statedNone');
  return (
    <Card>
      <InfoRow label={t('extra.goal')} value={form.goal.trim()} />
      <InfoRow label={t('extra.complaints')} value={form.complaints.trim() || null} />
      <InfoRow label={t('extra.medicines')} value={form.noMedications ? none : form.medications.trim() || null} />
      <InfoRow label={t('extra.allergies')} value={form.noAllergies ? none : form.allergies.trim() || null} />
      <InfoRow label={t('extra.doctorQuestions')} value={form.questions.trim() || null} />
      <InfoRow label={t('files.attached')} value={files.map((f) => f.name).join('\n') || null} />
      <InfoRow label={t('extra.aiConsent')} value={form.aiConsent ? t('extra.aiOn') : t('extra.aiOff')} />
    </Card>
  );
}

const styles = StyleSheet.create({
  toggle: {
    flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 48, padding: spacing.sm,
    borderRadius: 12, borderWidth: 1, borderColor: colors.border,
  },
  toggleOn: { borderColor: colors.primary },
  toggleText: { flex: 1 },
  pressed: { opacity: 0.7 },
});
