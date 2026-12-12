import { RoleTabs } from '@/ui/RoleTabs';

/** Нижнее меню пациента: Главная, Запись, Медкарта, Лечение, Профиль. */
export default function PatientLayout() {
  return (
    <RoleTabs
      tabs={[
        { name: 'index', title: 'patientTabs.home', icon: 'home-outline' },
        { name: 'booking', title: 'patientTabs.booking', icon: 'calendar-outline' },
        { name: 'records', title: 'patientTabs.records', icon: 'document-text-outline' },
        { name: 'treatment', title: 'patientTabs.treatment', icon: 'medkit-outline' },
        { name: 'profile', title: 'patientTabs.profile', icon: 'person-circle-outline' },
      ]}
    />
  );
}
