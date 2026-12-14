import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { ApiError } from '@/api/errors';
import { formatDateTime, formatMoney } from '@/domain/format';
import { usePatient } from '@/patient/data';
import { matchesOffer, priced } from '@/patient/extra/guards';
import { preview, type Offer, type Preview } from '@/patient/extra/schedule';
import { QueryState } from '@/patient/ui';
import { AppText, Button, Card, Notice } from '@/ui/components';
import { colors } from '@/ui/theme';

type Selection = { selected: boolean; choose: () => void; index: number };
export function VerifiedOffer({ offer, selection }: { offer: Offer; selection?: Selection }) {
  const { t } = useTranslation();
  const { options } = usePatient();
  const option = options.find(
    (o) =>
      o.clinicId === offer.clinic_id &&
      o.branchId === offer.branch_id &&
      o.branch.features.includes('booking'),
  );
  const check = useQuery({
    queryKey: ['patient', 'offer', offer.clinic_id, offer.branch_id, offer.slot_id],
    enabled: !!option && !!offer.slot_id && priced(offer.price),
    queryFn: () => preview(option!, offer.slot_id),
  });
  if (!option || !offer.slot_id || !priced(offer.price)) return <Notice text={t('extra.verify')} />;
  if (check.error instanceof ApiError && check.error.code === 'slot_taken')
    return <Notice text={t('booking.slotTaken')} />;
  return (
    <QueryState query={check}>
      {(data) =>
        matchesOffer(offer, data) ? (
          <Option data={data} selection={selection} />
        ) : (
          <Notice text={t('extra.verify')} />
        )
      }
    </QueryState>
  );
}

export function Option({ data, selection }: { data: Preview; selection?: Selection }) {
  const { t } = useTranslation();
  const { slot } = data;
  return (
    <Card
      style={
        selection?.selected
          ? { borderColor: colors.primary, backgroundColor: colors.tint, borderWidth: 2 }
          : undefined
      }
    >
      {selection && (
        <Button
          variant={selection.selected ? 'primary' : 'secondary'}
          icon={selection.selected ? 'checkmark-circle' : 'ellipse-outline'}
          title={t('extra.select') + ' · ' + (selection.index + 1)}
          onPress={selection.choose}
        />
      )}
      <AppText variant="subtitle">
        {formatDateTime(slot.start)} · {formatMoney(slot.price) ?? t('booking.priceUnknown')}
      </AppText>
      <AppText>
        {data.clinic} · {data.branch}
      </AppText>
      <AppText muted>
        {data.doctor} · {data.service}
      </AppText>
      {(!selection || selection.selected) &&
        (priced(slot.price) ? (
          <Button
            title={selection ? t('booking.confirmTitle') : t('extra.select')}
            onPress={() =>
              router.push({
                pathname: '/patient/booking/confirm',
                params: {
                  slotId: slot.id,
                  clinicId: slot.clinic_id,
                  branchId: slot.branch_id,
                  source: 'chat',
                },
              })
            }
          />
        ) : (
          <Notice text={t('extra.verify')} />
        ))}
    </Card>
  );
}
