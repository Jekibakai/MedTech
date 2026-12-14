import { randomUUID } from 'expo-crypto';
import { router } from 'expo-router';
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
import Angime from './generated/Angime';
import { AppContext, Problem, describe } from './generated/core';

type Staff = 'registrar' | 'manager' | 'helper';
type Role = Staff | 'patient' | 'doctor';
type T = (ru: string, kk: string) => string;
type Page = [string, string, string, ComponentType];
type Cred = { role: Staff; token: string };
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
    ['/clinic/queue', 'Заявки', 'Өтінімдер', Booking],
    ['/clinic/changes', 'Замены и переносы', 'Ауыстырулар', Booking],
    ['/clinic/angime', 'Диалоги Angime', 'Angime диалогтары', Angime],
  ],
  manager: [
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
      'X-Clinic-Id': 'arai',
      'X-Branch-Id': 'arai-center',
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

type Availability = 'pending' | 'ready' | 'offline' | 'outdated' | 'disabled';

function useAvailability() {
  const [status, set] = useState<Availability>('pending');
  const [attempt, repeat] = useState(0);
  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    fetch(base + '/web/session', { credentials: 'omit', cache: 'no-store', signal: controller.signal })
      .then(async response => {
        if (response.status === 404) return 'outdated' as const;
        if (!response.ok) throw Error('gateway');
        const { support } = await response.json();
        if (!(support?.clinic_api >= 1)) return 'outdated' as const;
        return support.staff_demo ? 'ready' as const : 'disabled' as const;
      })
      .then(state => { if (alive) set(state); })
      .catch(() => { if (alive) set('offline'); })
      .finally(() => clearTimeout(timer));
    return () => { alive = false; clearTimeout(timer); controller.abort(); };
  }, [attempt]);
  return {status, retry: () => { set('pending'); repeat(n => n + 1); }};
}

export default function Cabinet() {
  const { i18n } = useTranslation();
  const t: T = (ru, kk) => (i18n.language === 'kk' ? kk : ru);
  const session = useSession();
  const {status, retry} = useAvailability();
  const [cred, set] = useState<Cred | null>(null);
  const [staff, choose] = useState<Staff>('registrar');
  const [password, edit] = useState('');
  const [busy, wait] = useState(false);
  const [error, fail] = useState('');
  useEffect(
    () => () => {
      if (cred) void send(cred, staffPath, undefined, 'DELETE').catch(() => {});
    },
    [cred],
  );
  if (status !== 'ready') {
    const detail = {
      offline: t('Нет связи с сервером. Проверьте подключение.', 'Сервермен байланыс жоқ. Қосылымды тексеріңіз.'),
      outdated: t('На сервере пока нет новых сервисов клиники. Остальные разделы приложения доступны.', 'Серверде жаңа емхана қызметтері әлі жоқ. Қалған бөлімдер қолжетімді.'),
      disabled: t('Демонстрационные сервисы клиники отключены на сервере.', 'Серверде емхананың демо қызметтері өшірілген.'),
      pending: t('Проверяем доступ…', 'Қолжетімділікті тексеру…'),
    };
    return <Screen>
      <AppText variant="title">{t('Сервисы клиники','Емхана қызметтері')}</AppText>
      <Notice text={detail[status]}/>
      {status === 'pending' ? <ActivityIndicator/> : <Button title={t('Проверить снова','Қайта тексеру')} onPress={retry}/>}
      <Button variant="secondary" title={t('Назад','Артқа')} onPress={() => router.canGoBack()?router.back():router.replace('/')}/>
    </Screen>;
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
  if (cred) return <Workspace role={cred.role} t={t} cred={cred} leave={() => set(null)} />;
  async function login() {
    wait(true);
    fail('');
    try {
      const result = await send(null, staffPath, { role: staff, login: staff, password });
      set({ role: staff, token: result.access_token });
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
      <Notice text={t('Демо-клиника «Арай»', '«Арай» демо емханасы')} />
      {staffRoles.map(([id, ru, kk]) => (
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
      {PATIENT_DEMO && (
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

function Workspace({ role, t, cred, leave }: { role: Role; t: T; cred: Cred | null; leave?: () => void }) {
  const [path, go] = useState('');
  const [revision, bump] = useState(0);
  const [busy, wait] = useState(false);
  const [profile, set] = useState<{
    user: string;
    options: { features: string[]; role: string; branch: string }[];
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
        if(!Array.isArray(data?.options)) throw new Problem(503, null);
        set(data);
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
  const available = profile?.options.find((o) => o.role === role && o.branch === 'arai-center')?.features
    .length;
  const current = pages[role].find(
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
        {t('Демо · Арай · Центральный филиал', 'Демо · Арай · Орталық бөлімше')}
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
            {pages[role].map(([url, ru, kk]) => (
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
            {role === 'manager' && (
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
