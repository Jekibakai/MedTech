export type Child = { id: string; name: 'childName' | 'pendingName'; verified: boolean };

export function allowedChild(children: Child[], id: string) {
  return children.find(child => child.id === id && child.verified === true);
}

// В Access v0 отсутствуют делегированные права. Никаких запросов с токеном родителя.
export const sampleChildren: Child[] = [
  { id: 'example-1', name: 'childName', verified: true },
  { id: 'example-2', name: 'pendingName', verified: false },
];
