import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Constants from 'expo-constants';
import { useTranslation } from 'react-i18next';
import { Platform } from 'react-native';

import { api, unwrap } from '@/api/client';
import type { components } from '@/api/schema';
import { contextHeaders } from '@/patient/data';
import type { SelectedContext } from '@/session/store';

import { AppText, Button, Card, Notice } from './components';

import { canRegisterPush } from './push';

type Channel = components['schemas']['Options']['channel'];

async function registerDevice() {
  const projectId = Constants.easConfig?.projectId ?? Constants.expoConfig?.extra?.eas?.projectId;
  if (!projectId || !canRegisterPush) throw Error('build');
  const notifications = await import('expo-notifications');
  if (Platform.OS === 'android') {
    await notifications.setNotificationChannelAsync('mydoc', {
      name: 'MyDoc', importance: notifications.AndroidImportance.DEFAULT,
    });
  }
  if (!(await notifications.requestPermissionsAsync()).granted) throw Error('permission');
  return (await notifications.getExpoPushTokenAsync({ projectId })).data;
}

export function NotificationSettings({ context }: { context: SelectedContext }) {
  const { i18n } = useTranslation();
  const kk = i18n.language.startsWith('kk');
  const tr = (ru: string, kz: string) => kk ? kz : ru;
  const cache = useQueryClient();
  const queryKey = ['notifications', context];
  const params = { header: contextHeaders(context) };
  const options = useQuery({
    queryKey,
    queryFn: () => unwrap(api.GET('/api/v1/context/notifications', { params })),
  });
  const update = useMutation({
    mutationFn: async (channel: Channel) => {
      const push_token = channel === 'push' ? await registerDevice() : undefined;
      return unwrap(api.PUT('/api/v1/context/notifications', {
        params, body: { channel, push_token, language: kk ? 'kk' : 'ru' },
      }));
    },
    onSuccess: data => cache.setQueryData(queryKey, data),
  });
  const current = options.data;
  if (!current || (!current.push && !current.whatsapp)) return null;
  const choices: [Channel, string][] = [['off', tr('Выключены', 'Өшірулі')]];
  if (current.push && canRegisterPush) choices.push(['push', 'Push']);
  if (current.whatsapp) choices.push(['whatsapp', 'WhatsApp']);
  return <Card>
    <AppText variant="subtitle">{tr('Уведомления филиала', 'Филиал хабарландырулары')}</AppText>
    <AppText muted>{tr('Один канал на время сессии. В сообщении нет медицинских данных.',
      'Сеанс кезінде бір арна. Хабарламада медициналық деректер жоқ.')}</AppText>
    {current.push && Platform.OS === 'android' && !canRegisterPush && (
      <Notice text={tr('Для push установите Android-сборку MyDoc с Firebase.',
        'Push үшін Firebase қосылған MyDoc Android жинағын орнатыңыз.')} />
    )}
    {choices.map(([channel, label]) => <Button key={channel} title={label}
      variant={current.channel === channel ? 'primary' : 'secondary'}
      disabled={update.isPending || current.channel === channel}
      onPress={() => update.mutate(channel)} />)}
    {update.isError && <Notice tone="error" text={update.error.message === 'permission'
      ? tr('Разрешите уведомления в настройках телефона.', 'Телефон баптауларында хабарландыруларға рұқсат беріңіз.')
      : tr(
      'Не удалось изменить канал. Для push нужна сборка приложения с разрешением на уведомления.',
      'Арнаны өзгерту мүмкін болмады. Push үшін қолданба жинағы және хабарландыруға рұқсат қажет.')} />}
  </Card>;
}
