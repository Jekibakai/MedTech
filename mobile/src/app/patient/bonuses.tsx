import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';

import { formatDate, formatMoney } from '@/domain/format';
import { clinicsWith, useClinicBonuses, usePatient } from '@/patient/data';
import { PlaceLine, QueryState } from '@/patient/ui';
import type { ContextOption } from '@/session/store';
import { AppText, Card, Screen } from '@/ui/components';
import { colors, spacing } from '@/ui/theme';

/** 3.9 Бонусы — строго по каждой клинике: баланс, начисления/списания, сроки, условия. */
export default function BonusesScreen() {
  const { t } = useTranslation();
  const patient = usePatient();
  const clinics = clinicsWith(patient.options, 'bonuses');

  return (
    <Screen>
      {clinics.length === 0 && <AppText muted>{t('bonuses.none')}</AppText>}
      {clinics.map((clinic) => (
        <ClinicBonuses key={clinic.clinicId} clinic={clinic} />
      ))}
    </Screen>
  );
}

function ClinicBonuses({ clinic }: { clinic: ContextOption }) {
  const { t } = useTranslation();
  const patient = usePatient();
  const bonuses = useClinicBonuses(clinic);

  return (
    <Card glow>
      <AppText variant="subtitle">{clinic.clinicName}</AppText>
      <QueryState query={bonuses}>
        {(data) => (
          <>
            <AppText variant="title" style={styles.balance}>{t('bonuses.balance', { amount: formatMoney(data.balance) })}</AppText>
            <AppText variant="caption" muted>
              {t('bonuses.terms')}
            </AppText>
            <AppText muted={!data.terms}>{data.terms || t('common.noData')}</AppText>
            <AppText variant="caption" muted>
              {t('bonuses.history')}
            </AppText>
            {data.history.length === 0 && <AppText muted>{t('bonuses.noHistory')}</AppText>}
            {[...data.history]
              .sort((a, b) => b.date.localeCompare(a.date))
              .map((entry, index) => {
                const negative = entry.amount.startsWith('-');
                return (
                  <View style={styles.entry} key={`${entry.date}-${entry.branch_id}-${index}`}>
                    <AppText variant="subtitle">
                      {t(negative ? 'bonuses.spent' : 'bonuses.earned', {
                        amount: formatMoney(entry.amount.replace(/^-/, '')),
                      })}
                    </AppText>
                    <PlaceLine place={patient.place(data.clinic_id, entry.branch_id)} date={entry.date} />
                    {entry.expires && (
                      <AppText variant="caption">
                        {t('bonuses.expires', { date: formatDate(entry.expires) })}
                      </AppText>
                    )}
                  </View>
                );
              })}
          </>
        )}
      </QueryState>
    </Card>
  );
}

const styles = StyleSheet.create({
  balance: { color: colors.primary },
  entry: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border, gap: spacing.xs, paddingTop: spacing.md },
});
