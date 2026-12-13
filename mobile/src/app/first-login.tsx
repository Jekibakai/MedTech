import { randomUUID } from 'expo-crypto';
import { router } from 'expo-router';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import type { components } from '@/api/schema';
import { isValidIin, normalizePhone } from '@/domain/validation';
import { AccessLayout } from '@/ui/AccessLayout';
import { Logo } from '@/ui/Brand';
import { AppText, Button, Card, Field, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';

type Result = components['schemas']['FirstLoginResult'];

/**
 * 2.6 Первый вход пациента: МИС ищет карту по ИИН, номер и ФИО сверяют совпадение.
 * Однозначное совпадение → MyDoc создаёт учётку и присылает пароль в WhatsApp (Q-14).
 * Нет ИИН / данные не совпали / несколько карт → процедура проверки MyDoc (Q-09): доступа нет,
 * приложение не показывает, чья карта найдена, — защита от дублей и чужой карты.
 */
export default function FirstLogin() {
  const { t } = useTranslation();
  const [iin, setIin] = useState('');
  const [phone, setPhone] = useState('');
  const [fullName, setFullName] = useState('');
  const [errors, setErrors] = useState<{ iin?: string; phone?: string; fullName?: string }>({});
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<{ value: Result; phone: string } | null>(null);
  // Один ключ на одно содержимое формы: повтор после обрыва связи вернёт прежний ответ МИС.
  const keys = useRef(new Map<string, string>());

  async function submit() {
    const normalizedPhone = normalizePhone(phone);
    const name = fullName.trim().replace(/\s+/g, ' ');
    const next = {
      iin: isValidIin(iin) ? undefined : t('firstLogin.invalidIin'),
      phone: normalizedPhone ? undefined : t('auth.invalidPhone'),
      fullName: name ? undefined : t('common.required'),
    };
    setErrors(next);
    if (next.iin || next.phone || next.fullName || !normalizedPhone) return;

    setPending(true);
    setError(null);
    try {
      const body = { iin, no_iin: false, phone: normalizedPhone, full_name: name };
      const fingerprint = JSON.stringify(body);
      let key = keys.current.get(fingerprint);
      if (!key) keys.current.set(fingerprint, (key = randomUUID()));
      const value = await unwrap(
        api.POST('/api/v1/auth/patient/first-login', {
          params: { header: { 'Idempotency-Key': key } },
          body,
        }),
      );
      setResult({ value, phone: normalizedPhone });
    } catch (e) {
      setError(errorText(e, t));
    } finally {
      setPending(false);
    }
  }

  const toLogin = (prefill: string) => router.replace({ pathname: '/login', params: { phone: prefill } });

  if (result) {
    const { value } = result;
    if (value.status === 'verification_required') {
      return (
        <Screen>
          <Logo />
          <AppText variant="title">{t('firstLogin.verifyTitle')}</AppText>
          <Card>
            {value.reason && <AppText variant="subtitle">{t(`firstLogin.reasons.${value.reason}`)}</AppText>}
            <AppText>{t('firstLogin.verifyText')}</AppText>
            {value.verification_id && (
              <AppText variant="caption" muted selectable>
                {t('firstLogin.verificationId', { id: value.verification_id })}
              </AppText>
            )}
          </Card>
          <Button title={t('firstLogin.edit')} onPress={() => setResult(null)} />
          <Button variant="secondary" title={t('common.back')} onPress={() => router.back()} />
        </Screen>
      );
    }
    return (
      <Screen>
        <Logo />
        <AppText variant="title">{t('firstLogin.title')}</AppText>
        <Notice
          text={
            value.status === 'sent'
              ? t('firstLogin.created', { phone: value.phone_hint ?? result.phone })
              : t('firstLogin.alreadyRegistered')
          }
        />
        <Button title={t('firstLogin.toLogin')} onPress={() => toLogin(result.phone)} />
      </Screen>
    );
  }

  return (
    <AccessLayout
      eyebrow={t('auth.account')}
      title={t('firstLogin.title')}
      description={t('firstLogin.intro')}>
      <Field
        label={t('firstLogin.iin')}
        icon="id-card-outline"
        hint={t('firstLogin.iinHint')}
        error={errors.iin}
        value={iin}
        onChangeText={(value) => {
          setIin(value.replace(/\D/g, '').slice(0, 12));
          setErrors((current) => ({ ...current, iin: undefined }));
        }}
        keyboardType="number-pad"
        maxLength={12}
        editable={!pending}
      />
      <Field
        label={t('auth.phone')}
        icon="call-outline"
        hint={t('auth.phoneHint')}
        error={errors.phone}
        value={phone}
        onChangeText={(value) => {
          setPhone(value);
          setErrors((current) => ({ ...current, phone: undefined }));
        }}
        keyboardType="phone-pad"
        autoComplete="tel"
        textContentType="telephoneNumber"
        editable={!pending}
      />
      <Field
        label={t('firstLogin.fullName')}
        icon="person-outline"
        error={errors.fullName}
        value={fullName}
        onChangeText={(value) => {
          setFullName(value);
          setErrors((current) => ({ ...current, fullName: undefined }));
        }}
        autoCapitalize="words"
        autoComplete="name"
        textContentType="name"
        editable={!pending}
        onSubmitEditing={submit}
      />
      {error && <Notice tone="error" text={error} />}
      <Button title={t('firstLogin.submit')} loading={pending} onPress={submit} />
      <Button variant="secondary" icon="arrow-back" title={t('common.back')} disabled={pending} onPress={() => router.back()} />
    </AccessLayout>
  );
}
