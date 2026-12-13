import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { signOut, switchContext } from '@/session/actions';
import { type Role, useSession } from '@/session/store';
import { Logo } from '@/ui/Brand';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { FeatureList } from '@/ui/FeatureList';
import { colors, radius, spacing } from '@/ui/theme';

/**
 * 2.3–2.4 Выбор роли (если у человека их две), затем клиники и филиала — только из прав,
 * которые МИС вернула при входе. Выбор уходит в X-Role / X-Clinic-Id / X-Branch-Id;
 * при смене кэш прежнего контекста очищается (store.setContext), права сверяет сервер.
 */
export default function SelectContext() {
  const { t } = useTranslation();
  const session = useSession();
  const roles = session.status === 'signedIn' ? session.access.roles : [];
  const [role, setRole] = useState<Role | null>(() => (roles.length === 1 ? roles[0].role : null));
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);

  if (session.status !== 'signedIn') return null;
  const roleAccess = roles.find((item) => item.role === role);

  async function choose(clinicId: string, branchId: string) {
    if (!role) return;
    setSaving(branchId);
    setError(null);
    try {
      await switchContext({ role, clinicId, branchId });
    } catch (e) {
      setError(e);
    } finally {
      setSaving(null);
    }
  }

  if (!roleAccess) {
    return (
      <Screen>
        <Logo />
        <AppText variant="title">{t('context.roleTitle')}</AppText>
        {roles.map((item) => (
          <Button
            key={item.role}
            icon={item.role === 'patient' ? 'person-outline' : 'medkit-outline'}
            variant={item.role === 'patient' ? 'primary' : 'secondary'}
            title={t(`roles.${item.role}`)}
            onPress={() => setRole(item.role)}
          />
        ))}
        <Button variant="secondary" icon="log-out-outline" title={t('common.signOut')} onPress={signOut} />
      </Screen>
    );
  }

  return (
    <Screen>
      <Logo />
      <AppText variant="title">{t('context.clinicTitle')}</AppText>
      <AppText muted>
        {t(`roles.${roleAccess.role}`)} · {t('context.clinicHint')}
      </AppText>
      {!!error && <Notice tone="error" text={errorText(error, t)} />}
      {roleAccess.clinics.map((clinic) => (
        <Card key={clinic.id} glow>
          <View style={styles.clinic}>
            <Ionicons aria-hidden name="business-outline" size={21} color={colors.primary} />
            <AppText variant="subtitle" style={{ flex: 1 }}>{clinic.name}</AppText>
          </View>
          {clinic.branches.map((branch) => (
            <Pressable
              key={branch.id}
              accessibilityRole="button"
              accessibilityLabel={`${clinic.name}, ${branch.name}, ${branch.address}`}
              accessibilityState={{ busy: saving === branch.id, disabled: saving !== null }}
              disabled={saving !== null}
              onPress={() => choose(clinic.id, branch.id)}
              style={({ pressed }) => [styles.branch, pressed && styles.branchPressed]}>
              <View style={styles.details}>
                <AppText style={{ fontWeight: '600' }}>{branch.name}</AppText>
                <AppText variant="caption" muted>{branch.address}</AppText>
                <FeatureList features={branch.features} compact />
              </View>
              {saving === branch.id ? <ActivityIndicator color={colors.primary} /> :
                <Ionicons aria-hidden name="chevron-forward" size={20} color={colors.primary} />}
            </Pressable>
          ))}
        </Card>
      ))}
      {roles.length > 1 && (
        <Button variant="secondary" icon="swap-horizontal" title={t('context.otherRole')} onPress={() => setRole(null)} />
      )}
      <Button variant="secondary" icon="log-out-outline" title={t('common.signOut')} onPress={signOut} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  clinic: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  branch: {
    flexDirection: 'row',
    alignItems: 'center',
    borderTopWidth: 1,
    borderColor: colors.border,
    paddingVertical: 12,
    gap: spacing.md,
    minHeight: 48,
  },
  branchPressed: { backgroundColor: colors.tint, borderRadius: radius.md },
  details: { flex: 1, gap: spacing.xs },
});
