import { useEffect } from 'react';
import { queryClient } from '@/api/queryClient';
import Cabinet from '@/clinic/Cabinet';

export default function Clinic() {
  // A lab reservation or reschedule can change the regular calendar and visit list.
  useEffect(
    () => () => {
      void queryClient.invalidateQueries();
    },
    [],
  );
  return <Cabinet />;
}
