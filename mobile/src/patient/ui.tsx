import Ionicons from '@expo/vector-icons/Ionicons';
import type { UseQueryResult } from '@tanstack/react-query';
import { type Href, router } from 'expo-router';
import type { ComponentProps, ReactNode } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { formatDate } from '@/domain/format';
import { AppText, Button, Card, Notice } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors, radius, spacing } from '@/ui/theme';

import type { TranslationKey } from '@/i18n';

import { type Doc, type PatientScope, type Place, isMedia } from './data';

type Icon = ComponentProps<typeof Ionicons>['name'];

/** Клиника · филиал · дата — у каждой записи, документа, анализа, бонуса и платежа (3.11). */
export function PlaceLine({
  place,
  date,
}: {
  place: Pick<Place, 'clinic' | 'branch'>;
  date: string | null;
}) {
  const { t } = useTranslation();
  const parts = [
    place.clinic ?? t('common.noData'),
    place.branch ?? t('common.noData'),
    formatDate(date) ?? t('common.noData'),
  ];
  return (
    <AppText variant="caption" muted accessibilityLabel={t('patient.placeA11y', { parts: parts.join(', ') })}>
      {parts.join(' · ')}
    </AppText>
  );
}

/** Загрузка, ошибка с повтором, пустой список — одинаково на всех экранах кабинета. */
export function QueryState<T>({
  query,
  empty,
  isEmpty,
  children,
}: {
  query: UseQueryResult<T>;
  empty?: string;
  isEmpty?: (data: T) => boolean;
  children: (data: T) => ReactNode;
}) {
  const { t } = useTranslation();
  if (query.isPending) {
    return <ActivityIndicator style={styles.loading} color={colors.primary} accessibilityLabel={t('common.loading')} />;
  }
  if (query.isError) {
    return (
      <View style={styles.feedback}>
        <Notice tone="error" text={errorText(query.error, t)} />
        <Button icon="refresh-outline" variant="secondary" title={t('common.retry')} onPress={() => query.refetch()} />
      </View>
    );
  }
  if (empty && isEmpty?.(query.data)) return <AppText muted style={styles.empty}>{empty}</AppText>;
  return <>{children(query.data)}</>;
}

/** Карточка-ссылка списка. */
export function LinkCard({
  title,
  icon,
  grouped,
  children,
  href,
  onPress,
}: {
  title: string;
  icon?: Icon;
  grouped?: boolean;
  children?: ReactNode;
  href?: Href;
  onPress?: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress ?? (() => href && router.push(href))}
      style={({ pressed }) => [styles.link, grouped && styles.groupedLink, pressed && styles.pressed]}>
      {icon && <Ionicons name={icon} size={22} color={colors.primary} aria-hidden />}
      <View style={styles.linkBody}>
        <AppText variant="subtitle" style={grouped && styles.groupedTitle}>{title}</AppText>
        {children}
      </View>
      <Ionicons name="chevron-forward" size={17} color={colors.textMuted} aria-hidden />
    </Pressable>
  );
}

/** Приложенные файлы МИС: открываются на экране просмотра с кнопкой «Скачать / Поделиться». */
export function FileLinks({ ids, documents }: { ids: string[]; documents?: Doc[] }) {
  const { t } = useTranslation();
  if (ids.length === 0) return null;
  return (
    <View style={styles.files}>
      <AppText variant="caption" muted>
        {t('files.attached')}
      </AppText>
      {ids.map((id) => {
        const doc = documents?.find((d) => d.id === id);
        return (
          <Pressable
            key={id}
            accessibilityRole="link"
            onPress={() => router.push({ pathname: '/patient/file/[id]', params: { id } })}
            style={styles.file}>
            <Ionicons
              name={doc && doc.media_type.startsWith('image/') ? 'image-outline' : 'document-attach-outline'}
              size={18}
              aria-hidden
              color={colors.primary}
            />
            <AppText style={{ color: colors.primary, flex: 1 }}>
              {doc ? `${doc.name} · ${formatDate(doc.date)}` : t('files.open')}
            </AppText>
          </Pressable>
        );
      })}
    </View>
  );
}

/** Разделы кабинета; только функции, которые МИС включила в текущем филиале. */
type Section = { title: TranslationKey; href: Href; icon: Icon };
const FAMILY: Section = { title: 'extra.family', href: '/patient/family', icon: 'people-outline' };
const SECTIONS: (Section & { feature: string })[] = [
  { feature: 'visits', title: 'visits.title', href: '/patient/visits', icon: 'calendar-outline' },
  { feature: 'history', title: 'history.title', href: '/patient/history', icon: 'time-outline' },
  { feature: 'analyses', title: 'analyses.title', href: '/patient/analyses', icon: 'flask-outline' },
  { feature: 'documents', title: 'documents.title', href: '/patient/documents', icon: 'folder-open-outline' },
  { feature: 'documents', title: 'media.title', href: '/patient/media', icon: 'images-outline' },
  { feature: 'bonuses', title: 'bonuses.title', href: '/patient/bonuses', icon: 'gift-outline' },
  { feature: 'payments', title: 'payments.title', href: '/patient/payments', icon: 'card-outline' },
];

export function Sections({ patient, includeFamily }: { patient: PatientScope; includeFamily?: boolean }) {
  const { t } = useTranslation();
  const { width, fontScale } = useWindowDimensions();
  const visible = SECTIONS.filter((s) => patient.has(s.feature));
  const items = includeFamily ? [FAMILY, ...visible] : visible;
  const middle = Math.ceil(items.length / 2);
  const columns = width / fontScale >= 760 && items.length >= 4
    ? [items.slice(0, middle), items.slice(middle)] : [items];
  return (
    <>
      {!!items.length && (
        <View style={styles.columns}>
          {columns.map(column => (
            <Card key={column[0].title} style={styles.group}>
              {column.map((item, index) => (
                <View key={item.title}>
                  {index > 0 && <View style={styles.divider} />}
                  <LinkCard grouped title={t(item.title)} icon={item.icon} href={item.href} />
                </View>
              ))}
            </Card>
          ))}
        </View>
      )}
      {!visible.length && <Notice text={t('home.noSections')} />}
    </>
  );
}

const DOC_KINDS = ['conclusion', 'contract', 'consent', 'offer', 'certificate', 'receipt', 'analysis'] as const;
type DocKind = (typeof DOC_KINDS)[number] | 'media' | 'other';

/** Подпись типа документа; новые типы МИС — «Документ», медиа определяются по media_type. */
export function docKindKey(doc: Doc): DocKind {
  if (isMedia(doc)) return 'media';
  return (DOC_KINDS as readonly string[]).includes(doc.kind) ? (doc.kind as DocKind) : 'other';
}

/** Неизвестный статус МИС показываем как «другое», не ломая экран. */
export function visitStatusKey(status: string) {
  return status === 'created' || status === 'confirmed' || status === 'completed' || status === 'cancelled'
    ? status : 'other';
}

/** Выбор одного варианта из списка (даты, время, клиники). */
export function Chips<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { value: T; label: string; detail?: string }[];
  value: T | null;
  onChange: (value: T) => void;
}) {
  return (
    <View style={styles.chips} accessibilityRole="radiogroup" accessibilityLabel={label}>
      {options.map((option) => {
        const selected = option.value === value;
        const detailed = option.detail !== undefined;
        return (
          <Pressable
            key={option.value}
            accessibilityRole="radio"
            accessibilityState={{ selected, checked: selected }}
            aria-checked={selected}
            accessibilityLabel={detailed ? `${option.label} · ${option.detail}` : option.label}
            onPress={() => onChange(option.value)}
            style={({ pressed }) => [
              styles.chip, detailed && styles.choice, pressed && styles.pressed,
              selected && (detailed ? styles.choiceActive : styles.chipActive),
            ]}>
            {detailed ? (
              <>
                <Ionicons name={selected ? 'checkmark-circle' : 'ellipse-outline'} aria-hidden
                  size={22} color={selected ? colors.primary : colors.textMuted} />
                <View style={styles.choiceText}>
                  <AppText style={styles.choiceTitle}>{option.label}</AppText>
                  <AppText variant="caption" muted>{option.detail}</AppText>
                </View>
              </>
            ) : (
              <AppText style={[styles.chipLabel, selected && styles.activeLabel]}>{option.label}</AppText>
            )}
          </Pressable>
        );
      })}
    </View>
  );
}

export function Badge({ text, tone = 'info' }: { text: string; tone?: 'info' | 'warn' | 'muted' }) {
  const background = tone === 'warn' ? colors.dangerBackground : tone === 'muted' ? colors.raised : colors.tint;
  const color = tone === 'warn' ? colors.danger : tone === 'muted' ? colors.textMuted : colors.primary;
  return (
    <View style={[styles.badge, { backgroundColor: background }]}>
      <AppText variant="caption" style={{ color, fontWeight: '600' }}>
        {text}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  loading: { marginVertical: spacing.lg },
  feedback: { gap: spacing.sm },
  empty: { paddingVertical: spacing.lg, textAlign: 'center' },
  columns: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.md },
  group: { flex: 1, minWidth: 0, padding: 0, gap: 0, overflow: 'hidden' },
  divider: { height: StyleSheet.hairlineWidth, marginLeft: 54, marginRight: spacing.md, backgroundColor: colors.border },
  link: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    padding: spacing.md,
  },
  groupedLink: { borderWidth: 0, borderRadius: 0, paddingVertical: 14, minHeight: 58 },
  groupedTitle: { fontSize: 16, fontWeight: '500', letterSpacing: -0.2 },
  pressed: { backgroundColor: colors.tint },
  linkBody: { flex: 1, minWidth: 0, gap: spacing.xs },
  files: { gap: spacing.xs },
  file: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 44 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  chip: {
    minHeight: 44,
    maxWidth: '100%',
    justifyContent: 'center',
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.raised,
  },
  chipLabel: { fontSize: 15, textAlign: 'center', fontWeight: '500' },
  chipActive: { backgroundColor: colors.primary, borderColor: colors.primary },
  activeLabel: { color: colors.onPrimary },
  choice: {
    width: '100%', flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 12,
    borderRadius: radius.md, backgroundColor: colors.surface,
  },
  choiceActive: { backgroundColor: colors.tint, borderColor: colors.primary },
  choiceText: { flex: 1, flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'baseline', columnGap: spacing.sm },
  choiceTitle: { fontWeight: '500' },
  badge: {
    alignSelf: 'flex-start',
    maxWidth: '100%',
    borderRadius: radius.pill,
    paddingHorizontal: 10,
    paddingVertical: spacing.xs,
  },
});
