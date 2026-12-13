import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Modal, Pressable, StyleSheet, View } from 'react-native';

import { formatDate, isoDate } from '@/domain/format';
import { AppText, Button, Card, Screen } from '@/ui/components';
import { colors, radius, spacing } from '@/ui/theme';

export function DatePicker({ value, onChange }: { value: Date; onChange: (date: Date) => void }) {
  const { t } = useTranslation();
  const [month, setMonth] = useState<Date | null>(null);
  const year = (month ?? value).getFullYear();
  const index = (month ?? value).getMonth();
  const start = (new Date(year, index, 1).getDay() + 6) % 7;
  const count = new Date(year, index + 1, 0).getDate();
  const close = () => setMonth(null);
  return (
    <>
      <Pressable accessibilityRole="button" accessibilityHint={t('doctor.pickDate')}
        onPress={() => setMonth(value)} style={({ pressed }) => [styles.trigger, pressed && styles.pressed]}>
        <Ionicons aria-hidden name="calendar-outline" size={18} color={colors.primary} />
        <AppText variant="subtitle" style={styles.dateText}>{formatDate(isoDate(value))}</AppText>
      </Pressable>
      <Modal visible={!!month} onRequestClose={close} animationType="slide">
        <Screen>
          <AppText variant="title" style={styles.heading}>{t('doctor.pickDate')}</AppText>
          <Card style={styles.calendar}>
            <View style={styles.header}>
              <Pressable accessibilityRole="button" accessibilityLabel={t('doctor.previousMonth')}
                onPress={() => setMonth(new Date(year, index - 1, 1))}
                style={({ pressed }) => [styles.chevron, pressed && styles.pressed]}>
                <Ionicons name="chevron-back" size={20} color={colors.primary} />
              </Pressable>
              <AppText variant="subtitle" style={styles.month}>{t('doctor.months').split(' ')[index]} {year}</AppText>
              <Pressable accessibilityRole="button" accessibilityLabel={t('doctor.nextMonth')}
                onPress={() => setMonth(new Date(year, index + 1, 1))}
                style={({ pressed }) => [styles.chevron, pressed && styles.pressed]}>
                <Ionicons name="chevron-forward" size={20} color={colors.primary} />
              </Pressable>
            </View>
            <View style={styles.weekdays}>
              {t('doctor.weekdays').split(' ').map(label => (
                <AppText muted variant="caption" key={label} style={{ flex: 1, textAlign: 'center' }}>{label}</AppText>
              ))}
            </View>
            {Array.from({ length: Math.ceil((count + start) / 7) }, (_, week) => (
              <View key={week} style={{ flexDirection: 'row' }}>
                {Array.from({ length: 7 }, (_, col) => {
                  const day = week * 7 + col - start + 1;
                  if (day < 1 || day > count) return <View key={col} style={{ flex: 1 }} />;
                  const date = new Date(year, index, day);
                  const selected = isoDate(date) === isoDate(value);
                  return (
                    <Pressable key={col} accessibilityRole="button" accessibilityState={{ selected }} aria-selected={selected}
                      accessibilityLabel={formatDate(isoDate(date)) ?? undefined}
                      onPress={() => { onChange(date); close(); }}
                      style={({ pressed }) => [styles.day, pressed && styles.pressed]}>
                      <View style={[styles.number, selected && styles.selected]}>
                        <AppText style={{ color: selected ? colors.onPrimary : colors.text }}>{day}</AppText>
                      </View>
                    </Pressable>
                  );
                })}
              </View>
            ))}
          </Card>
          <View style={styles.back}>
            <Button title={t('common.back')} variant="secondary" onPress={close} />
          </View>
        </Screen>
      </Modal>
    </>
  );
}

const styles = StyleSheet.create({
  trigger: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center',
    minHeight: 44, flexShrink: 1, gap: spacing.sm,
  },
  dateText: { flexShrink: 1, color: colors.primary, fontVariant: ['tabular-nums'], textAlign: 'center' },
  heading: { textAlign: 'center' },
  calendar: { width: '100%', maxWidth: 448, alignSelf: 'center', paddingHorizontal: spacing.sm, gap: spacing.xs },
  header: {
    flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center',
    paddingHorizontal: spacing.sm, paddingBottom: spacing.sm,
  },
  month: { flexShrink: 1, textAlign: 'center' },
  chevron: {
    width: 44, height: 44, alignItems: 'center', justifyContent: 'center',
    backgroundColor: colors.raised, borderRadius: radius.pill,
  },
  weekdays: { flexDirection: 'row', paddingVertical: spacing.sm, borderTopWidth: 1, borderTopColor: colors.border },
  day: { flex: 1, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  number: { width: '100%', maxWidth: 40, minHeight: 40, alignItems: 'center', justifyContent: 'center', borderRadius: radius.pill },
  selected: { backgroundColor: colors.primary },
  pressed: { opacity: 0.65 },
  back: { width: '100%', maxWidth: 448, alignSelf: 'center' },
});
