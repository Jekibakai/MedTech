import { type ReactNode, useId } from 'react';
import { ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Svg, { Defs, LinearGradient, Path, Stop } from 'react-native-svg';

import { Glow, Logo } from './Brand';
import { AppText, Card, Eyebrow, LanguageSwitch } from './components';
import { colors, spacing } from './theme';

// A family of Bézier curves following the pulse in the MyDoc mark.
function Pulse({ compact = false }: { compact?: boolean }) {
  const id = useId();
  return (
    <View pointerEvents="none" aria-hidden style={compact ? styles.smallTrace : styles.trace}>
      <Svg width="100%" height="100%" viewBox="0 0 800 220">
        <Defs>
          <LinearGradient id={id} x1="0%" x2="100%" y1="0%" y2="0%">
            <Stop offset="0" stopColor="#7349D5" stopOpacity={0} />
            <Stop offset="0.22" stopColor="#9260F1" />
            <Stop offset="0.51" stopColor="#CBABFF" />
            <Stop offset="0.67" stopColor="#9960FF" />
            <Stop offset="1" stopColor="#6034BA" stopOpacity={0} />
          </LinearGradient>
        </Defs>
        {Array.from({ length: 32 }, (_, index) => {
          const t = index / 31;
          const curl = Math.sin(Math.PI * t);
          return (
            <Path key={index} fill="none" stroke={`url(#${id})`} strokeWidth={1.2}
              opacity={0.23 + 0.46 * t * t}
              d={`M0 ${110 + 26 * t}
                C100 ${196 - 138 * t} 148 ${20 + 167 * t} 235 ${110 + 15 * t}
                S300 ${61 + 108 * t} 338 ${119 - 16 * t}
                C366 ${162 - 98 * t} ${374 + 37 * t} ${12 + 72 * t} ${391 + 38 * t} ${12 + 72 * t}
                C${413 + 36 * t} ${12 + 72 * t} ${414 + 32 * t} ${202 - 70 * t} ${445 + 28 * t} ${202 - 70 * t}
                C${473 + 25 * t} ${202 - 70 * t} 473 ${72 + 32 * t} 516 ${82 + 34 * t}
                C570 ${100 + 53 * t} 605 ${185 - 110 * t} 672 ${121 - 38 * curl}
                S755 ${110 - 34 * t} 800 112`} />
          );
        })}
      </Svg>
    </View>
  );
}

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
    <SafeAreaView style={styles.container}>
      <Glow />
      <ScrollView automaticallyAdjustKeyboardInsets keyboardShouldPersistTaps="handled"
        contentContainerStyle={[
          styles.content, wide && styles.wide, wide && { paddingHorizontal: gutter }, short && styles.short,
        ]}>
        <View style={styles.header}>
          <Logo />
          {login && <LanguageSwitch compact />}
        </View>
        <View style={[styles.main, wide && styles.columns, short && styles.tightColumns]}>
          {!wide && login && height >= 780 && <Pulse compact />}
          {(wide || !login) && (
            <View style={wide && styles.presentation}>
              <Eyebrow>{eyebrow}</Eyebrow>
              <AppText variant="title" style={{
                fontSize: size, fontWeight: '600', lineHeight: size * 1.08, letterSpacing: -size * 0.05,
                marginVertical: wide ? 22 : 12,
              }}>
                {title}
                {accent && <Text style={{ color: colors.primary }}>{'\n'}{accent}</Text>}
              </AppText>
              <AppText muted style={wide && styles.intro}>{description}</AppText>
              {wide && <Pulse />}
            </View>
          )}
          <Card glow style={wide ? {
            ...styles.panel, padding: width >= 1100 && !short ? 36 : 24, gap: short ? 16 : 20,
          } : styles.phonePanel}>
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
    width: '100%', maxWidth: 560, alignSelf: 'center', flexGrow: 1,
    paddingHorizontal: spacing.md, paddingTop: 18, paddingBottom: spacing.xl,
  },
  wide: { maxWidth: 1360, paddingTop: 36, paddingBottom: 56 },
  short: { paddingTop: 18, paddingBottom: 18 },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  main: { flexGrow: 1, justifyContent: 'center', gap: spacing.lg, paddingVertical: spacing.xl },
  columns: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: '5%', paddingVertical: 48 },
  tightColumns: { paddingVertical: 20 },
  presentation: { flex: 1, paddingTop: 42 },
  intro: { fontSize: 19, lineHeight: 29, maxWidth: 465, letterSpacing: -0.25 },
  trace: { width: '132%', marginLeft: '-20%', marginTop: 26, aspectRatio: 800 / 220 },
  smallTrace: { width: '100%', maxWidth: 370, alignSelf: 'center', aspectRatio: 800 / 220, opacity: 0.9 },
  panel: {
    width: '42%', minWidth: 340, maxWidth: 468, backgroundColor: '#17151F',
    borderColor: '#443C55', boxShadow: '0 26px 70px rgba(5, 3, 12, 0.30)',
  },
  phonePanel: { gap: 18, padding: 20, backgroundColor: '#17151F' },
});
