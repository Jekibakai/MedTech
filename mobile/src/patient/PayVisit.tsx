import { useQueryClient } from '@tanstack/react-query';
import { useMemo } from 'react';
import { Linking } from 'react-native';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import type { components } from '@/api/schema';
import { AppText, Button, Notice } from '@/ui/components';
import { errorText } from '@/ui/errorText';

import type { PatientScope } from './data';
import { type SafeOperation, useSafeSubmit } from './safeSubmit';

type Payment = components['schemas']['Payment'];

/** Ссылка Kaspi/WebKassa приходит из МИС; открываем только http(s). */
export async function openCheckout(url: string): Promise<boolean> {
  if (!/^https?:\/\//i.test(url)) return false;
  try {
    await Linking.openURL(url);
    return true;
  } catch {
    return false;
  }
}

/**
 * 3.10 Оплата визита через МИС: ключ идемпотентности, после обрыва — сначала статус по ключу
 * (GET /payments/status), повтор создания только при 404. Сумму и статус задаёт МИС, списание
 * выполняет действующая интеграция WebKassa/Kaspi — приложение лишь открывает ссылку.
 */
export function PayVisit({ patient, visitId }: { patient: PatientScope; visitId: string }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const pay = useSafeSubmit(
    useMemo<SafeOperation<Payment>>(
      () => ({
        create: (key) =>
          unwrap(
            api.POST('/api/v1/patient/payments', {
              params: { header: { ...patient.headers, 'Idempotency-Key': key } },
              body: { visit_id: visitId },
            }),
          ),
        status: (key) =>
          unwrap(
            api.GET('/api/v1/patient/payments/status', {
              params: { header: { ...patient.headers, 'Idempotency-Key': key } },
            }),
          ),
      }),
      [patient.headers, visitId],
    ),
  );

  const start = async () => {
    const payment = await pay.submit();
    if (!payment) return;
    void queryClient.invalidateQueries({ queryKey: ['patient', patient.scope, 'payments'] });
    // Ключ не меняем: повторное нажатие вернёт тот же платёж из МИС, а не создаст второй.
    if (payment.checkout_url) await openCheckout(payment.checkout_url);
  };

  return (
    <>
      <AppText variant="caption" muted>
        {t('payments.payHint')}
      </AppText>
      {pay.error !== null && (
        <Notice tone="error" text={pay.uncertain ? t('safe.uncertain') : errorText(pay.error, t)} />
      )}
      <Button
        title={pay.uncertain ? t('safe.checkAndRetry') : t('payments.pay')}
        loading={pay.pending}
        onPress={start}
      />
    </>
  );
}
