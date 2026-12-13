import Ionicons from '@expo/vector-icons/Ionicons';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';

import { ru } from '@/i18n/ru';

import { AppText } from './components';
import { colors, spacing } from './theme';

type FeatureCode = keyof typeof ru.features;

function isKnown(code: string): code is FeatureCode {
  return code in ru.features;
}

/** Функции МИС филиала (BranchAccess.features) понятными словами; неизвестный код — как есть. */
export function FeatureList({ features, compact }: { features: string[]; compact?: boolean }) {
  const { t } = useTranslation();
  if (features.length === 0) return null;
  const labels = features.map((code) => (isKnown(code) ? t(`features.${code}`) : code));
  if (compact) {
    return (
      <AppText variant="caption" muted>
        {labels.join(' · ')}
      </AppText>
    );
  }
  return (
    <View style={styles.features}>
      {labels.map((label) => (
        <View key={label} style={styles.item}>
          <Ionicons aria-hidden name="checkmark" size={17} color={colors.primary} />
          <AppText variant="caption" style={{ flexShrink: 1 }}>{label}</AppText>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  features: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, marginBottom: 6 },
  item: { flexDirection: 'row', alignItems: 'center', gap: 6, flexBasis: 170, flexGrow: 1 },
});
