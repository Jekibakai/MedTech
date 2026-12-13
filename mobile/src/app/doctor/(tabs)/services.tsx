import { SafeAreaView } from 'react-native-safe-area-context';

import { FollowupRoute } from '@/followup/Screens';
import { colors } from '@/ui/theme';

/** Вкладка врача «Сервисы»: контроль назначений, проверки, сообщения, второе мнение, QR. */
export default function Screen() {
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={['top', 'left', 'right']}>
      <FollowupRoute initial={{ name: 'more' }} header={false} />
    </SafeAreaView>
  );
}
