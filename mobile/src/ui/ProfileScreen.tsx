import Constants from 'expo-constants';
import { ClinicEntry } from '@/clinic/Entry';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, StyleSheet, useWindowDimensions, View } from 'react-native';

import { api, unwrap } from '@/api/client';
import type { components } from '@/api/schema';
import { formatDate } from '@/domain/format';
import { isValidEmail } from '@/domain/validation';
import { signOut } from '@/session/actions';
import { type SelectedContext, listContexts, setContext, useSession } from '@/session/store';

import { AppText, Button, Card, Eyebrow, Field, InfoRow, LanguageSwitch, Notice, Screen } from './components';
import { NotificationSettings } from './NotificationSettings';
import { errorText } from './errorText';
import { FeatureList } from './FeatureList';
import { colors, spacing } from './theme';

type Profile = components['schemas']['Profile'];
type ProfileUpdate = components['schemas']['ProfileUpdate'];
/** Поля, которые контракт вообще позволяет менять; фактический список — Profile.editable_fields. */
type EditableField = 'email' | 'address';
const EDITABLE: EditableField[] = ['email', 'address'];

function headers(context: SelectedContext) {
  return { 'X-Role': context.role, 'X-Clinic-Id': context.clinicId, 'X-Branch-Id': context.branchId };
}


/**
 * 2.7 Профиль обеих ролей: личные и контактные данные из МИС, правка только полей из
 * editable_fields, смена роли/клиники/филиала, язык RU/KZ, выход.
 */
export function ProfileScreen() {
  const { t } = useTranslation();
  const session = useSession();
  const { width, fontScale } = useWindowDimensions();
  const wide = width / fontScale >= 900;
  const context = session.status === 'signedIn' ? session.context : null;
  const queryClient = useQueryClient();
  const queryKey = ['profile', context] as const;

  // Профиль ведёт МИС только для пациента (карта одна на платформу); у врача — контекст и настройки.
  const patient = context?.role === 'patient';
  const profile = useQuery({
    queryKey,
    enabled: patient,
    queryFn: () => unwrap(api.GET('/api/v1/patient/profile', { params: { header: headers(context!) } })),
  });

  if (session.status !== 'signedIn' || !context) return null;
  const option = listContexts(session.access).find(
    (item) =>
      item.role === context.role && item.clinicId === context.clinicId && item.branchId === context.branchId,
  );

  return (
    <Screen wide>
      <AppText variant="title">{t('profile.title')}</AppText>

      <View style={[styles.layout, wide && styles.columns]}>
        <View style={[styles.layout, wide && styles.details]}>
          {patient && profile.isPending && <ActivityIndicator color={colors.primary} accessibilityLabel={t('common.loading')} />}
          {patient && profile.isError && (
            <Card>
              <Notice tone="error" text={`${t('profile.loadFailed')} ${errorText(profile.error, t)}`} />
              <Button variant="secondary" title={t('common.retry')} onPress={() => profile.refetch()} />
            </Card>
          )}
          {patient && profile.data && (
            <ProfileDetails
              // Другой контекст — форма начинается заново.
              key={`${context.role}:${context.clinicId}:${context.branchId}`}
              profile={profile.data}
              onSave={async (body) => {
                const updated = await unwrap(
                  api.PATCH('/api/v1/patient/profile', { params: { header: headers(context) }, body }),
                );
                queryClient.setQueryData(queryKey, updated);
              }}
            />
          )}
        </View>
        <View style={[styles.layout, wide && styles.preferences]}>
          <ClinicEntry />
          <Card glow>
            <Eyebrow>{t(`roles.${context.role}`)}</Eyebrow>
            <AppText variant="subtitle">{t('profile.context')}</AppText>
            {option && (
              <>
                <AppText>{option.clinicName}</AppText>
                <AppText muted>
                  {option.branch.name} · {option.branch.address}
                </AppText>
                <AppText variant="caption" muted>
                  {t('profile.features')}
                </AppText>
                <FeatureList features={option.branch.features} />
              </>
            )}
            {listContexts(session.access).length > 1 && (
              <Button variant="secondary" icon="swap-horizontal" title={t('context.change')} onPress={() => setContext(null)} />
            )}
          </Card>

          <Card>
            <AppText variant="subtitle">{t('common.language')}</AppText>
            <LanguageSwitch />
          </Card>

          <NotificationSettings key={JSON.stringify(context)} context={context} />
          <Button variant="secondary" icon="log-out-outline" title={t('common.signOut')} onPress={signOut} />
          <AppText variant="caption" muted>
            {Constants.expoConfig?.name} · {Constants.expoConfig?.version}
          </AppText>
        </View>
      </View>
    </Screen>
  );
}

function ProfileDetails({
  profile,
  onSave,
}: {
  profile: Profile;
  onSave: (body: ProfileUpdate) => Promise<void>;
}) {
  const { t } = useTranslation();
  const editable = EDITABLE.filter((field) => profile.editable.includes(field));
  const [draft, setDraft] = useState<Record<EditableField, string>>({
    email: profile.email ?? '',
    address: profile.address ?? '',
  });
  const [fieldError, setFieldError] = useState<string | null>(null);

  const changes: ProfileUpdate = { expected_version: profile.version };
  for (const field of editable) {
    const value = draft[field].trim();
    if (value && value !== (profile[field] ?? '')) changes[field] = value;
  }

  const save = useMutation({ mutationFn: onSave });

  function submit() {
    if (changes.email !== undefined && (!changes.email || !isValidEmail(changes.email))) {
      setFieldError(t('profile.invalidEmail'));
      return;
    }
    setFieldError(null);
    save.mutate(changes);
  }

  const row = (field: EditableField, label: string) =>
    editable.includes(field) ? (
      <Field
        label={label}
        icon={field === 'email' ? 'mail-outline' : 'location-outline'}
        value={draft[field]}
        error={field === 'email' ? fieldError : null}
        onChangeText={(value) => {
          setDraft((current) => ({ ...current, [field]: value }));
          if (field === 'email') setFieldError(null);
          save.reset();
        }}
        keyboardType={field === 'email' ? 'email-address' : 'default'}
        autoCapitalize={field === 'email' ? 'none' : 'sentences'}
        autoComplete={field === 'email' ? 'email' : 'street-address'}
        editable={!save.isPending}
      />
    ) : (
      <InfoRow label={label} value={profile[field]} />
    );

  return (
    <>
      <Card>
        <AppText variant="subtitle">{t('profile.personal')}</AppText>
        <InfoRow label={t('profile.fullName')} value={profile.full_name} />
        <InfoRow label={t('profile.iin')} value={profile.iin} />
        <InfoRow label={t('profile.birthDate')} value={formatDate(profile.birth_date)} />
      </Card>
      <Card>
        <AppText variant="subtitle">{t('profile.contacts')}</AppText>
        <InfoRow label={t('profile.phone')} value={profile.phone} />
        {row('email', t('profile.email'))}
        {row('address', t('profile.address'))}
        {editable.length > 0 && (
          <Button
            title={t('common.save')}
            loading={save.isPending}
            disabled={Object.keys(changes).length <= 1}
            onPress={submit}
          />
        )}
        {save.isSuccess && <Notice text={t('profile.saved')} />}
        {save.isError && <Notice tone="error" text={errorText(save.error, t)} />}
        <AppText variant="caption" muted>
          {t('profile.readOnlyNote')}
        </AppText>
      </Card>
    </>
  );
}

const styles = StyleSheet.create({
  layout: { gap: spacing.md },
  columns: { flexDirection: 'row', gap: spacing.lg },
  details: { flex: 1.25 },
  preferences: { flex: 1 },
});
