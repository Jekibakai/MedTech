import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { childAge } from '@/patient/extra/care';
import { useSession } from '@/session/store';
import { AppText } from '@/ui/components';
import { colors, spacing } from '@/ui/theme';

/**
 * «Для кого» (6.7): пока открыт профиль ребёнка, полоса видна над каждым экраном пациента —
 * текстом, не только цветом. Нажатие ведёт к выбору профиля.
 */
export function ProfileStrip() {
  const { t } = useTranslation();
  const insets = useSafeAreaInsets();
  const session = useSession();
  const child = session.status === 'signedIn' ? session.context?.child : undefined;
  if (!child) return null;
  const label = t('extra.childStrip', { name: child.name, age: childAge(child.birthYear, new Date()) });
  return (
    <View accessibilityRole="header" style={[styles.strip, { paddingTop: insets.top + spacing.sm }]}>
      <Ionicons aria-hidden name="people-outline" size={18} color={colors.background} />
      <AppText style={styles.text}>{label}</AppText>
      <Pressable accessibilityRole="button" accessibilityLabel={t('extra.changeProfile')} hitSlop={8}
        onPress={() => router.push('/patient/family')}>
        <AppText style={styles.action}>{t('extra.changeProfile')}</AppText>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  strip: {
    flexDirection: 'row', alignItems: 'center', gap: spacing.sm,
    backgroundColor: colors.primary, paddingHorizontal: spacing.md, paddingBottom: spacing.sm,
  },
  text: { flex: 1, color: colors.background, fontWeight: '700' },
  action: { color: colors.background, textDecorationLine: 'underline', fontWeight: '600' },
});
