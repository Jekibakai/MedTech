import Ionicons from '@expo/vector-icons/Ionicons';
import { printToFileAsync } from 'expo-print';
import { router } from 'expo-router';
import { isAvailableAsync, shareAsync } from 'expo-sharing';
import { useId, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useTranslation } from 'react-i18next';
import Svg, { Defs, LinearGradient, Polyline, Rect, Stop } from 'react-native-svg';

import { PATIENT_DEMO } from '@/config';
import { formatDate } from '@/domain/format';
import { usePatient } from '@/patient/data';
import { comparable, difference, forPeriod, sampleReports, type Measurement } from '@/patient/extra/series';
import { Chips } from '@/patient/ui';
import { AppText, Button, Card, InfoRow, Notice, Screen, Segmented } from '@/ui/components';
import { colors, spacing } from '@/ui/theme';

export default function Trends() {
  const { t } = useTranslation();
  const patient = usePatient();
  const [selected, setSelected] = useState('0');
  const [period, setPeriod] = useState('90');
  if (!patient.has('analyses')) return <Notice text={t('patient.noAccess')} />;
  if (!PATIENT_DEMO) return <Screen><Notice text={t('extra.noSeries')} /></Screen>;

  const groups = comparable(sampleReports(t('extra.unit')));
  const rows = forPeriod(groups[Number(selected)], Number(period), '2026-12-22');
  return (
    <Screen>
      <Notice text={t('extra.sampleData')} />
      <AppText variant="subtitle">{t('extra.indicator')}</AppText>
      <Chips label={t('extra.indicator')} value={selected} onChange={setSelected}
        options={groups.map(([r], i) => ({
          value: String(i),
          label: [t('extra.metric', { name: r.name }), t('extra.method', { method: r.method }), r.unit].join(' · '),
        }))} />
      <Segmented label={t('extra.period')} value={period} onChange={setPeriod} options={[
        { value: '30', label: t('extra.month') }, { value: '90', label: t('extra.quarter') },
        { value: '0', label: t('extra.all') },
      ]} />
      {rows.length ? <Chart key={selected + period} rows={rows} /> : <AppText muted>{t('common.noData')}</AppText>}
    </Screen>
  );
}

function Chart({ rows }: { rows: Measurement[] }) {
  const { t } = useTranslation();
  const band = useId();
  const [width, setWidth] = useState(0);
  const [show, setShow] = useState(false);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);
  const first = rows[0];
  const last = rows[rows.length - 1];
  const min = Math.min(...rows.map(r => Math.min(r.value, r.low)));
  const max = Math.max(...rows.map(r => Math.max(r.value, r.high)));
  const y = (value: number) => 170 - 140 * (value - min) / (max - min || 1);
  const start = Date.parse(first.date);
  const span = Date.parse(last.date) - start;
  const xs = rows.map(r => span ? 28 + (width - 56) * (Date.parse(r.date) - start) / span : width / 2);

  async function open(r: Measurement) {
    if (r.documentId) {
      router.push({ pathname: '/patient/file/[id]', params: { id: r.documentId } });
      return;
    }
    // В PDF формируются только синтетические примеры, никогда не данные пациента.
    if (!PATIENT_DEMO || busy) return;
    setBusy(true);
    setError(false);
    try {
      if (!await isAvailableAsync()) return setError(true);
      const title = t('extra.report', { date: formatDate(r.date) });
      const html = `<!doctype html><html><head><meta charset="utf-8"></head>
        <body style="font:20px sans-serif;padding:48px;color:#10231C;background:white">
        <h1>MyDoc · ${title}</h1><p>${t('extra.sampleData')}</p><hr>
        <h2>${t('extra.metric', { name: r.name })} · ${t('extra.method', { method: r.method })}</h2>
        <p>${t('analyses.result')} · ${r.value} ${r.unit}</p>
        <p>${t('extra.reference')} · ${r.low}–${r.high} ${r.unit}</p></body></html>`;
      const { uri } = await printToFileAsync({ html });
      await shareAsync(uri, { mimeType: 'application/pdf', dialogTitle: title });
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Card>
        <View style={styles.axis}>
          <AppText variant="title">{last.value} {last.unit}</AppText>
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
                  return <Rect key={r.id} x={left} width={right - left} y={y(r.high)}
                    height={Math.max(2, y(r.low) - y(r.high))} fill={`url(#${band})`} />;
                })}
                {rows.length > 1 && <Polyline points={rows.map((r, i) => xs[i] + ',' + y(r.value)).join(' ')}
                  fill="none" stroke={colors.primary} strokeWidth={2.5} strokeLinejoin="round" />}
              </Svg>
              {rows.map((r, i) => (
                <Pressable key={r.id} style={[styles.target, { top: y(r.value) - 22, left: xs[i] - 22 }]}
                  accessibilityRole="link" disabled={busy} onPress={() => open(r)}
                  accessibilityLabel={t('extra.report', { date: formatDate(r.date) }) + ' · ' + r.value + ' ' + r.unit}>
                  <AppText variant="caption" style={styles.label}>{r.value}</AppText>
                  <View style={styles.dot} />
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
          <Pressable accessibilityRole="link" key={r.id} disabled={busy} onPress={() => open(r)} style={styles.row}>
            <Ionicons name="document-text-outline" size={22} color={colors.primary} aria-hidden />
            <View style={styles.report}>
              <AppText style={styles.link}>{t('extra.report', { date: formatDate(r.date) })}</AppText>
              <AppText>{r.value} {r.unit} · {r.low}–{r.high}</AppText>
            </View>
          </Pressable>
        ))}
        {error && <Notice tone="error" text={t('common.failed')} />}
      </Card>
      <Button title={t('extra.explain')} onPress={() => setShow(!show)} />
      {show && <Explanation first={first} last={last} />}
    </>
  );
}

function Explanation({ first, last }: { first: Measurement; last: Measurement }) {
  const { t } = useTranslation();
  const { unit } = last;
  const delta = last.value - first.value;
  const { key, diff } = difference(last);
  return (
    <Card>
      <AppText variant="subtitle">{t('extra.aiSample')}</AppText>
      <InfoRow label={t('extra.delta')} value={first === last ? t('extra.one') :
        t('extra.trend', { first: first.value, last: last.value, unit, delta: (delta > 0 ? '+' : '') + delta })} />
      <InfoRow label={t('extra.reference')} value={`${formatDate(last.date)} · ${last.low}–${last.high} ${unit}. ${t(`extra.${key}`, { diff, unit })}`} />
      <InfoRow label={t('extra.questions')} value={t('extra.question')} />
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
  row: {
    flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: 48, paddingTop: 12,
    borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border,
  },
  report: { flex: 1, flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', columnGap: spacing.sm },
  link: { color: colors.primary, fontWeight: '500' },
});
