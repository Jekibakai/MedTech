import { PATIENT_DEMO } from '@/config';
import { useAvailability } from '@/clinic/availability';
import { DemoProfiles } from '@/clinic/DemoProfiles';
import { careWeb } from '@/session/browser';
import { ClinicEntry } from '@/clinic/Entry';
import Ionicons from '@expo/vector-icons/Ionicons';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import { normalizePhone } from '@/domain/validation';
import { completeLogin } from '@/session/actions';
import { type Role, useSession } from '@/session/store';
import { AccessLayout } from '@/ui/AccessLayout';
import { AppText, Button, Field, Notice, Segmented } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors } from '@/ui/theme';

type Method = 'password' | 'code';

/** Демо-учётки демо-МИС (team-plan.md) — только в dev-сборке, подставляются в поля. */
const DEMO: Record<Role, { phone: string; password: string }> = {
  patient: { phone: '+77000000001', password: 'aliya-demo' },
  doctor: { phone: '+77000000002', password: 'dana-demo' },
};

/**
 * 2.1–2.2 Вход: пациент — номер WhatsApp и пароль; врач — пароль или одноразовый код в WhatsApp.
 * 2.5 «Сессия истекла»: HTTP-клиент уже очистил Keychain/Keystore, здесь — объяснение и вход заново.
 */
export default function Login() {
  const { t, i18n } = useTranslation();
  const kk = i18n.language === 'kk';
  const session = useSession();
  const params = useLocalSearchParams<{ phone?: string }>();
  const expired = session.status === 'signedOut' && session.expired;

  const [role, setRole] = useState<Role>('patient');
  const [method, setMethod] = useState<Method>('password');
  const [phone, setPhone] = useState(params.phone ?? '');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [codeMinutes, setCodeMinutes] = useState<number | null>(null);
  const [phoneError, setPhoneError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const { status } = useAvailability(PATIENT_DEMO && !careWeb);
  const [mode, setMode] = useState<'demo' | 'password' | null>(null);
  const canDemo = status === 'ready';
  const demo =
    canDemo &&
    (mode === 'demo' ||
      (mode === null && !params.phone && !phone && !password && !expired && role === 'patient'));
  const byCode = role === 'doctor' && method === 'code';

  function switchRole(next: Role) {
    setRole(next);
    setMethod('password');
    setCodeMinutes(null);
    setError(null);
  }

  /** Номер в формате контракта или null с ошибкой под полем. */
  function checkedPhone(): string | null {
    const normalized = normalizePhone(phone);
    setPhoneError(normalized ? null : t('auth.invalidPhone'));
    return normalized;
  }

  async function run(action: () => Promise<void>) {
    setPending(true);
    setError(null);
    try {
      await action();
    } catch (e) {
      // 403 при входе: номер есть, но нет выбранной роли (например, пациент на вкладке «Врач»).
      setError(e instanceof ApiError && e.code === 'access_denied' ? t('auth.noAccess') : errorText(e, t));
    } finally {
      setPending(false);
    }
  }

  function signInWithPassword() {
    const normalized = checkedPhone();
    if (!normalized || !password) return;
    login(role, normalized, password);
  }

  function login(target: Role, number: string, secret: string) {
    if (pending) return;
    const path = target === 'doctor' ? '/api/v1/auth/doctor/login' : '/api/v1/auth/patient/login';
    run(async () => {
      await completeLogin(
        await unwrap(api.POST(path, { body: { phone: number, password: secret } })),
        target,
      );
    });
  }

  function requestCode() {
    const normalized = checkedPhone();
    if (!normalized) return;
    run(async () => {
      const result = await unwrap(
        api.POST('/api/v1/auth/doctor/code/request', { body: { phone: normalized } }),
      );
      setCode('');
      setCodeMinutes(Math.max(1, Math.round(result.expires_in / 60)));
    });
  }

  function signInWithCode() {
    const normalized = checkedPhone();
    if (!normalized || !code.trim()) return;
    run(async () => {
      await completeLogin(
        await unwrap(
          api.POST('/api/v1/auth/doctor/code/verify', { body: { phone: normalized, code: code.trim() } }),
        ),
        role,
      );
    });
  }

  return (
    <AccessLayout
      login
      eyebrow={t('auth.account')}
      title={t(role === 'patient' ? 'auth.headline' : 'auth.doctorHeadline')}
      accent={t(role === 'patient' ? 'auth.emphasis' : 'auth.doctorEmphasis')}
      description={t(role === 'patient' ? 'auth.intro' : 'auth.doctorIntro')}
    >
      <View style={{ gap: 4 }}>
        <AppText variant="title" style={styles.heading}>
          {kk ? 'Кабинетке кіру' : 'Вход в кабинет'}
        </AppText>
        <AppText muted>
          {demo
            ? kk
              ? 'Демо профильді таңдаңыз'
              : 'Выберите демонстрационный профиль'
            : kk
              ? 'Аккаунт деректерін енгізіңіз'
              : 'Введите данные своей учётной записи'}
        </AppText>
      </View>
      {canDemo && (
        <Segmented
          label={t('auth.method')}
          options={[
            { value: 'demo', label: 'Демо' },
            { value: 'password', label: kk ? 'Құпиясөзбен' : 'По паролю' },
          ]}
          value={demo ? 'demo' : 'password'}
          onChange={(value: 'demo' | 'password') => {
            if (!pending) {
              setMode(value);
              setError(null);
            }
          }}
        />
      )}
      {expired && <Notice text={`${t('auth.sessionExpiredTitle')}. ${t('auth.sessionExpired')}`} />}

      {demo ? (
        <>
          {error && <Notice tone="error" text={error} />}
          <DemoProfiles busy={pending} login={login} />
          <Button
            title={kk ? 'Алғашқы кіру немесе дәрігер коды' : 'Первый вход или код врача'}
            variant="secondary"
            disabled={pending}
            onPress={() => {
              setMode('password');
              setError(null);
            }}
          />
        </>
      ) : (
        <>
          <Segmented
            label={t('auth.who')}
            value={role}
            onChange={switchRole}
            options={[
              { value: 'patient', label: t('roles.patient'), icon: 'person-outline' },
              { value: 'doctor', label: t('roles.doctor'), icon: 'medkit-outline' },
            ]}
          />
          {role === 'doctor' && (
            <Segmented
              label={t('auth.method')}
              value={method}
              onChange={(next) => {
                setMethod(next);
                setError(null);
              }}
              options={[
                { value: 'password', label: t('auth.methodPassword') },
                { value: 'code', label: t('auth.methodCode') },
              ]}
            />
          )}

          <Field
            label={t('auth.phone')}
            icon="call-outline"
            placeholder="+7 700 000 00 01"
            accessibilityHint={t('auth.phoneHint')}
            error={phoneError}
            value={phone}
            onChangeText={(value) => {
              setPhone(value);
              setPhoneError(null);
              setCodeMinutes(null);
            }}
            keyboardType="phone-pad"
            autoComplete="tel"
            textContentType="telephoneNumber"
            editable={!pending}
          />

          {!byCode && (
            <>
              <Field
                label={t('auth.password')}
                icon="lock-closed-outline"
                placeholder={t('auth.passwordPlaceholder')}
                hint={role === 'doctor' ? t('auth.doctorPasswordHint') : undefined}
                value={password}
                onChangeText={setPassword}
                secureTextEntry
                autoCapitalize="none"
                autoComplete="current-password"
                textContentType="password"
                editable={!pending}
                onSubmitEditing={signInWithPassword}
              />
              <Button
                title={t('auth.signIn')}
                icon="arrow-forward"
                loading={pending}
                disabled={!phone || !password}
                onPress={signInWithPassword}
              />
            </>
          )}

          {byCode && codeMinutes === null && (
            <Button title={t('auth.requestCode')} loading={pending} disabled={!phone} onPress={requestCode} />
          )}
          {byCode && codeMinutes !== null && (
            <>
              <Notice text={t('auth.codeSent', { minutes: codeMinutes })} />
              <Field
                label={t('auth.code')}
                icon="keypad-outline"
                value={code}
                onChangeText={setCode}
                keyboardType="number-pad"
                autoComplete="one-time-code"
                textContentType="oneTimeCode"
                maxLength={8}
                editable={!pending}
                onSubmitEditing={signInWithCode}
              />
              <Button
                title={t('auth.signIn')}
                icon="arrow-forward"
                loading={pending}
                disabled={!code.trim()}
                onPress={signInWithCode}
              />
              <Button
                variant="secondary"
                title={t('auth.resendCode')}
                disabled={pending}
                onPress={requestCode}
              />
            </>
          )}

          {error && <Notice tone="error" text={error} />}

          {PATIENT_DEMO && !careWeb && !byCode && (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={t('auth.demoFill')}
              disabled={pending}
              style={({ pressed }) => [styles.demo, pressed && styles.pressed]}
              onPress={() => {
                setPhone(DEMO[role].phone);
                setPassword(DEMO[role].password);
                setPhoneError(null);
              }}
            >
              <Ionicons aria-hidden name="flask-outline" size={16} color={colors.textMuted} />
              <AppText variant="caption" muted style={styles.demoLabel}>
                {t('auth.demoFill')}
              </AppText>
            </Pressable>
          )}

          {role === 'patient' && (
            <View style={styles.firstLogin}>
              <Pressable
                accessibilityRole="button"
                onPress={() => router.push('/first-login')}
                style={({ pressed }) => [styles.link, pressed && styles.pressed]}
              >
                <AppText variant="caption" muted>
                  {t('auth.firstLogin')}{' '}
                  <AppText variant="caption" style={styles.accent}>
                    {t('auth.findCard')} →
                  </AppText>
                </AppText>
              </Pressable>
            </View>
          )}
          <ClinicEntry />
        </>
      )}
    </AccessLayout>
  );
}

const styles = StyleSheet.create({
  heading: { fontSize: 24, letterSpacing: -0.35, lineHeight: 30 },
  firstLogin: { borderTopWidth: 1, borderTopColor: colors.border, paddingTop: 12, marginBottom: -8 },
  link: { alignItems: 'center', justifyContent: 'center', minHeight: 44 },
  accent: { color: colors.primary, fontWeight: '600' },
  demo: {
    alignSelf: 'center',
    flexDirection: 'row',
    alignItems: 'center',
    gap: 7,
    minHeight: 44,
    marginVertical: -10,
  },
  demoLabel: { flexShrink: 1 },
  pressed: { opacity: 0.7 },
});
