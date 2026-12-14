import { useQueryClient } from '@tanstack/react-query';
import { usePreventRemove } from 'expo-router/react-navigation';
import { type ComponentRef, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Platform, Alert, Pressable, StyleSheet, type TextInput, View } from 'react-native';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import { formatDateTime } from '@/domain/format';
import { AppText, Button, Card, Field, InfoRow, Notice } from '@/ui/components';
import { colors, spacing } from '@/ui/theme';

import { readProtocol, useChart, useDoctor, useDoctorAction, type Visit } from './data';
import { Download } from './Download';
import { applyDraft, applyMarks, clock, missingFields, sameContent, transferText, type Fields, type Images, type Mark, type Marks, type Protocol, type Template } from './model';
import { Recorder } from './Recorder';
import { Signature } from './Signature';
import { TrackPrescriptions } from './TrackPrescriptions';
import { ActionResult, Page } from './ui';

type Props = { visit: Visit; templates: Template[]; initial: Protocol | null };
type Operation = 'save' | 'sign' | 'publish';

export function ProtocolEditor({ visit, templates, initial }: Props) {
  const { t } = useTranslation();
  const d = useDoctor();
  const queryClient = useQueryClient();
  const chart = useChart(d, visit.patient_id);
  const action = useDoctorAction();
  const [saved, setSaved] = useState(initial);
  const [templateId, setTemplateId] = useState(initial?.content.template_id);
  const [fields, setFields] = useState<Fields>(initial?.content.fields ?? {});
  const [draft, setDraft] = useState(false);
  const [marks, setMarks] = useState<Marks>({});
  // The draft may arrive while the doctor keeps typing: compare with the latest text.
  const latest = useRef(fields);
  latest.current = fields;
  const [record, setRecord] = useState<{ target?: string }>();
  const [transfer, setTransfer] = useState(false);
  const [validated, setValidated] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const summary = useRef<ComponentRef<typeof TextInput>>(null);
  const template = templates.find(item => item.id === templateId);
  const prefill = saved?.prefill ?? visit.prefill!;
  const visit_id = visit.visit_id;
  const doc = chart.isSuccess && saved && chart.data.documents.find(file =>
    file.visit_id === visit_id && file.id === saved.id);
  const md = d.place.clinicId === 'md';
  const exams = chart.data?.documents.filter(file => file.id.startsWith('md-doc-') &&
    file.branch_id === d.place.branchId && file.date === visit.slot.start.slice(0, 10));
  const published = saved?.status === 'published';
  const locked = action.locked || published || conflict;
  const content = { template_id: templateId ?? '', fields };
  const clean = saved && sameContent(saved.content, content);
  const serverMissing = action.error instanceof ApiError ? action.error.body?.error.missing_fields : undefined;
  const missing = serverMissing ?? (template && validated ? missingFields(template, fields) : []);
  const dirty = saved ? !clean : Object.values(fields).some(Boolean);
  usePreventRemove(!leaving && (dirty || action.locked), ({ repeat }) => {
    if (action.busy) return;
    confirm(t('doctor.leave'), () => {
      setLeaving(true);
      repeat();
    });
  });

  function commit(kind: Operation, images?: Images) {
    if (!template || locked) return;
    if (kind === 'save') {
      setValidated(true);
      if (missingFields(template, fields).length) return;
    }
    void action.execute(async (key, checking) => {
      const params = { header: { ...d.header, 'Idempotency-Key': key }, path: { visit_id } };
      // Check the exact revision before signing/publishing, and reconcile a lost response.
      const current = await readProtocol(d, visit_id);
      const matches = current && sameContent(current.content, content);
      const done = checking && matches && (kind === 'save' ||
        (kind === 'sign' ? current.signed : current.status === 'published'));
      if (!done && (current?.updated_at !== saved?.updated_at || current?.signed !== saved?.signed ||
          current?.status !== saved?.status || (current && saved && !sameContent(current.content, saved.content)))) {
        setConflict(true);
        return;
      }
      let next = current;
      if (!done) {
        if (kind === 'save') {
          next = await unwrap(api.PUT('/api/v1/doctor/visits/{visit_id}/protocol', { params, body: content }));
        } else if (kind === 'sign' && images) {
          next = await unwrap(api.POST('/api/v1/doctor/visits/{visit_id}/protocol/sign', { params, body: images }));
        } else if (kind === 'publish') {
          next = await unwrap(api.POST('/api/v1/doctor/visits/{visit_id}/protocol/publish', { params }));
        }
      }
      if (!next) return;
      setSaved(next);
      setFields(next.content.fields);
      setValidated(false);
      setDraft(false);
      setMarks({});
      await queryClient.invalidateQueries({ queryKey: [...d.key, 'chart', visit.patient_id] });
    });
  }

  function choose(id?: string) {
    setFields({});
    setTemplateId(id);
    setDraft(false);
    setMarks({});
    setValidated(false);
    action.clear();
  }

  function confirm(title: string, onPress: () => void) {
    if(Platform.OS==='web'){if(window.confirm(title))onPress();return;}
    Alert.alert(title, undefined, [
      { text: t('common.back'), style: 'cancel' },
      { text: t('doctor.confirm'), onPress },
    ]);
  }

  return (
    <Page>
      {md && <Notice text={t('doctor.localProtocol')} />}
      <Card glow>
        <AppText variant="title">{prefill.patient_name}</AppText>
        <AppText style={styles.service}>{[visit.service, formatDateTime(visit.slot.start)].join(' · ')}</AppText>
        <View style={styles.columns}>
          <View style={styles.column}>
            <InfoRow label={t('visits.doctor')} value={prefill.doctor_name} />
          </View>
          <View style={styles.column}>
            <InfoRow label={t('visits.clinic')} value={[prefill.clinic_name, d.place.branch.name].join(' · ')} />
          </View>
        </View>
      </Card>
      {!template ? (
        <View style={styles.group}>
          <AppText variant="subtitle">{t('doctor.template')}</AppText>
          {saved || !templates.length ? <Notice text={t('doctor.noTemplate')} /> :
            templates.map(item => <Button icon="document-text-outline" key={item.id} title={item.name} variant="secondary" onPress={() => choose(item.id)} />)}
        </View>
      ) : (
        <>
          <View style={styles.group}>
            <AppText variant="subtitle">{template.name}</AppText>
            {!saved && <Button title={t('doctor.switchTemplate')} variant="secondary" disabled={locked}
              onPress={() => Object.values(fields).some(Boolean) ?
                confirm(t('doctor.discard'), () => choose()) : choose()} />}
            {!published && <Button icon="mic-outline" title={t('doctor.record')} disabled={locked} onPress={() => setRecord({})} />}
            {draft && <Notice text={t('doctor.review')} />}
            {clean && <Notice text={t(`doctor.${saved.status}`)} />}
            {saved?.signed && <Notice text={t(clean ? 'doctor.signed' : 'doctor.resign')} />}
          </View>
          {template.fields.map(f => {
            const isSummary = f.id === 'conclusion';
            const invalid = missing.includes(f.id);
            const empty = !fields[f.id]?.trim();
            const flagged = invalid || (empty && draft);
            const multiline = f.format === 'multiline';
            return (
              <View key={f.id} style={styles.field}>
                {isSummary && <AppText variant="subtitle">{t('doctor.summaryTitle')}</AppText>}
                {isSummary && !published && (
                  <View style={styles.columns}>
                    <View style={styles.column}>
                      <Button icon="pencil-outline" title={t('doctor.write')} disabled={locked} variant="secondary" onPress={() => summary.current?.focus()} />
                    </View>
                    <View style={styles.column}>
                      <Button icon="mic-outline" title={t('doctor.dictate')} disabled={locked} variant="secondary" onPress={() => setRecord({ target: f.id })} />
                    </View>
                  </View>
                )}
                <Field label={f.required ? t('doctor.required', { label: f.label }) : f.label}
                  ref={isSummary ? summary : undefined}
                  error={flagged ? t(invalid ? 'common.required' : 'doctor.blank') : undefined}
                  multiline={multiline} editable={!locked} value={fields[f.id] ?? ''}
                  keyboardType={f.format === 'number' ? 'decimal-pad' : 'default'}
                  onChangeText={value => {
                    action.clear();
                    setFields(old => ({ ...old, [f.id]: value }));
                    // The doctor's edit replaces the machine origin of the text.
                    setMarks(old => {
                      if (!old[f.id]) return old;
                      const { [f.id]: _, ...rest } = old;
                      return rest;
                    });
                  }}
                  style={multiline && styles.multiline} />
                {marks[f.id] && <Origin mark={marks[f.id]} />}
              </View>
            );
          })}
          {!!missing.length && <Notice tone="error" text={t('doctor.missing')} />}
          {!published && !clean && <Button icon="checkmark-outline" loading={action.busy} disabled={locked} title={t(md ? 'doctor.saveLocal' : 'common.save')} onPress={() => commit('save')} />}
          {md && template && clean && (
            <Card>
              <Button variant="secondary" title={t(transfer ? 'doctor.hideTransfer' : 'doctor.showTransfer')}
                onPress={() => setTransfer(!transfer)} />
              {transfer && <>
                <Notice text={t('doctor.manualTransfer')} />
                <AppText selectable>{transferText(template, saved.content.fields)}</AppText>
                {d.can('chart') && <>
                  <Button variant="secondary" title={t('doctor.checkExams')} loading={chart.isFetching}
                    onPress={() => void chart.refetch()} />
                  {chart.isError ? <Notice tone="error" text={t('doctor.checkFailed')} /> :
                    chart.isSuccess && !chart.isFetching && <>
                      <AppText muted>{t(exams?.length ? 'doctor.examsOnDay' : 'doctor.noExamsOnDay')}</AppText>
                      {exams?.map(file => <Download key={file.id} patientId={visit.patient_id} doc={file} />)}
                    </>}
                </>}
              </>}
            </Card>
          )}
          {clean && !published && !saved.signed && <Signature locked={locked} onSign={images => commit('sign', images)} />}
          {clean && !published && <Button title={t(md ? 'doctor.publishLocal' : 'doctor.publish')} loading={action.busy} disabled={locked}
            onPress={() => confirm(t(saved.signed ? 'doctor.confirmPublish' : 'doctor.unsigned'), () => commit('publish'))} />}
          {conflict && <Notice tone="error" text={t('doctor.conflict')} />}
          <ActionResult action={action} />
          {clean && doc && <Download patientId={visit.patient_id} doc={doc} />}
          {published && clean && <TrackPrescriptions d={d} visitId={visit_id} fields={saved.content.fields} />}
          {record && <Recorder visitId={visit_id} template={template} target={record.target}
            onClose={() => setRecord(undefined)}
            onDraft={({ values, marks: next }) => {
              action.clear();
              setMarks(old => applyMarks(template, latest.current, old, next, record.target));
              setFields(old => applyDraft(template, old, values, record.target));
              setDraft(true);
              setRecord(undefined);
            }} />}
        </>
      )}
    </Page>
  );
}

// Where the draft text came from, with timed quotes the doctor can check against the recording.
function Origin({ mark }: { mark: Mark }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const label = t(`doctor.origin.${mark.origin}`);
  return (
    <View style={styles.origin}>
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: open, disabled: !mark.sources.length }}
        disabled={!mark.sources.length} onPress={() => setOpen(!open)}
        style={styles.badge}>
        <Ionicons aria-hidden name={ICONS[mark.origin]} size={16} color={colors.primary} />
        <AppText style={styles.badgeText}>{label}</AppText>
        {!!mark.sources.length && <Ionicons aria-hidden name={open ? 'chevron-up' : 'chevron-down'} size={16} color={colors.textMuted} />}
      </Pressable>
      {mark.origin === 'missing' && <AppText muted>{t('doctor.originHint.missing')}</AppText>}
      {mark.origin === 'conflict' && <AppText muted>{t('doctor.originHint.conflict')}</AppText>}
      {open && mark.sources.map((s, i) => (
        <AppText key={i} muted>{clock(s.start)} «{s.text}»</AppText>
      ))}
    </View>
  );
}

const ICONS = {
  summary: 'sparkles-outline', transcript: 'chatbox-ellipses-outline', doctor: 'person-outline',
  missing: 'remove-circle-outline', conflict: 'alert-circle-outline',
} as const;

const styles = StyleSheet.create({
  service: { color: colors.primary, fontWeight: '500' },
  columns: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  column: { flexGrow: 1, flexBasis: 176 },
  group: { paddingVertical: spacing.sm, gap: spacing.md },
  field: { gap: spacing.sm },
  multiline: { minHeight: 112, textAlignVertical: 'top' },
  origin: { gap: spacing.xs },
  badge: { minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: spacing.xs, alignSelf: 'flex-start' },
  badgeText: { color: colors.primary, fontWeight: '500' },
});
