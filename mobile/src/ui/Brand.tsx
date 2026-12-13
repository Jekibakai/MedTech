import { useId } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';
import Svg, { Defs, RadialGradient, Rect, Stop } from 'react-native-svg';

import { colors } from './theme';

export function Logo() {
  return (
    <View style={styles.logo} accessible accessibilityLabel="MyDoc">
      <Image aria-hidden source={require('@/assets/images/mydoc-mark.png')} style={styles.mark} />
      <Text style={styles.wordmark}>MyDoc</Text>
    </View>
  );
}

/** The background remains stationary underneath scrolling content. */
export function Glow({ panel = false }: { panel?: boolean }) {
  const id = useId();
  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none" aria-hidden>
      <Svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">
        <Defs>
          <RadialGradient id={id} cx={panel ? '94%' : '67%'} cy={panel ? '0%' : '26%'} r={panel ? '52%' : '74%'}>
            <Stop offset="0" stopColor="#956AF1" stopOpacity={panel ? 0.21 : 0.16} />
            <Stop offset="1" stopColor="#956AF1" stopOpacity={0} />
          </RadialGradient>
        </Defs>
        <Rect width="100" height="100" fill={`url(#${id})`} />
      </Svg>
    </View>
  );
}

const styles = StyleSheet.create({
  logo: { flexDirection: 'row', alignItems: 'center', gap: 11 },
  mark: { width: 40, height: 40, boxShadow: '0 4px 22px rgba(141, 90, 255, 0.26)', borderRadius: 12 },
  wordmark: { color: colors.text, fontSize: 24, fontWeight: '700', letterSpacing: -1 },
});
