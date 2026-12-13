export type Child = { id: string; name: string; verified: boolean };

export function allowedChild(children: Child[], id: string) {
  return children.find(child => child.id === id && child.verified === true);
}

// Примеры для модульного теста. В приложении профили загружаются с сервера.
export const sampleChildren: Child[] = [
  { id: 'example-1', name: 'childName', verified: true },
  { id: 'example-2', name: 'pendingName', verified: false },
];
