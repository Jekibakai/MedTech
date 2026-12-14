import Feather from '@expo/vector-icons/Feather';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';
import type { Role } from '@/session/store';
import { AppText } from '@/ui/components';
import { colors } from '@/ui/theme';

// These are the fictitious profiles in app/web/core.py, enabled only by the demo gateway.
const patients = [
  ['aliya', 'Алия', '+77000000001'],
  ['nurlan', 'Нурлан', '+77000000071'],
  ['dina', 'Дина', '+77000000072'],
  ['arman', 'Арман', '+77000000073'],
  ['madina', 'Мадина', '+77000000074'],
] as const;

type Props = {
  busy: boolean;
  login: (role: Role, phone: string, password: string) => void;
};

export function DemoProfiles({ busy, login }: Props) {
  const { i18n } = useTranslation();
  const t = (ru: string, kk: string) => (i18n.language === 'kk' ? kk : ru);
  const [selected, select] = useState(0);
  const [open, expand] = useState(false);
  const [id, name, phone] = patients[selected];
  const profiles = [
    [
      'patient',
      'user',
      t('Пациент', 'Пациент') + ' · ' + name,
      t('Визиты и назначения', 'Қабылдаулар және тағайындаулар'),
      colors.tint,
      colors.primaryPressed,
    ],
    ['doctor', 'briefcase', t('Врач', 'Дәрігер'), 'Дана Омарова', '#E6EFFB', '#1D4F91'],
    [
      'registrar',
      'clipboard',
      t('Регистратор', 'Тіркеуші'),
      t('Заявки и переносы', 'Өтінімдер мен ауыстырулар'),
      '#F1EAFB',
      '#5B3A8C',
    ],
    [
      'manager',
      'home',
      t('Руководитель', 'Басшы'),
      t('Спрос и расписание', 'Сұраныс пен кесте'),
      '#FFF1D6',
      '#8A5A00',
    ],
    [
      'helper',
      'heart',
      t('Помощник', 'Көмекші'),
      t('Поездки и оплата', 'Сапарлар және төлем'),
      '#FDE9EF',
      '#9C2F55',
    ],
  ] as const;
  return (
    <View style={{ gap: 8 }}>
      {profiles.map(([role, icon, title, hint, backgroundColor, color]) => (
        <Pressable
          key={role}
          accessibilityRole="button"
          accessibilityLabel={title}
          disabled={busy}
          style={({ pressed }) => [styles.row, pressed && styles.pressed]}
          onPress={() => {
            if (role === 'patient') login(role, phone, id + '-demo');
            else if (role === 'doctor') login(role, '+77000000002', 'dana-demo');
            else router.push({ pathname: '/clinic', params: { profile: role } });
          }}
        >
          <View style={[styles.avatar, { backgroundColor }]}>
            <Feather name={icon} size={22} color={color} />
          </View>
          <View style={{ flex: 1 }}>
            <AppText style={styles.bold}>{title}</AppText>
            <AppText variant="caption" muted>
              {hint}
            </AppText>
          </View>
          <Feather name="chevron-right" size={18} color={colors.text} />
        </Pressable>
      ))}
      <AppText variant="caption" style={{ marginTop: 8 }}>
        {t('Пациент для демо', 'Демо пациент')}
      </AppText>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        disabled={busy}
        onPress={() => expand(!open)}
        style={styles.row}
      >
        <AppText style={{ flex: 1 }}>{name}</AppText>
        <Feather name={open ? 'chevron-up' : 'chevron-down'} size={18} color={colors.text} />
      </Pressable>
      {open &&
        patients.map(([key, label], index) => (
          <Pressable
            key={key}
            accessibilityRole="radio"
            accessibilityState={{ checked: index === selected }}
            disabled={busy}
            style={[styles.row, selected === index && styles.pressed]}
            onPress={() => {
              select(index);
              expand(false);
            }}
          >
            <AppText>{label}</AppText>
          </Pressable>
        ))}
      <AppText variant="caption" muted>
        {t('Демо-режим · Все данные вымышлены', 'Демо режим · Барлық дерек ойдан шығарылған')}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 12,
  },
  bold: { fontFamily: 'Manrope_700Bold', fontWeight: '700' },
  avatar: { width: 42, height: 42, borderRadius: 21, alignItems: 'center', justifyContent: 'center' },
  pressed: { borderColor: colors.primary, backgroundColor: colors.tint },
});
