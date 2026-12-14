import { useAvailability } from './availability';
import { randomUUID } from 'expo-crypto';
import { useLocalSearchParams, router } from 'expo-router';
import { useEffect, useEffectEvent, useRef, useState, type ComponentType, type Context } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, Alert } from 'react-native';
import { gatewayRequest } from '@/api/client';
import { API_URL, PATIENT_DEMO } from '@/config';
import { useSession } from '@/session/store';
import { Screen, AppText, Button, Card, Field, Notice } from '@/ui/components';
import Booking from './generated/Booking';
import Clinical from './generated/Clinical';
import Travel from './generated/Travel';
import Demand from './generated/Demand';
import Radar from './generated/Radar';
import Angime from './generated/Angime';
import { AppContext, Problem, describe, staffPage } from './generated/core';

type Staff = 'registrar' | 'manager' | 'helper';
type Role = Staff | 'patient' | 'doctor';
type T = (ru: string, kk: string) => string;
type Page = [string, string, string, ComponentType];
type Cred = { role: Staff; token: string; branch: string; clinic: string };
const pages: Record<Role, Page[]> = {
  patient: [
    ['/patient/visits', 'Мои визиты и переносы', 'Қабылдаулар мен ауыстырулар', Booking],
    ['/patient/booking', 'Подобрать анализ к приёму', 'Қабылдауға талдау таңдау', Booking],
    ['/patient/plan', 'Проверка назначений и задачи', 'Тағайындаулар мен тапсырмалар', Clinical],
    ['/patient/trip', 'За один приезд', 'Бір сапарда', Travel],
    ['/patient/helpers', 'Помощь близкого', 'Жақынның көмегі', Travel],
  ],
  doctor: [
    ['/doctor/tasks', 'Приёмы и задачи', 'Қабылдаулар мен тапсырмалар', Clinical],
    ['/doctor/visits/demo-visit-16', 'Приём пациента', 'Пациентті қабылдау', Clinical],
  ],
  registrar: [
    ['/clinic/radar', 'Радар неявок', 'Келмеу қаупі', Radar],
    ['/clinic/queue', 'Заявки', 'Өтінімдер', Booking],
    ['/clinic/changes', 'Замены и переносы', 'Ауыстырулар', Booking],
    ['/clinic/angime', 'Диалоги Angime', 'Angime диалогтары', Angime],
  ],
  manager: [
    ['/clinic/radar', 'Радар неявок', 'Келмеу қаупі', Radar],
    ['/clinic/demand', 'Спрос без записи', 'Жазылмаған сұраныс', Demand],
    ['/clinic/settings', 'Правила лаборатории', 'Зертхана ережелері', Booking],
    ['/clinic/angime', 'Angime и аналитика', 'Angime және талдау', Angime],
  ],
  helper: [['/helper', 'Помощь близкому', 'Жақынға көмек', Travel]],
};
const staffRoles = [
  ['registrar', 'Регистратор', 'Тіркеуші'],
  ['manager', 'Руководитель', 'Басшы'],
  ['helper', 'Помощник', 'Көмекші'],
] as const;
const base = API_URL.replace(/\/+$/, '') + '/api/v1';
const staffPath = '/web/staff-session';
const Provider = (AppContext as Context<unknown>).Provider;

async function send(
  cred: Cred | null,
  url: string,
  body?: unknown,
  method = body === undefined ? 'GET' : 'POST',
  key?: string,
) {
  const headers: Record<string, string> = {};
  if (method !== 'GET') {
    headers['Content-Type'] = 'application/json';
    headers['Idempotency-Key'] = key ?? randomUUID();
  }
  if (cred)
    Object.assign(headers, {
      Authorization: 'Bearer ' + cred.token,
      'X-Role': cred.role,
      'X-Clinic-Id': cred.clinic,
      'X-Branch-Id': cred.branch,
    });
  const init = { headers, method, body: JSON.stringify(body) };
  const res =
    cred || url === staffPath
      ? await fetch(base + url, { ...init, credentials: 'omit' })
      : await gatewayRequest('/api/v1' + url, init);
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Problem(res.status, data);
  return data;
}

export default function Cabinet() {
  const { i18n } = useTranslation();
  const t: T = (ru, kk) => (i18n.language === 'kk' ? kk : ru);
  const session = useSession();
  const { status, retry, demo, live } = useAvailability(true, true);
  const [username, setUsername] = useState('');
  const [cred, set] = useState<Cred | null>(null);
  const { profile } = useLocalSearchParams<{ profile?: string }>();
  const initial = staffRoles.find(([key]) => key === profile)?.[0];
  const [staff, choose] = useState<Staff>(initial ?? 'registrar');
  const [password, edit] = useState(initial && PATIENT_DEMO ? initial + '-demo' : '');
  const [busy, wait] = useState(false);
  const [error, fail] = useState('');
  const [selectedBranch, switchBranch] = useState<string>();
  useEffect(() => {
    if (!cred) return;
    return () => {
      void send(cred, staffPath, undefined, 'DELETE').catch(() => {});
    };
  }, [cred]);
  if (status !== 'ready') {
    const detail = {
      offline: t(
        'Нет связи с сервером. Проверьте подключение.',
        'Сервермен байланыс жоқ. Қосылымды тексеріңіз.',
      ),
      outdated: t(
        'На сервере пока нет новых сервисов клиники. Остальные разделы приложения доступны.',
        'Серверде жаңа емхана қызметтері әлі жоқ. Қалған бөлімдер қолжетімді.',
      ),
      disabled: t(
        'Демонстрационные сервисы клиники отключены на сервере.',
        'Серверде емхананың демо қызметтері өшірілген.',
      ),
      pending: t('Проверяем доступ…', 'Қолжетімділікті тексеру…'),
    };
    return (
      <Screen>
        <AppText variant="title">{t('Сервисы клиники', 'Емхана қызметтері')}</AppText>
        <Notice text={detail[status]} />
        {status === 'pending' ? (
          <ActivityIndicator />
        ) : (
          <Button title={t('Проверить снова', 'Қайта тексеру')} onPress={retry} />
        )}
        <Button
          variant="secondary"
          title={t('Назад', 'Артқа')}
          onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))}
        />
      </Screen>
    );
  }
  if (session.status === 'signedIn') {
    const ctx = session.context;
    if (!ctx || ctx.child || ctx.branchId !== 'arai-center')
      return (
        <Screen>
          <Notice text={t('Смените филиал или профиль', 'Бөлімшені немесе профильді ауыстырыңыз')} />
        </Screen>
      );
    return <Workspace key={ctx.role + ctx.branchId} role={ctx.role} t={t} cred={null} />;
  }
  if (cred)
    return (
      <Workspace
        key={selectedBranch ?? cred.branch}
        switchBranch={switchBranch}
        role={cred.role}
        t={t}
        cred={selectedBranch ? { ...cred, branch: selectedBranch } : cred}
        leave={() => {
          switchBranch(undefined);
          set(null);
        }}
      />
    );
  async function login() {
    wait(true);
    fail('');
    try {
      const result = await send(null, staffPath, { role: staff, login: username.trim() || staff, password });
      set({
        role: staff,
        token: result.access_token,
        clinic: result.clinic ?? 'arai',
        branch: result.branch ?? 'arai-center',
      });
      edit('');
    } catch (e) {
      fail(describe(t, e));
    } finally {
      wait(false);
    }
  }
  return (
    <Screen>
      <AppText variant="title">{t('Вход в кабинет', 'Кабинетке кіру')}</AppText>
      {demo && <Notice text={t('Демо-клиника «Арай»', '«Арай» демо емханасы')} />}
      {live && (
        <Field
          label={t('Логин сотрудника MD', 'MD қызметкерінің логині')}
          value={username}
          onChangeText={setUsername}
          autoCapitalize="none"
        />
      )}
      {staffRoles
        .filter(([role]) => demo || role !== 'helper')
        .map(([id, ru, kk]) => (
          <Button
            key={id}
            title={t(ru, kk)}
            disabled={busy}
            variant={staff === id ? 'primary' : 'secondary'}
            onPress={() => {
              choose(id);
              edit('');
            }}
          />
        ))}
      {PATIENT_DEMO && demo && !username && (
        <Button
          variant="secondary"
          title={t('Заполнить демо-пароль', 'Демо құпиясөзді толтыру')}
          onPress={() => edit(staff + '-demo')}
        />
      )}
      <Field label={t('Пароль', 'Құпиясөз')} secureTextEntry value={password} onChangeText={edit} />
      {!!error && <Notice tone="error" text={error} />}
      <Button title={t('Войти', 'Кіру')} disabled={!password || busy} onPress={login} />
    </Screen>
  );
}

function Workspace({
  role,
  t,
  cred,
  leave,
  switchBranch,
}: {
  switchBranch?: (branch: string) => void;
  role: Role;
  t: T;
  cred: Cred | null;
  leave?: () => void;
}) {
  const [path, go] = useState('');
  const [revision, bump] = useState(0);
  const [busy, wait] = useState(false);
  const [profile, set] = useState<{
    user: string;
    options: { features: string[]; role: string; branch: string; title: string; name: string }[];
  }>();
  const [events, notifications] = useState<{ id: string; path: string; seen: boolean; kind: string }[]>([]);
  const [error, fail] = useState('');
  const [message, show] = useState('');
  const running = useRef(false);
  const pending = useRef(new Map<string, string>()).current;
  const report = (e: unknown) => {
    fail(describe(t, e));
    if (e instanceof Problem && e.status === 401) leave?.();
  };
  async function api(url: string, body?: unknown, method?: string) {
    if (body === undefined && !method) return send(cred, url);
    const op = JSON.stringify([url, body, method]);
    const previous = pending.get(op);
    const key = previous ?? randomUUID();
    async function reconcile() {
      try {
        const receipt = await send(cred, '/web/operations/' + key);
        if (receipt.status === 202) throw new Problem(503, null);
        pending.delete(op);
        return receipt.result;
      } catch (e) {
        if (e instanceof Problem && e.status === 404) return undefined;
        throw e;
      }
    }
    if (previous) {
      const result = await reconcile();
      if (result !== undefined) return result;
    }
    pending.set(op, key);
    try {
      const value = await send(cred, url, body, method, key);
      if (value?.status === 'pending' && value.operation_id) throw new Problem(503, null);
      pending.delete(op);
      return value;
    } catch (e) {
      if (e instanceof Problem && e.status < 500) {
        pending.delete(op);
        throw e;
      }
      const result = await reconcile();
      if (result !== undefined) return result;
      throw e;
    }
  }
  async function run(fn: () => Promise<unknown>, msg?: string) {
    if (running.current) return;
    running.current = true;
    wait(true);
    fail('');
    show('');
    try {
      await fn();
      if (msg) show(msg);
    } catch (e) {
      report(e);
    } finally {
      running.current = false;
      wait(false);
      bump((v) => v + 1);
    }
  }
  const sessionError = useEffectEvent(report);
  useEffect(() => {
    let alive = true;
    send(cred, '/web/session')
      .then((data) => {
        if (!alive) return;
        if (!Array.isArray(data?.options)) throw new Problem(503, null);
        set(data);
        if (cred?.clinic === 'md') return;
        return send(cred, '/web/notifications').then((rows) => {
          if (alive) notifications(rows);
        });
      })
      .catch((e) => {
        if (alive) sessionError(e);
      });
    return () => {
      alive = false;
    };
  }, [cred, revision]);
  const branch = profile?.options.find(
    (o) => o.role === role && o.branch === (cred?.branch ?? 'arai-center'),
  );
  const available = branch?.features.length;
  const menu = pages[role].filter(([url]) => staffPage(url, branch?.features ?? []));
  const current = menu.find(
    ([url]) => url === path || (url.startsWith('/doctor/visits/') && path.startsWith('/doctor/visits/')),
  );
  const Page = current?.[3];
  const refresh = () => {
    fail('');
    bump((v) => v + 1);
  };
  return (
    <Screen>
      <AppText variant="caption" muted>
        {cred?.clinic === 'md'
          ? 'MD · ' + (branch?.title ?? cred.branch)
          : t('Демо · Арай · Центральный филиал', 'Демо · Арай · Орталық бөлімше')}
      </AppText>
      <AppText variant="title">
        {current ? t(current[1], current[2]) : t('Сервисы клиники', 'Емхана қызметтері')}
      </AppText>
      {current && (
        <Button
          variant="secondary"
          title={t('Все сервисы', 'Барлық қызметтер')}
          disabled={busy}
          onPress={() => {
            go('');
            fail('');
            show('');
          }}
        />
      )}
      {!!error && <Notice text={error} tone="error" />}
      {!!message && <Notice text={message} />}
      {(busy || (!profile && !error)) && <ActivityIndicator />}
      {profile && !available && <Notice text={t('Функции недоступны', 'Қызметтер қолжетімсіз')} />}
      {!!available &&
        (Page ? (
          <Provider
            value={{ api, t, role, user: profile?.user, invite: '', path, go, revision, busy, run, report }}
          >
            <Page key={path} />
          </Provider>
        ) : (
          <>
            {cred?.clinic === 'md' &&
              profile?.options
                .filter((o) => o.role === role && o.branch !== cred.branch)
                .map((o) => (
                  <Button
                    variant="secondary"
                    key={o.branch}
                    title={o.title}
                    onPress={() => switchBranch?.(o.branch)}
                  />
                ))}
            {menu.map(([url, ru, kk]) => (
              <Button key={url} title={t(ru, kk)} onPress={() => go(url)} />
            ))}
            {events
              .filter((e) => !e.seen)
              .map((e) => (
                <Card key={e.id}>
                  <Button
                    variant="secondary"
                    title={t('Новое уведомление', 'Жаңа хабарлама')}
                    onPress={() =>
                      run(async () => {
                        await api('/web/notifications/' + e.id + '/read', {});
                        go(e.path);
                      })
                    }
                  />
                </Card>
              ))}
            {role === 'manager' && cred?.clinic !== 'md' && (
              <>
                <Button
                  variant="secondary"
                  title={t('Демо +1 день', 'Демо +1 күн')}
                  onPress={() => run(() => api('/web/demo/advance?minutes=1440', {}))}
                />
                <Button
                  variant="secondary"
                  title={t('Сбросить демо', 'Демоны қалпына келтіру')}
                  onPress={() =>
                    Alert.alert(
                      t('Сбросить демо для всех?', 'Барлық демоны қалпына келтіру керек пе?'),
                      undefined,
                      [
                        { text: t('Отмена', 'Бас тарту'), style: 'cancel' },
                        {
                          text: t('Сбросить', 'Қалпына келтіру'),
                          style: 'destructive',
                          onPress: () => run(() => api('/web/demo/reset', {})),
                        },
                      ],
                    )
                  }
                />
              </>
            )}
          </>
        ))}
      <Button title={t('Обновить', 'Жаңарту')} variant="secondary" disabled={busy} onPress={refresh} />
      <Button
        title={leave ? t('Выйти', 'Шығу') : t('Назад', 'Артқа')}
        variant="secondary"
        disabled={busy}
        onPress={leave ?? (() => router.back())}
      />
    </Screen>
  );
}
