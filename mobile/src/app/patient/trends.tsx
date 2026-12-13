import Ionicons from '@expo/vector-icons/Ionicons';
import { useMutation, useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useId, useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useTranslation } from 'react-i18next';
import Svg, { Defs, LinearGradient, Polyline, Rect, Stop } from 'react-native-svg';

import { api, unwrap } from '@/api/client';
import { formatDate } from '@/domain/format';
import { currentLanguage } from '@/i18n';
import { usePatient, type PatientScope } from '@/patient/data';
import {
  periodStart, plotted, type LabExplanation, type LabSeries, type LabUnmatched, type Plotted,
} from '@/patient/extra/series';
import { Chips, QueryState } from '@/patient/ui';
import { AppText, Button, Card, InfoRow, Notice, Screen, Segmented } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors, spacing } from '@/ui/theme';

// 6.5: ряды, сопоставимость и объяснение — на шлюзе по данным МИС. Экран только рисует.
export default function Trends() {
  const { t } = useTranslation();
  const patient = usePatient();
  if (!patient.has('analyses')) return <Notice text={t('patient.noAccess')} />;
  return <Screen><Series patient={patient} /></Screen>;
}

function Series({ patient }: { patient: PatientScope }) {
  const { t } = useTranslation();
  const [period, setPeriod] = useState('90');
  const [selected, setSelected] = useState<string | null>(null);
  const dateFrom = useMemo(() => periodStart(Number(period), new Date()), [period]);
  const query = useQuery({
    queryKey: ['patient', patient.scope, 'labSeries', dateFrom],
    queryFn: () => unwrap(api.GET('/api/v1/patient/analyses/series', {
      params: { header: patient.headers, query: { date_from: dateFrom } },
    })),
  });
  return (
    <>
      <Segmented label={t('extra.period')} value={period} onChange={setPeriod} options={[
        { value: '90', label: t('extra.quarter') }, { value: '180', label: t('extra.halfYear') },
        { value: '365', label: t('extra.year') }, { value: '0', label: t('extra.all') },
      ]} />
      <QueryState query={query}>
        {(data) => {
          if (!data.source_available) return <Notice text={t('extra.seriesUnavailable')} />;
          const current = data.series.find(s => s.id === selected) ?? data.series[0];
          return (
            <>
              {current ? (
                <>
                  <AppText variant="subtitle">{t('extra.indicator')}</AppText>
                  <Chips label={t('extra.indicator')} value={current.id} onChange={setSelected}
                    options={data.series.map(s => ({ value: s.id, label: [s.name, s.method, s.unit].join(' · ') }))} />
                  <Chart key={current.id + period} series={current} />
                  <Explain key={'e' + current.id + period} patient={patient} series={current} dateFrom={dateFrom} />
                </>
              ) : <AppText muted>{t('extra.noSeries')}</AppText>}
              {data.incomparable.length > 0 && <Incomparable rows={data.incomparable} />}
            </>
          );
        }}
      </QueryState>
    </>
  );
}

function openReport(documentId: string | null) {
  if (documentId) router.push({ pathname: '/patient/file/[id]', params: { id: documentId } });
}

function Chart({ series }: { series: LabSeries }) {
  const { t } = useTranslation();
  const band = useId();
  const [width, setWidth] = useState(0);
  const rows = plotted(series.points);
  if (!rows.length) return <AppText muted>{t('common.noData')}</AppText>;
  const first = rows[0];
  const last = rows[rows.length - 1];
  const min = Math.min(...rows.map(r => Math.min(r.y, r.lowY)));
  const max = Math.max(...rows.map(r => Math.max(r.y, r.highY)));
  const y = (value: number) => 170 - 140 * (value - min) / (max - min || 1);
  const start = Date.parse(first.date);
  const span = Date.parse(last.date) - start;
  const xs = rows.map(r => span ? 28 + (width - 56) * (Date.parse(r.date) - start) / span : width / 2);
  const label = (r: Plotted) =>
    `${t('extra.report', { date: formatDate(r.date) })} · ${r.value} ${series.unit} · ${t(`extra.position_${r.position}`)}`;

  return (
    <Card>
      <View style={styles.axis}>
        <AppText variant="title">{last.value} {series.unit}</AppText>
        <AppText muted>{formatDate(last.date)}</AppText>
      </View>
      <View style={styles.graph} onLayout={e => setWidth(e.nativeEvent.layout.width)}>
        {width > 0 && (
          <>
            <Svg width={width} height={200}>
              <Defs>
                <LinearGradient id={band} x1="0" y1="0" x2="0" y2="1">
                  <Stop offset="0" stopColor={colors.primary} stopOpacity={0.32} />
                  <Stop offset="1" stopColor={colors.primary} stopOpacity={0.10} />
                </LinearGradient>
              </Defs>
              {rows.map((r, i) => {
                const left = i ? (xs[i - 1] + xs[i]) / 2 : 0;
                const right = i < rows.length - 1 ? (xs[i] + xs[i + 1]) / 2 : width;
                return <Rect key={r.analysis_id} x={left} width={right - left} y={y(r.highY)}
                  height={Math.max(2, y(r.lowY) - y(r.highY))} fill={`url(#${band})`} />;
              })}
              {rows.length > 1 && <Polyline points={rows.map((r, i) => xs[i] + ',' + y(r.y)).join(' ')}
                fill="none" stroke={colors.primary} strokeWidth={2.5} strokeLinejoin="round" />}
            </Svg>
            {rows.map((r, i) => (
              <Pressable key={r.analysis_id} style={[styles.target, { top: y(r.y) - 22, left: xs[i] - 22 }]}
                accessibilityRole="link" disabled={!r.document_id} onPress={() => openReport(r.document_id)}
                accessibilityLabel={label(r)} accessibilityHint={r.document_id ? undefined : t('extra.noReport')}>
                <AppText variant="caption" style={styles.label}>{r.value}</AppText>
                <View style={[styles.dot, r.position !== 'within' && styles.outside]} />
              </Pressable>
            ))}
          </>
        )}
      </View>
      <View style={styles.axis}>
        <AppText muted variant="caption">{formatDate(first.date)}</AppText>
        {span > 0 && <AppText muted variant="caption">{formatDate(last.date)}</AppText>}
      </View>
      <View style={styles.legend}>
        <View style={styles.swatch} />
        <AppText muted variant="caption" style={styles.description}>{t('extra.band')}</AppText>
      </View>
      {rows.map(r => (
        <Pressable accessibilityRole="link" key={r.analysis_id} disabled={!r.document_id}
          onPress={() => openReport(r.document_id)} style={styles.row}>
          <Ionicons name="document-text-outline" size={22} aria-hidden
            color={r.document_id ? colors.primary : colors.textMuted} />
          <View style={styles.report}>
            <AppText style={r.document_id ? styles.link : undefined}>
              {r.document_id ? t('extra.report', { date: formatDate(r.date) }) : `${formatDate(r.date)} · ${t('extra.noReport')}`}
            </AppText>
            <AppText>{r.value} {series.unit} · {r.low}–{r.high} · {t(`extra.position_${r.position}`)}</AppText>
          </View>
        </Pressable>
      ))}
    </Card>
  );
}

function Explain({ patient, series, dateFrom }: { patient: PatientScope; series: LabSeries; dateFrom?: string }) {
  const { t } = useTranslation();
  const [consent, setConsent] = useState(false);
  const mutation = useMutation({
    mutationFn: () => unwrap(api.POST('/api/v1/patient/analyses/explain', {
      params: { header: patient.headers },
      body: { series_id: series.id, date_from: dateFrom, language: currentLanguage(), ai_consent: consent },
    })),
  });
  return (
    <>
      <Pressable accessibilityRole="checkbox" accessibilityState={{ checked: consent }} aria-checked={consent}
        accessibilityLabel={`${t('extra.labAiConsent')} · ${t('extra.labAiConsentDetail')}`}
        onPress={() => setConsent(!consent)} style={styles.toggle}>
        <Ionicons aria-hidden name={consent ? 'checkbox' : 'square-outline'} size={22}
          color={consent ? colors.primary : colors.textMuted} />
        <View style={styles.description}>
          <AppText>{t('extra.labAiConsent')}</AppText>
          <AppText variant="caption" muted>{t('extra.labAiConsentDetail')}</AppText>
        </View>
      </Pressable>
      <Button title={t('extra.explain')} loading={mutation.isPending} onPress={() => mutation.mutate()} />
      {mutation.isError && <Notice tone="error" text={errorText(mutation.error, t)} />}
      {mutation.data && <Explanation result={mutation.data} />}
    </>
  );
}

function Explanation({ result }: { result: LabExplanation }) {
  const { t } = useTranslation();
  const titles = { changed: t('extra.delta'), report: t('extra.inReport'), questions: t('extra.questions') };
  return (
    <Card>
      <AppText variant="caption" muted>{result.source === 'ai' ? t('extra.explainAi') : t('extra.explainRules')}</AppText>
      {result.sections.map(s => <InfoRow key={s.kind} label={titles[s.kind]} value={s.text} />)}
      <Notice text={result.notice} />
    </Card>
  );
}

function Incomparable({ rows }: { rows: LabUnmatched[] }) {
  const { t } = useTranslation();
  return (
    <Card>
      <AppText variant="subtitle">{t('extra.incomparable')}</AppText>
      {rows.map(r => (
        <Pressable key={r.analysis_id + r.name} accessibilityRole="link" disabled={!r.document_id}
          onPress={() => openReport(r.document_id)} style={styles.row}>
          <View style={styles.report}>
            <AppText style={r.document_id ? styles.link : undefined}>
              {[r.name, r.method, formatDate(r.date)].filter(Boolean).join(' · ')}
            </AppText>
            <AppText>{[r.value_text, r.unit].filter(Boolean).join(' ')} · {t(`extra.reason_${r.reason}`)}</AppText>
          </View>
        </Pressable>
      ))}
    </Card>
  );
}

const styles = StyleSheet.create({
  graph: { height: 200, borderBottomWidth: 1, borderColor: colors.border },
  axis: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'baseline' },
  legend: { flexDirection: 'row', gap: spacing.sm, alignItems: 'center' },
  swatch: { height: 12, width: 12, borderRadius: 3, backgroundColor: colors.primary, opacity: 0.32 },
  description: { flex: 1 },
  target: { position: 'absolute', height: 44, width: 44, alignItems: 'center', justifyContent: 'center' },
  label: { position: 'absolute', top: -6, fontWeight: '600' },
  dot: { width: 14, height: 14, borderRadius: 7, backgroundColor: colors.primary, borderColor: colors.surface, borderWidth: 2 },
  outside: { borderColor: colors.text },
  row: {
    flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: 48, paddingTop: 12,
    borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border,
  },
  report: { flex: 1, flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', columnGap: spacing.sm },
  link: { color: colors.primary, fontWeight: '500' },
  toggle: { flexDirection: 'row', gap: spacing.sm, alignItems: 'flex-start', minHeight: 48, paddingVertical: spacing.sm },
});
