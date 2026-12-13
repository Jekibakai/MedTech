import Ionicons from '@expo/vector-icons/Ionicons';
import { randomUUID } from 'expo-crypto';
import { router } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AppState, Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import type { components } from '@/api/schema';
import { pageHref } from '@/followup/Provider';
import { AppText } from '@/ui/components';
import { colors, radius, spacing } from '@/ui/theme';

import type { Role } from '@/session/store';

import { usePatient } from './data';

type Reminder = components['schemas']['Reminder'];

const POLL_MS = 60_000;

/**
 * Напоминания о задачах лечения, пока приложение открыто (push не подключён).
 * Перед показом каждое событие «забирается» на сервере (`POST /reminders/{task}/claim`):
 * его получает только одно устройство пациента, на остальных — 409, и они молчат.
 * Текст нейтральный, без медицинских подробностей (правило уведомлений).
 */
export function ReminderBanner() {
  const patient = usePatient();
  if (!patient.has('care')) return null;
  const { role, clinicId, branchId } = patient.context;
  // Новый контекст клиники — новый компонент: свои события, ключи и показанное.
  return <Watcher key={patient.scope} role={role} clinicId={clinicId} branchId={branchId} />;
}

function Watcher({ role, clinicId, branchId }: { role: Role; clinicId: string; branchId: string }) {
  const { t, i18n } = useTranslation();
  const insets = useSafeAreaInsets();
  const [shown, setShown] = useState<Reminder>();
  // Ключ на событие: при обрыве связи повторяем с тем же ключом, а не создаём новое действие.
  const keys = useRef(new Map<string, string>());
  const done = useRef(new Set<string>());
  const busy = useRef(false);

  const poll = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    const headers = { 'X-Role': role, 'X-Clinic-Id': clinicId, 'X-Branch-Id': branchId };
    try {
      const list = await unwrap(api.GET('/api/v1/patient/reminders', { params: { header: headers } }));
      for (const item of list) {
        if (!item.ready || done.current.has(item.event_id)) continue;
        const key = keys.current.get(item.event_id) ?? randomUUID();
        keys.current.set(item.event_id, key);
        try {
          await unwrap(api.POST('/api/v1/patient/reminders/{task_id}/claim', {
            params: { header: { ...headers, 'Idempotency-Key': key }, path: { task_id: item.task_id } },
            body: { event_id: item.event_id },
          }));
          done.current.add(item.event_id);
          setShown(item);
          break; // одно уведомление за раз
        } catch (error) {
          // 409 — уже показано на другом устройстве или событие устарело; 4xx не повторяем.
          if (error instanceof ApiError && error.status < 500) done.current.add(item.event_id);
          else break;
        }
      }
    } catch {
      // Нет связи или прав — попробуем при следующем опросе; ошибку не показываем поверх экрана.
    } finally {
      busy.current = false;
    }
  }, [role, clinicId, branchId]);

  useEffect(() => {
    const first = setTimeout(() => void poll(), 0);
    const timer = setInterval(() => { if (AppState.currentState === 'active') void poll(); }, POLL_MS);
    const sub = AppState.addEventListener('change', state => { if (state === 'active') void poll(); });
    return () => { clearTimeout(first); clearInterval(timer); sub.remove(); };
  }, [poll]);

  if (!shown) return null;
  const text = i18n.language.startsWith('kk') ? shown.text_kk : shown.text;
  const open = () => {
    setShown(undefined);
    router.push(pageHref('patient', { name: 'task', id: shown.task_id }));
  };
  return (
    <View pointerEvents="box-none" style={[styles.wrap, { top: insets.top + spacing.sm }]}>
      <View accessibilityRole="alert" accessibilityLiveRegion="polite" style={styles.banner}>
        <Pressable accessibilityRole="button" accessibilityHint={t('reminder.open')} onPress={open} style={styles.body}>
          <Ionicons aria-hidden name="notifications-outline" size={22} color={colors.primary} />
          <View style={styles.text}>
            <AppText style={styles.title}>{t('reminder.title')}</AppText>
            <AppText>{text}</AppText>
            <AppText variant="caption" style={{ color: colors.primary }}>{t('reminder.open')}</AppText>
          </View>
        </Pressable>
        <Pressable accessibilityRole="button" accessibilityLabel={t('reminder.close')} hitSlop={12}
          onPress={() => setShown(undefined)} style={styles.close}>
          <Ionicons name="close" size={20} color={colors.textMuted} />
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { position: 'absolute', left: spacing.md, right: spacing.md, zIndex: 10, elevation: 10 },
  banner: {
    flexDirection: 'row', alignItems: 'flex-start', gap: spacing.sm,
    backgroundColor: colors.raised, borderColor: colors.primary, borderWidth: 1, borderRadius: radius.lg,
    padding: spacing.md, shadowColor: '#000', shadowOpacity: 0.3, shadowRadius: 12, shadowOffset: { width: 0, height: 4 },
  },
  body: { flex: 1, flexDirection: 'row', gap: spacing.md },
  text: { flex: 1, gap: spacing.xs },
  title: { fontWeight: '600' },
  close: { padding: spacing.xs },
});
