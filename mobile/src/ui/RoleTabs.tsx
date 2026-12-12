import Ionicons from '@expo/vector-icons/Ionicons';
import { Tabs } from 'expo-router';
import type { ComponentProps } from 'react';
import { useTranslation } from 'react-i18next';
import { useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { TranslationKey } from '@/i18n';

import { Logo } from './Brand';
import { colors, radius } from './theme';

export type TabSpec = {
  /** Имя файла маршрута внутри группы. */
  name: string;
  /** Ключ перевода заголовка. */
  title: TranslationKey;
  icon: ComponentProps<typeof Ionicons>['name'];
};

/** Keep the same tab navigator and routes when moving between phone and desktop widths. */
export function RoleTabs({ tabs }: { tabs: TabSpec[] }) {
  const { t } = useTranslation();
  const { width, fontScale } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const desktop = width / fontScale >= 920;
  const margin = Math.max(32, (width - 1096) / 2);
  const navigationWidth = Math.min(tabs.length * 148, width - 2 * margin - 148);
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.primary,
        tabBarInactiveTintColor: colors.textMuted,
        tabBarPosition: desktop ? 'top' : 'bottom',
        tabBarLabelPosition: desktop ? 'beside-icon' : 'below-icon',
        tabBarLabelStyle: { fontWeight: '600', fontSize: desktop ? 15 : width < 360 ? 10 : 11 },
        tabBarActiveBackgroundColor: desktop ? colors.tint : undefined,
        tabBarItemStyle: desktop ? { borderRadius: radius.pill, overflow: 'hidden', marginHorizontal: 3 } : { paddingVertical: 6 },
        tabBarStyle: desktop ? {
          height: 88 + insets.top, paddingTop: 22 + insets.top, paddingBottom: 22,
          paddingLeft: width - navigationWidth - margin, paddingRight: margin,
          backgroundColor: colors.background, borderBottomColor: colors.border,
        } : {
          height: 66 + insets.bottom, backgroundColor: colors.surface, borderTopColor: colors.border,
        },
        tabBarBackground: desktop ? () => (
          <View style={{ marginLeft: margin, marginTop: insets.top + 24, alignSelf: 'flex-start' }}>
            <Logo />
          </View>
        ) : undefined,
        sceneStyle: { backgroundColor: colors.background },
      }}
    >
      {tabs.map((tab) => (
        <Tabs.Screen
          key={tab.name}
          name={tab.name}
          options={{
            title: t(tab.title),
            tabBarIcon: ({ focused, size }) => (
              <Ionicons aria-hidden name={tab.icon} size={desktop ? 19 : Math.min(size, 23)}
                color={focused ? colors.primary : colors.textMuted} />
            ),
          }}
        />
      ))}
    </Tabs>
  );
}
