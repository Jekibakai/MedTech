import { careWeb } from '@/session/browser';
import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { useSession } from '@/session/store';
import { Button } from '@/ui/components';

export function ClinicEntry() {
  const { i18n } = useTranslation();
  const session = useSession();
  const kk = i18n.language === 'kk';
  const context = session.status === 'signedIn' ? session.context : null;
  if (careWeb)
    return (
      <Button
        variant="secondary"
        icon="arrow-back"
        title={kk ? 'Кабинетке оралу' : 'Вернуться в кабинет'}
        onPress={() => location.assign('/')}
      />
    );
  if (context && (context.child || context.branchId !== 'arai-center')) return null;
  const title = context
    ? kk
      ? 'Емхана қызметтері'
      : 'Сервисы клиники'
    : kk
      ? 'Тіркеуші, басшы немесе көмекші'
      : 'Регистратор, руководитель или помощник';
  return (
    <Button
      variant="secondary"
      icon="business-outline"
      title={title}
      onPress={() => router.push('/clinic')}
    />
  );
}
