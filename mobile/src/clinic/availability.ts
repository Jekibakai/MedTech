import { useEffect, useState } from 'react';
import { API_URL } from '@/config';

type Availability = 'pending' | 'ready' | 'offline' | 'outdated' | 'disabled';

export function useAvailability(enabled = true, includeLive = false) {
  const [live, setLive] = useState(false);
  const [demo, setDemo] = useState(false);
  const [status, set] = useState<Availability>('pending');
  const [attempt, repeat] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    fetch(API_URL.replace(/\/+$/, '') + '/api/v1/web/session', {
      credentials: 'omit',
      cache: 'no-store',
      signal: controller.signal,
    })
      .then(async (response) => {
        if (response.status === 404) return 'outdated' as const;
        if (!response.ok) throw Error('gateway');
        const { support } = await response.json();
        if (!(support?.clinic_api >= 1)) return 'outdated' as const;
        if (alive) {
          setLive(!!support.staff_live);
          setDemo(!!support.staff_demo);
        }
        return support.staff_demo || (includeLive && support.staff_live)
          ? ('ready' as const)
          : ('disabled' as const);
      })
      .then((state) => {
        if (alive) set(state);
      })
      .catch(() => {
        if (alive) set('offline');
      })
      .finally(() => clearTimeout(timer));
    return () => {
      alive = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [attempt, enabled, includeLive]);
  return {
    status,
    live,
    demo,
    retry: () => {
      set('pending');
      repeat((n) => n + 1);
    },
  };
}
