import { Text, View } from 'react-native';
import Svg, { Circle, Defs, G, LinearGradient, Path, Pattern, Rect, Stop, Use } from 'react-native-svg';
import { colors } from './theme';

export function Logo() {
  return (
    <View
      accessible
      accessibilityLabel="MyDoc"
      style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}
    >
      <Svg width={36} height={36} viewBox="0 0 40 40">
        <Rect width={40} height={40} rx={13} fill={colors.primary} />
        <Path
          d="M10 25V14c0-2 2-3 4-1l6 7 6-7c2-2 4-1 4 1v11"
          fill="none"
          stroke="white"
          strokeWidth={4}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <Circle cx={20} cy={27} r={2.5} fill="white" />
      </Svg>
      <Text style={{ fontSize: 24, fontWeight: '700', color: colors.primary }}>MyDoc</Text>
    </View>
  );
}

export function Landscape() {
  return (
    <View
      aria-hidden
      style={{
        width: '100%',
        aspectRatio: 580 / 380,
        backgroundColor: colors.primary,
        borderRadius: 14,
        overflow: 'hidden',
      }}
    >
      <Svg width="100%" height="100%" viewBox="0 0 580 380">
        <Defs>
          <G id="pine">
            <Path fill="#075f57" d="M-2 0v-17h-14l9-18h-6l9-20h-5l10-27 10 27H6l8 20H9l9 18H3V0Z" />
            <Path fill="#0b4d48" d="M1 0v-82l10 27H6l8 20H9l9 18H3V0Z" />
          </G>
          <Pattern id="glass" width="29" height="36" patternUnits="userSpaceOnUse">
            <Rect x="3" y="5" width="21" height="22" rx="1.5" fill="#27777a" />
            <Path d="M4 6h19v7H4" fill="#165c62" />
            <Path d="M4 19h19" stroke="#73b7ad" />
          </Pattern>
          <LinearGradient id="sunset" x2="0" y2="1">
            <Stop stopColor="#ffcc87" />
            <Stop offset="1" stopColor="#fa9471" />
          </LinearGradient>
        </Defs>
        <Circle cx="378" cy="135" r="106" fill="url(#sunset)" />
        <Circle cx="378" cy="135" r="125" stroke="#fff" opacity=".23" fill="none" />
        <Path fill="#7ec3b6" d="M0 150L60 88l24 20 44-48 85 74 52-42 70 62 49-28 30 19 88-95 78 56v220H0Z" />
        <Path
          fill="#d8f2dc"
          d="m87 105 41-45 48 42-41-17-7 9-10-7zM445 112l57-62 78 56-64-31-10 11-10-12-15 22-6-4z"
        />
        <Path fill="#4aab9c" d="m0 91 98 86 69-51 78 77 80-39 78 16 105-73 72 34v191H0Z" />
        <Path fill="#248678" d="M0 165Q100 171 248 231T580 134v221H0Z" />
        <G stroke="#ffedc3" fill="none" strokeWidth="2.4" strokeLinecap="round">
          <Path d="M201 30q10 0 15 8 3-8 13-9M243 49q6 0 10 5 3-6 10-6M67 59q7-1 12 5 3-6 9-7" />
        </G>
        <Path fill="#095950" d="M0 263q115-61 244 10t336-44v151H0Z" />
        <Use href="#pine" transform="translate(54 296) scale(1.7)" />
        <Use href="#pine" transform="translate(93 271) scale(1.2)" />
        <Use href="#pine" transform="translate(505 284) scale(1.8)" />
        <Path fill="#b5dad0" d="M133 163h302v145H133Z" />
        <Path fill="#fcf4dd" d="M127 158h313v10H127zM100 216h387v99H100z" />
        <Path fill="#8ec1b4" d="M435 168v48h52v99h-28v-90h-24V168z" />
        <Path fill="url(#glass)" d="M145 176h254v34H145zM116 216h333v74H116z" />
        <Path fill="#95c8bc" d="M224 127h126v187H224Z" />
        <Path fill="#fff8e2" d="M239 126h111v188H239z" />
        <Path fill="#ef795a" d="M286 144h17v17h17v17h-17v17h-17v-17h-17v-17h17Z" />
        <Path fill="#175f60" d="M257 234h75v81h-75Z" />
        <Path fill="#409687" d="M264 245h28v67h-28zM297 245h28v67h-28z" />
        <Path fill="#105751" d="M223 220h146v15H223Z" />
        <Path fill="#53ac99" d="M217 215h146v13H217Z" />
        <Path fill="#c0dbc5" d="M246 313h97l25 21H221Z" />
        <Path fill="#fbe5b8" d="M0 325h580v55H0Z" />
        <Path fill="#82b8a0" d="M0 345h580v35H0Z" />
        <Path fill="#fbe5b8" d="m241 334 117-2 72 48H151z" />
        <Path
          fill="#0d6656"
          d="M0 281q51-37 105 15 38-34 68 13 33-19 56 17H0ZM580 224q-74-11-100 67-36-19-65 18-34-15-60 17h225Z"
        />
        <Path
          fill="#03483f"
          d="M0 301q59-5 88 25 49-21 110 7L87 380H0ZM580 278q-69-6-105 40-36-8-66 15l86 47h85Z"
        />
        <Use href="#pine" transform="translate(36 385) scale(2.5)" />
        <Use href="#pine" transform="translate(539 373) scale(2.75)" />
      </Svg>
    </View>
  );
}
