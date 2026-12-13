import { RoleTabs } from '@/ui/RoleTabs';

/** Нижнее меню врача: Сегодня, Расписание, Пациенты, Сервисы, Профиль. */
export default function DoctorLayout() {
  return (
    <RoleTabs
      tabs={[
        { name: 'index', title: 'doctorTabs.today', icon: 'today-outline' },
        { name: 'schedule', title: 'doctorTabs.schedule', icon: 'calendar-outline' },
        { name: 'patients', title: 'doctorTabs.patients', icon: 'people-outline' },
        { name: 'services', title: 'doctorTabs.services', icon: 'grid-outline' },
        { name: 'profile', title: 'doctorTabs.profile', icon: 'person-circle-outline' },
      ]}
    />
  );
}
