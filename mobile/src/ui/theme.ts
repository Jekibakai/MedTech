/** MyDoc uses light text on dark surfaces. The lavender accent also serves as link text. */
export const colors = {
  background: '#15121F',
  surface: '#1D1B28',
  raised: '#292637',
  tint: '#362D50',
  primary: '#B99AFF',
  primaryPressed: '#A281F0',
  text: '#F8F7FC',
  textMuted: '#B8B4C8',
  border: '#3C374B',
  danger: '#FFA6AE',
  dangerBackground: '#45232F',
  onPrimary: '#180D2D',
} as const;

export const spacing = { xs: 4, sm: 8, md: 16, lg: 24, xl: 32 } as const;
export const radius = { md: 14, lg: 22, pill: 999 } as const;

export const typography = {
  title: { fontSize: 32, fontWeight: '700', lineHeight: 39, letterSpacing: -1.1 },
  subtitle: { fontSize: 19, fontWeight: '600', lineHeight: 25, letterSpacing: -0.42 },
  body: { fontSize: 16, fontWeight: '400', lineHeight: 23, letterSpacing: -0.15 },
  caption: { fontSize: 14, fontWeight: '400', lineHeight: 20 },
} as const;
