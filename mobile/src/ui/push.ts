import Constants from 'expo-constants';
import { Platform } from 'react-native';

export const canRegisterPush = Platform.OS === 'ios' ||
  (Platform.OS === 'android' && Constants.appOwnership !== 'expo' &&
    Constants.expoConfig?.extra?.androidPush === true);

export async function enableForegroundNotifications() {
  if (!canRegisterPush) return;
  const notifications = await import('expo-notifications');
  notifications.setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: true,
      shouldSetBadge: false,
    }),
  });
}
