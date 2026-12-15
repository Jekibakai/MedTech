import Ionicons from '@expo/vector-icons/Ionicons';
import { useNetInfo } from '@react-native-community/netinfo';
import { type ComponentProps, type ComponentRef, type ReactNode, type Ref, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  type TextProps,
  useWindowDimensions,
  View,
  type ViewStyle,
} from 'react-native';
import { type Edges, SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';

import { LANGUAGES, type TranslationKey, setLanguage } from '@/i18n';


import { colors, radius, spacing, typography } from './theme';

type Icon = ComponentProps<typeof Ionicons>['name'];

export function Screen({
  children, wide, edges = ['top', 'left', 'right'], scrollRef,
}: { children: ReactNode; wide?: boolean; edges?: Edges; scrollRef?: Ref<ComponentRef<typeof ScrollView>> }) {
  const { width } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  return (
    <SafeAreaView style={styles.screen} edges={edges}>

      <ScrollView
        ref={scrollRef}
        automaticallyAdjustKeyboardInsets
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[
          styles.screenContent,
          width >= 760 && styles.desktopContent,
          { maxWidth: wide ? 1160 : 800, paddingBottom: insets.bottom + spacing.xl },
        ]}>
        {children}
      </ScrollView>
    </SafeAreaView>
  );
}

export function AppText({
  variant = 'body',
  muted,
  style,
  ...props
}: TextProps & { variant?: keyof typeof typography; muted?: boolean }) {
  return (
    <Text
      {...props}
      accessibilityRole={variant === 'title' ? 'header' : props.accessibilityRole}
      style={[typography[variant], { color: muted ? colors.textMuted : colors.text }, style]}
    />
  );
}

export function Eyebrow({ children }: { children: ReactNode }) {
  return (
    <View style={styles.eyebrowRow}>
      <View style={styles.dot} />
      <AppText variant="caption" style={styles.eyebrow}>{children}</AppText>
    </View>
  );
}

export function Card({ children, style, glow }: { children: ReactNode; style?: ViewStyle; glow?: boolean }) {
  return (
    <View style={[styles.card, glow && {borderColor:colors.primary}, style]}>

      {children}
    </View>
  );
}

export function Button({
  title, onPress, variant = 'primary', loading = false, disabled = false, icon, accessibilityLabel,
}: {
  title: string;
  /** Подпись для экранного диктора, если одинаковых кнопок несколько (например, «Удалить: файл»). */
  accessibilityLabel?: string;
  onPress: () => void;
  variant?: 'primary' | 'secondary';
  loading?: boolean;
  disabled?: boolean;
  icon?: Icon;
}) {
  const primary = variant === 'primary';
  const inactive = disabled || loading;
  const color = primary ? colors.onPrimary : colors.primary;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? title}
      accessibilityState={{ disabled: inactive, busy: loading }}
      aria-busy={loading}
      disabled={inactive}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        primary ? styles.buttonPrimary : styles.buttonSecondary,
        pressed && { backgroundColor: primary ? colors.primaryPressed : colors.tint },
        disabled && !loading && styles.buttonInactive,
      ]}>
      {loading ? (
        <ActivityIndicator color={color} />
      ) : (
        <>
          {icon && <Ionicons aria-hidden name={icon} size={19} color={color} />}
          <Text style={[typography.body, styles.buttonText, { color }]}>{title}</Text>
        </>
      )}
    </Pressable>
  );
}

export function Notice({ text, tone = 'info' }: { text: string; tone?: 'info' | 'error' }) {
  const error = tone === 'error';
  return (
    <View accessibilityRole="alert" style={[styles.notice, error && styles.noticeError]}>
      <Ionicons aria-hidden name={error ? 'alert-circle-outline' : 'information-circle-outline'}
        size={21} color={error ? colors.danger : colors.primary} />
      <AppText style={{ flex: 1, color: error ? colors.danger : colors.text }}>{text}</AppText>
    </View>
  );
}

/** Переключатель из нескольких вариантов (язык, роль, способ входа). */
export function Segmented<T extends string>({
  options, value, onChange, label, compact,
}: {
  options: readonly { value: T; label: string; icon?: Icon; abbreviation?: string }[];
  value: T;
  onChange: (value: T) => void;
  label: string;
  compact?: boolean;
}) {
  return (
    <View style={[styles.segment, compact && styles.compact]} accessibilityRole="radiogroup" accessibilityLabel={label}>
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <Pressable
            key={option.value}
            accessibilityRole="radio"
            accessibilityLabel={option.label}
            accessibilityState={{ selected, checked: selected }}
            aria-checked={selected}
            onPress={() => onChange(option.value)}
            style={({ pressed }) => [
              styles.segmentItem, compact && styles.compactItem,
              selected && styles.segmentItemActive, pressed && styles.segmentPressed,
            ]}>
            {option.icon && <Ionicons aria-hidden name={option.icon} size={18}
              color={selected ? colors.primary : colors.textMuted} />}
            <Text style={[styles.option, compact && styles.shortLabel, selected && styles.selected]}>
              {compact ? option.abbreviation : option.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function LanguageSwitch({ compact }: { compact?: boolean }) {
  const { t, i18n } = useTranslation();
  return (
    <Segmented
      compact={compact}
      label={t('common.language')}
      value={i18n.resolvedLanguage === 'kk' ? 'kk' : 'ru'}
      onChange={setLanguage}
      options={LANGUAGES.map((language) => ({
        value: language, label: t(`languages.${language}`), abbreviation: language === 'ru' ? 'РУС' : 'ҚАЗ',
      }))}
    />
  );
}

export function Field({
  label, error, hint, icon, ...props
}: ComponentProps<typeof TextInput> & { label: string; error?: string | null; hint?: string; icon?: Icon }) {
  const [focused, setFocused] = useState(false);
  const messageId = useId();
  return (
    <View style={styles.field}>
      <AppText variant="caption" style={styles.label}>{label}</AppText>
      <View style={[
        styles.inputFrame, focused && styles.focused, !!error && styles.invalid,
        props.editable === false && styles.inputReadOnly,
      ]}>
        {icon && <Ionicons aria-hidden name={icon} size={19} color={focused ? colors.primary : colors.textMuted} />}
        <TextInput
          {...props}
          accessibilityLabel={label}
          accessibilityHint={error ?? hint ?? props.accessibilityHint}
          aria-describedby={error || hint ? messageId : undefined}
          aria-invalid={!!error}
          placeholderTextColor="#5B6F6C"
          selectionColor={colors.primary}
          onFocus={(event) => { setFocused(true); props.onFocus?.(event); }}
          onBlur={(event) => { setFocused(false); props.onBlur?.(event); }}
          style={[typography.body, styles.input, props.style]}
        />
      </View>
      {error ? (
        <AppText nativeID={messageId} accessibilityRole="alert" variant="caption" style={{ color: colors.danger }}>
          {error}
        </AppText>
      ) : hint && (
        <AppText nativeID={messageId} variant="caption" muted>{hint}</AppText>
      )}
    </View>
  );
}

export function InfoRow({ label, value }: { label: string; value: string | null }) {
  const { t } = useTranslation();
  return (
    <View style={styles.info}>
      <AppText variant="caption" muted>{label}</AppText>
      <AppText muted={!value}>{value || t('common.noData')}</AppText>
    </View>
  );
}

export function OfflineBanner() {
  const { t } = useTranslation();
  const { isConnected } = useNetInfo();
  const insets = useSafeAreaInsets();
  if (isConnected !== false) return null;
  return (
    <View accessibilityRole="alert" style={[styles.offline, { paddingTop: insets.top + spacing.sm }]}>
      <Text style={[typography.caption, { color: colors.onPrimary }]}>{t('common.offline')}</Text>
    </View>
  );
}

export function Placeholder({ titleKey, task }: { titleKey: TranslationKey; task: string }) {
  const { t } = useTranslation();
  return (
    <Screen>
      <AppText variant="title">{t(titleKey)}</AppText>
      <Card>
        <AppText muted>{t('common.comingSoon', { task })}</AppText>
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  screenContent: { padding: spacing.md, paddingTop: spacing.lg, gap: spacing.md, width: '100%', alignSelf: 'center' },
  desktopContent: { padding: spacing.xl, paddingTop: 40, gap: 20 },
  eyebrowRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  eyebrow: { color: '#006B61', fontSize: 12, fontWeight: '600', textTransform: 'uppercase', letterSpacing: 1.6, flexShrink: 1 },
  dot: { width: 7, height: 7, borderRadius: 4, backgroundColor: colors.primary },
  card: {
    backgroundColor: colors.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border,
    padding: 18, gap: 12, boxShadow: '0 2px 12px rgba(16,48,45,0.06)',
  },

  button: {
    minHeight: 50, borderRadius: radius.pill, paddingHorizontal: 18, paddingVertical: 11,
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: spacing.sm,
  },
  buttonPrimary: { backgroundColor: colors.primary },
  buttonSecondary: { backgroundColor: colors.surface, borderWidth: 1, borderColor: '#D9E4E1' },
  buttonInactive: { opacity: 0.76 },
  buttonText: { fontFamily:'Manrope_600SemiBold', fontWeight: '600', textAlign: 'center', flexShrink: 1 },
  notice: { flexDirection: 'row', gap: 10, borderRadius: radius.md, padding: spacing.md, backgroundColor: colors.tint },
  noticeError: { backgroundColor: colors.dangerBackground },
  segment: { flexDirection: 'row', backgroundColor: '#F4F7F6', borderRadius: radius.pill, padding: 4 },
  compact: { alignSelf: 'center', padding: 3, borderWidth: 1, borderColor: colors.border },
  segmentItem: {
    flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', minHeight: 44,
    borderWidth: 1, borderColor: 'transparent', borderRadius: radius.pill, padding: 6, gap: 7,
  },
  compactItem: { flex: 0, flexBasis: 'auto', minWidth: 58, paddingHorizontal: 12 },
  segmentItemActive: { backgroundColor: colors.surface, boxShadow: '0 2px 8px rgba(16,48,45,0.10)' },
  segmentPressed: { backgroundColor: colors.tint },
  option: { color: colors.textMuted, fontSize: 15, fontWeight: '500', textAlign: 'center', flexShrink: 1 },
  shortLabel: { fontSize: 13 },
  selected: { color: colors.primaryPressed, fontWeight: '600' },
  field: { gap: 7 },
  label: { color: '#12302E', fontWeight: '500' },
  inputFrame: {
    borderWidth: 1, borderColor: '#D9E4E1', borderRadius: radius.md, backgroundColor: '#FFFFFF',
    flexDirection: 'row', alignItems: 'center', paddingHorizontal: 15, gap: 11,
  },
  input: { flex: 1, minWidth: 0, minHeight: 48, color: colors.text, paddingVertical: 12 },
  inputReadOnly: { backgroundColor: colors.background },
  focused: { borderColor: colors.primary, boxShadow: '0 0 0 3px rgba(0, 107, 97, 0.16)' },
  invalid: { borderColor: colors.danger },
  info: { gap: 2 },
  offline: {
    position: 'absolute', top: 0, left: 0, right: 0, zIndex: 10, backgroundColor: colors.danger,
    paddingHorizontal: spacing.md, paddingBottom: spacing.sm,
  },
});
