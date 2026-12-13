import { Alert } from 'react-native';
import { useTranslation } from 'react-i18next';

import { formatMoney } from '@/domain/format';
import { useDocuments, usePatient, usePayments } from '@/patient/data';
import { openCheckout } from '@/patient/PayVisit';
import { Badge, FileLinks, PlaceLine, QueryState } from '@/patient/ui';
import { AppText, Button, Card, InfoRow, Screen } from '@/ui/components';

const STATUS_TONE = { pending: 'warn', paid: 'info', failed: 'warn', refunded: 'muted' } as const;

/**
 * 3.10 Платежи выбранной клиники: стоимость, предоплата, статус из МИС, чеки.
 * Другая клиника — смена контекста в профиле (платежи раздельны по клиникам).
 */
export default function PaymentsScreen() {
  const { t } = useTranslation();
  const patient = usePatient();
  const payments = usePayments(patient);
  const documents = useDocuments(patient, patient.has('documents'));

  return (
    <Screen>
      <AppText variant="caption" muted>
        {t('payments.clinicOnly', { clinic: patient.current?.clinicName ?? '' })}
      </AppText>
      <QueryState query={payments} empty={t('payments.empty')} isEmpty={(items) => items.length === 0}>
        {(items) =>
          items.map((payment) => (
            <Card key={payment.id}>
              <AppText variant="subtitle">{formatMoney(payment.amount)}</AppText>
              <Badge text={t(`payments.status.${payment.status}`)} tone={STATUS_TONE[payment.status]} />
              <PlaceLine place={patient.place(payment.clinic_id, payment.branch_id)} date={payment.date} />
              {payment.clinic_id !== 'md' && <InfoRow label={t('payments.prepaid')} value={formatMoney(payment.prepaid)} />}
              <FileLinks ids={payment.document_ids} documents={documents.data} />
              {payment.status === 'pending' && payment.checkout_url && (
                <Button
                  title={t('payments.pay')}
                  onPress={async () => {
                    if (!(await openCheckout(payment.checkout_url!))) Alert.alert(t('payments.linkFailed'));
                  }}
                />
              )}
              {payment.status === 'pending' && (
                <Button
                  variant="secondary"
                  title={t('payments.refresh')}
                  loading={payments.isFetching}
                  onPress={() => void payments.refetch()}
                />
              )}
            </Card>
          ))
        }
      </QueryState>
    </Screen>
  );
}
