import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';

import { useChart, useDoctor, useTemplates, useVisit } from '@/doctor/data';
import { Download } from '@/doctor/Download';
import type { Document, Protocol, Template } from '@/doctor/model';
import { AppointmentInfo, Loading, Page } from '@/doctor/ui';
import { formatDate, formatDateTime } from '@/domain/format';
import { AppText, Button, Card, InfoRow, Notice } from '@/ui/components';
import { colors, spacing } from '@/ui/theme';

function ProtocolDetails({ protocol, template }: { protocol: Protocol; template?: Template }) {
  const { t } = useTranslation();
  const fields = protocol.content.fields;
  const labels = template?.fields ?? Object.keys(fields).map(id => ({ id, label: id }));
  return (
    <View style={styles.section}>
      <AppText variant="subtitle">{template?.name ?? t('history.detailTitle')}</AppText>
      <AppText variant="caption" muted>{[t(`doctor.${protocol.status}`), formatDateTime(protocol.updated_at)].join(' · ')}</AppText>
      {protocol.signed && <Notice text={t('doctor.signed')} />}
      {labels.map(f => <InfoRow key={f.id} label={f.label} value={fields[f.id]} />)}
    </View>
  );
}

function isMedia(doc: Document) {
  return /^(image|video)\//.test(doc.media_type) || doc.kind === 'media';
}

export default function ChartScreen() {
  const { t } = useTranslation();
  const d = useDoctor();
  const { visit, schedule, date } = useVisit(d);
  const chart = useChart(d, visit?.patient_id ?? '');
  const templates = useTemplates(d);
  if (!d.can('chart') || !d.can('schedule')) return <Page><Notice text={t('common.accessDenied')} /></Page>;
  if (!schedule.isSuccess) return <Page><Loading query={schedule} /></Page>;
  if (!visit) return <Page><Notice text={t('doctor.changed')} /></Page>;
  if (!chart.isSuccess) return <Page><Loading query={chart} /></Page>;
  const data = chart.data;
  if (data.patient_id !== visit.patient_id) return <Page><Notice text={t('common.accessDenied')} /></Page>;
  const place = [d.place.clinicName, d.place.branch.name].join(' · ');
  const files = (ids: string[]) => data.documents.filter(doc => ids.includes(doc.id)).map(doc =>
    <Download key={doc.id} doc={doc} patientId={data.patient_id} />);
  return (
    <Page>
      <Card glow>
        <AppText variant="title">{data.name}</AppText>
        <AppText muted>{place}</AppText>
        <AppointmentInfo item={visit} details hideName />
        {d.can('protocols') && <Button icon="create-outline" title={t('doctor.start')}
          onPress={() => router.push({ pathname: '/doctor/protocol', params: { date, visitId: visit.visit_id } })} />}
      </Card>
      <Card style={styles.overview}>
        <View style={styles.item}><InfoRow label={t('doctor.intake')} value={null} /></View>
        <View style={styles.item}><InfoRow label={t('doctor.summary')} value={null} /></View>
      </Card>
      <AppText variant="subtitle" style={styles.title}>{t('history.title')}</AppText>
      {!data.history.length && <AppText muted>{t('history.empty')}</AppText>}
      {data.history.map(entry => {
        const protocol = d.can('protocols') && data.protocols.find(p => p.visit_id === entry.visit_id);
        return (
          <Card key={entry.visit_id}>
            <AppText variant="subtitle">{[formatDate(entry.date), entry.doctor].join(' · ')}</AppText>
            <InfoRow label={t('history.conclusion')} value={entry.conclusion} />
            <InfoRow label={t('history.prescriptions')} value={entry.prescriptions.join('\n')} />
            <InfoRow label={t('history.recommendations')} value={entry.recommendations.join('\n')} />
            {protocol && <ProtocolDetails protocol={protocol}
              template={templates.data?.find(item => item.id === protocol.content.template_id)} />}
            {files(entry.document_ids)}
          </Card>
        );
      })}
      <AppText variant="subtitle" style={styles.title}>{t('analyses.title')}</AppText>
      {!data.analyses.length && <AppText muted>{t('analyses.empty')}</AppText>}
      {data.analyses.map(item => (
        <Card key={item.id}>
          <AppText variant="subtitle">{item.name}</AppText>
          <AppText variant="caption" muted>{formatDate(item.date)}</AppText>
          <AppText>{item.result}</AppText>
          {files(item.document_ids)}
        </Card>
      ))}
      {[true, false].map(media => {
        const docs = data.documents.filter(doc => isMedia(doc) === media);
        return (
          <Card key={String(media)}>
            <AppText variant="subtitle">{t(media ? 'media.title' : 'documents.title')}</AppText>
            {!docs.length && <AppText muted>{t(media ? 'media.empty' : 'documents.empty')}</AppText>}
            {docs.map(doc => (
              <View key={doc.id} style={styles.section}>
                <AppText variant="caption" muted>{[place, formatDate(doc.date)].join(' · ')}</AppText>
                <Download doc={doc} patientId={data.patient_id} />
              </View>
            ))}
          </Card>
        );
      })}
    </Page>
  );
}

const styles = StyleSheet.create({
  section: {
    gap: spacing.sm, paddingTop: spacing.md, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border,
  },
  overview: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md },
  item: { flexGrow: 1, flexBasis: 140 },
  title: { marginTop: spacing.sm, fontSize: 22, lineHeight: 28, letterSpacing: -0.5 },
});
