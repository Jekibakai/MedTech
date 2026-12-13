import { Ionicons } from '@expo/vector-icons';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import { formatDateTime } from '@/domain/format';
import { answerOf, summarySections, type Intake, type Section } from '@/patient/intakeForm';
import { AppText, Button, Card, Notice } from '@/ui/components';
import { colors, spacing } from '@/ui/theme';

import { type Doctor, useDoctor } from './data';
import { Download } from './Download';
import type { Document } from './model';

function useDoctorIntake(d: Doctor, visitId: string) {
  return useQuery({
    queryKey: [...d.key, 'intake', visitId],
    enabled: d.can('chart') && !!visitId,
    queryFn: () => unwrap(api.GET('/api/v1/doctor/visits/{visit_id}/intake', {
      params: { header: d.header, path: { visit_id: visitId } },
    })),
    // Как у пациента: 4xx (нет прав, нет анкеты) не повторяем.
    retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
  });
}

/**
 * Подготовка к приёму (ТЗ стр. 5): анкета пациента и сводка. Каждая строка ведёт к ответу
 * пациента или файлу; пропуски помечены «уточнить на приёме». Сводка — не вывод врача.
 */
export function IntakeCard({ visitId, patientId, documents }: {
  visitId: string; patientId: string; documents: Document[];
}) {
  const { t } = useTranslation();
  const d = useDoctor();
  const query = useDoctorIntake(d, visitId);
  if (!d.can('chart')) return null;
  if (query.isPending) {
    return <Card><AppText muted accessibilityLiveRegion="polite">{t('common.loading')}</AppText></Card>;
  }
  if (query.isError) {
    return (
      <Card>
        <Notice tone="error" text={t('doctor.intakeFailed')} />
        <Button title={t('common.retry')} variant="secondary" onPress={() => query.refetch()} />
      </Card>
    );
  }
  const intake = query.data;
  if (!intake.summary || !intake.answers) {
    return <Card><AppText variant="subtitle">{t('doctor.intake')}</AppText><AppText muted>{t('doctor.intakeEmpty')}</AppText></Card>;
  }
  return (
    <Card>
      <AppText variant="subtitle">{t('doctor.intake')}</AppText>
      {intake.submitted_at && (
        <AppText variant="caption" muted>
          {t('doctor.intakeSent', { date: formatDateTime(intake.submitted_at), version: intake.version })}
        </AppText>
      )}
      <Notice text={intake.summary.origin === 'ai' ? t('doctor.intakeAi') : t('doctor.intakeRules')} />
      {summarySections(intake.summary).map((s) => (
        <SectionRows key={s.section} intake={intake} section={s.section} missing={s.missing}
          items={s.items} patientId={patientId} documents={documents}
          showOriginal={intake.summary?.origin === 'ai'} />
      ))}
    </Card>
  );
}

// Пропуск препаратов и аллергий важнее прочих — выделяем цветом и подписью.
const CRITICAL: Section[] = ['medications', 'allergies'];

function SectionRows({ intake, section, missing, items, patientId, documents, showOriginal }: {
  intake: Intake; section: Section; missing: boolean;
  items: NonNullable<Intake['summary']>['items']; patientId: string; documents: Document[];
  showOriginal: boolean;
}) {
  const { t } = useTranslation();
  const answer = answerOf(intake, section);
  // Рядом с пересказом ИИ исходный ответ открыт сразу — сверка без лишнего нажатия.
  const [open, setOpen] = useState(showOriginal && items.some((i) => i.rephrased));
  const critical = CRITICAL.includes(section);
  return (
    <View style={styles.section}>
      <AppText variant="caption" muted>{t(`doctor.section_${section}`)}</AppText>
      {missing && (
        <View style={styles.row} accessible accessibilityLabel={`${t(`doctor.section_${section}`)}: ${t('doctor.intakeMissing')}`}>
          <Ionicons name={critical ? 'warning-outline' : 'alert-circle-outline'} size={18}
            color={critical ? colors.danger : colors.textMuted} aria-hidden />
          <AppText muted={!critical} style={critical ? styles.critical : undefined}>{t('doctor.intakeMissing')}</AppText>
        </View>
      )}
      {items.map((item, index) => {
        const rowKey = `${section}-${index}`;
        if (item.document_id) {
          const doc = documents.find((x) => x.id === item.document_id);
          return doc ? <Download key={rowKey} doc={doc} patientId={patientId} />
            : <AppText key={rowKey} muted>{t('doctor.intakeNoFile')}</AppText>;
        }
        return (
          <AppText key={rowKey}>
            {item.stated_none ? t('doctor.statedNone') : item.text}
            {item.rephrased ? ` · ${t('doctor.rephrased')}` : ''}
          </AppText>
        );
      })}
      {answer && items.some((i) => i.rephrased || i.text !== answer) && (
        <Pressable accessibilityRole="button" accessibilityState={{ expanded: open }}
          hitSlop={12} style={styles.toggle} onPress={() => setOpen(!open)}>
          <AppText style={styles.link}>{open ? t('doctor.hideAnswer') : t('doctor.showAnswer')}</AppText>
        </Pressable>
      )}
      {open && answer && <AppText style={styles.answer}>{answer}</AppText>}
    </View>
  );
}

const styles = StyleSheet.create({
  section: {
    gap: spacing.xs, paddingTop: spacing.sm, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.xs },
  link: { color: colors.primary, fontWeight: '600' },
  toggle: { minHeight: 44, justifyContent: 'center' },
  critical: { color: colors.danger, fontWeight: '600' },
  answer: { color: colors.textMuted },
});
