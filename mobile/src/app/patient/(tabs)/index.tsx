import { ClinicEntry } from '@/clinic/Entry';
import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { StyleSheet, useWindowDimensions, View } from 'react-native';

import { formatDate, formatDateTime, formatTime } from '@/domain/format';
import { type PatientScope, type Visit, useHome, usePatient, useSpecialty } from '@/patient/data';
import { LinkCard, QueryState, Sections } from '@/patient/ui';
import { AppText, Button, Card, Eyebrow, InfoRow, Screen } from '@/ui/components';
import { colors, spacing } from '@/ui/theme';

/** 3.1 Главная: приветствие, ближайший приём, запись, быстрый доступ к разделам. */
export default function PatientHome() {
  const { t, i18n } = useTranslation();
  const patient = usePatient();
  const home = useHome(patient);
  const { width, fontScale } = useWindowDimensions();
  const wide = width / fontScale >= 880;

  return (
    <Screen wide>
      <View style={[styles.overview, wide && styles.split]}>
        <View style={[styles.intro, wide && styles.column]}>
          {patient.current && (
            <Eyebrow>{`${patient.current.clinicName} · ${patient.current.branch.name}`}</Eyebrow>
          )}
          <AppText variant="title" style={[wide && styles.greeting, width / fontScale >= 1120 && styles.display]}>
            {t('home.greeting')}
          </AppText>
          <View style={[styles.actions, width / fontScale >= 460 && styles.row]}>
            {patient.has('booking') && (
              <Button title={t('home.book')} onPress={() => router.push('/patient/booking')} />
            )}
            {patient.has('chat') && (
              <Button icon="chatbubble-ellipses-outline" variant="secondary" title={t('extra.chat')}
                onPress={() => router.push('/patient/chat')} />
            )}
          </View>
          {patient.has('voice_angime') && <Button icon="mic-outline" variant="secondary"
            title={i18n.language==='kk'?'Емханаға қоңырау шалу':'Позвонить в клинику'}
            onPress={()=>router.push('/patient/voice')}/>}
        </View>
        <View style={wide && styles.column}>
          <QueryState query={home}>
            {(data) => (
              <Card glow>
                <View style={styles.label}>
                  <Ionicons name="calendar-outline" color={colors.primary} size={21} aria-hidden />
                  <AppText muted style={styles.labelText}>{t('home.nextVisit')}</AppText>
                </View>
                {data.next_visit ? (
                  <NextVisit visit={data.next_visit} patient={patient} />
                ) : (
                  <AppText variant="subtitle" style={styles.empty}>{t('home.noVisit')}</AppText>
                )}
              </Card>
            )}
          </QueryState>
        </View>
      </View>
      <AppText variant="subtitle" style={styles.sections}>{t('home.sections')}</AppText>
      <ClinicEntry />
      <Sections patient={patient} includeFamily />
      <Card style={styles.services}>
        <LinkCard grouped title={t('followup.title')} icon="sparkles-outline"
          href={{ pathname: '/patient/followup', params: { page: JSON.stringify({ name: 'more' }) } }}>
          <AppText variant="caption" muted>{t('followup.hint')}</AppText>
        </LinkCard>
      </Card>
    </Screen>
  );
}

function NextVisit({ visit, patient }: { visit: Visit; patient: PatientScope }) {
  const { t } = useTranslation();
  const specialty = useSpecialty(patient, visit.slot);
  const { width, fontScale } = useWindowDimensions();
  const Detail = width / fontScale < 390 || fontScale > 1.2 ? InfoRow : InlineDetail;
  const start = visit.slot.start;
  return (
    <>
      <View style={styles.date} accessible accessibilityLabel={`${t('visits.when')} · ${formatDateTime(start)}`}>
        <AppText style={styles.dateText}>{formatDate(start)}</AppText>
        <AppText style={[styles.dateText, styles.time]}>{formatTime(start)}</AppText>
      </View>
      <View style={styles.details}>
        <Detail label={t('visits.doctor')} value={visit.doctor} />
        <Detail label={t('visits.specialty')} value={specialty} />
        <Detail label={t('visits.service')} value={visit.service} />
        <Detail label={t('visits.clinic')} value={`${visit.clinic} · ${visit.branch}`} />
        <Detail label={t('visits.address')} value={visit.address} />
      </View>
      <Button
        variant="secondary"
        icon="arrow-forward-outline"
        title={t('visits.open')}
        onPress={() => router.push({ pathname: '/patient/visits/[id]', params: { id: visit.id } })}
      />
    </>
  );
}

function InlineDetail({ label, value }: { label: string; value: string | null }) {
  const { t } = useTranslation();
  return (
    <View style={styles.detail}>
      <AppText muted variant="caption" style={styles.key}>{label}</AppText>
      <AppText muted={!value} style={styles.value}>{value || t('common.noData')}</AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  overview: { gap: spacing.lg },
  split: { flexDirection: 'row', alignItems: 'center', gap: spacing.xl, paddingVertical: spacing.lg },
  column: { flex: 1, minWidth: 0 },
  intro: { gap: spacing.md },
  greeting: { fontSize: 44, lineHeight: 52, letterSpacing: -1.7 },
  display: { fontSize: 56, lineHeight: 64, letterSpacing: -2.4 },
  actions: { gap: spacing.sm },
  row: { flexDirection: 'row', flexWrap: 'wrap' },
  label: { flexDirection: 'row', gap: spacing.sm, alignItems: 'center' },
  labelText: { flex: 1, fontWeight: '500', fontSize: 15 },
  empty: { fontSize: 24, lineHeight: 30, paddingVertical: spacing.md },
  date: { flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 },
  dateText: { fontSize: 30, fontWeight: '600', letterSpacing: -1.1, lineHeight: 36, fontVariant: ['tabular-nums'] },
  time: { color: colors.primary },
  details: { borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.border, paddingVertical: spacing.sm, gap: spacing.xs },
  detail: { flexDirection: 'row', alignItems: 'baseline', gap: spacing.sm },
  key: { width: '35%' },
  value: { flex: 1, fontSize: 15 },
  services: { marginTop: spacing.sm },
  sections: { fontSize: 22, lineHeight: 28, marginTop: spacing.sm },
});
