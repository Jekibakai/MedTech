import { type ReactNode } from 'react';
import { ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Landscape, Logo } from './Brand';
import { AppText, Card, Eyebrow, LanguageSwitch } from './components';
import { colors, spacing } from './theme';

type AccessLayoutProps = {
  children: ReactNode;
  eyebrow: string;
  title: string;
  accent?: string;
  description: string;
  login?: boolean;
};

export function AccessLayout({ children, eyebrow, title, accent, description, login }: AccessLayoutProps) {
  const { width, height, fontScale } = useWindowDimensions();
  const wide = width / fontScale >= 780;
  const short = wide && height < 810;
  const size = wide ? Math.min(76, width * 0.052) : Math.min(42, width * 0.092);
  const gutter = Math.min(82, width * (width < 1020 ? 0.04 : 0.06));
  return (
    <SafeAreaView style={[styles.container, login && !wide && styles.login]}>
      <ScrollView
        automaticallyAdjustKeyboardInsets
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[
          styles.content,
          wide && styles.wide,
          wide && { paddingHorizontal: gutter },
          short && styles.short,
        ]}
      >
        <View style={styles.header}>
          <Logo />
          {login && <LanguageSwitch compact />}
        </View>
        <View style={[styles.main, wide && styles.columns, short && styles.tightColumns]}>
          {(wide || !login) && (
            <View style={wide && styles.presentation}>
              <Eyebrow>{eyebrow}</Eyebrow>
              <AppText
                variant="title"
                style={{
                  fontSize: size,
                  fontWeight: '600',
                  lineHeight: size * 1.08,
                  letterSpacing: -size * 0.05,
                  marginVertical: wide ? 22 : 12,
                }}
              >
                {title}
                {accent && (
                  <Text style={{ color: colors.primary }}>
                    {'\n'}
                    {accent}
                  </Text>
                )}
              </AppText>
              <AppText muted style={wide && styles.intro}>
                {description}
              </AppText>
              {wide && <Landscape />}
            </View>
          )}
          <Card
            style={
              wide
                ? {
                    ...styles.panel,
                    padding: width >= 1100 && !short ? 36 : 24,
                    gap: short ? 16 : 20,
                  }
                : login
                  ? styles.loginPanel
                  : styles.phonePanel
            }
          >
            {children}
          </Card>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.background },
  content: {
    width: '100%',
    maxWidth: 560,
    alignSelf: 'center',
    flexGrow: 1,
    paddingHorizontal: spacing.md,
    paddingTop: 18,
    paddingBottom: spacing.xl,
  },
  wide: { maxWidth: 1360, paddingTop: 36, paddingBottom: 56 },
  short: { paddingTop: 18, paddingBottom: 18 },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  main: { flexGrow: 1, justifyContent: 'center', gap: spacing.lg, paddingVertical: spacing.xl },
  columns: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: '5%',
    paddingVertical: 48,
  },
  tightColumns: { paddingVertical: 20 },
  presentation: { flex: 1, paddingTop: 42 },
  intro: { fontSize: 19, lineHeight: 29, maxWidth: 465, letterSpacing: -0.25 },

  panel: {
    width: '42%',
    minWidth: 340,
    maxWidth: 468,
    backgroundColor: '#FFFFFF',
    borderColor: '#D9E4E1',
    boxShadow: '0 26px 70px rgba(16,48,45,0.08)',
  },
  login: { backgroundColor: colors.surface },
  loginPanel: { gap: 16, padding: 0, borderWidth: 0, boxShadow: 'none' },
  phonePanel: { gap: 18, padding: 20, backgroundColor: '#FFFFFF' },
});
