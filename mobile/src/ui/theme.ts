/** MyDoc uses the same palette as web/src/style.css. */
export const colors = {
  background: '#F4F7F6',
  surface: '#FFFFFF',
  raised: '#E3F3EF',
  tint: '#E3F3EF',
  primary: '#006B61',
  primaryPressed: '#00534B',
  text: '#12302E',
  textMuted: '#5B6F6C',
  border: '#D9E4E1',
  danger: '#B42318',
  dangerBackground: '#FDE8E6',
  onPrimary: '#FFFFFF',
} as const;

export const spacing = { xs: 4, sm: 8, md: 16, lg: 24, xl: 32 } as const;
export const radius = { md: 12, lg: 14, pill: 12 } as const;

export const typography = {
  title: { fontFamily:'Manrope_700Bold', fontSize: 32, fontWeight: '700', lineHeight: 39, letterSpacing: -1.1 },
  subtitle: { fontFamily:'Manrope_600SemiBold', fontSize: 19, fontWeight: '600', lineHeight: 25, letterSpacing: -0.42 },
  body: { fontFamily:'Manrope_400Regular', fontSize: 16, fontWeight: '400', lineHeight: 23, letterSpacing: -0.15 },
  caption: { fontFamily:'Manrope_400Regular', fontSize: 14, fontWeight: '400', lineHeight: 20 },
} as const;
