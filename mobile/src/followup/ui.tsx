import React, { type PropsWithChildren, type ComponentProps } from 'react';
import { ActivityIndicator, Pressable, Text, TextInput, View, type TextInputProps, type TextProps, type ViewProps, type StyleProp, type ViewStyle } from 'react-native';
import Feather from '@expo/vector-icons/Feather';
import { colors as theme } from '@/ui/theme';
import { useApp } from './context';

/** Палитра экранов сопровождения — из общей светлой темы MyDoc (src/ui/theme.ts). */
export const colors = {
  ink:theme.text, muted:theme.textMuted, primary:theme.primary, paper:theme.surface, bg:theme.background, line:theme.border,
  danger:theme.danger, soft:theme.tint, navy:theme.primary, lavender:theme.raised, purple:theme.primary, amber:'#8A5A00',
  onPrimary:theme.onPrimary, dangerSoft:theme.dangerBackground, amberSoft:'#FFF1D6'
};
export type IconName = ComponentProps<typeof Feather>['name'];
export function Icon({name,size=20,color=colors.primary}:{name:IconName;size?:number;color?:string}) {
  return <Feather name={name} size={size} color={color}/>;
}
export function Card({style,...rest}:ViewProps) {
  return <View {...rest} style={[{padding:18, borderRadius:14, backgroundColor:colors.paper, borderColor:colors.line, borderWidth:1, gap:12}, style]}/>;
}
export function Label({style,...rest}:TextProps) {
  return <Text {...rest} style={[{fontFamily:'Manrope_400Regular',fontSize:15,lineHeight:22,color:colors.ink,flexShrink:1},style]} />;
}
export function Small({style,...rest}:TextProps) {
  return <Label {...rest} style={[{fontSize:13,lineHeight:19,color:colors.muted},style]}/>;
}
export function Heading({style,...rest}:TextProps) {
  return <Label accessibilityRole="header" {...rest} style={[{fontSize:19,lineHeight:25,fontWeight:'700',letterSpacing:-0.35},style]}/>;
}
export function Title({style,...rest}:TextProps) {
  return <Heading {...rest} style={[{fontSize:28,lineHeight:34,letterSpacing:-.9},style]} />;
}
export function Row({style,...rest}:ViewProps) {
  return <View {...rest} style={[{flexDirection:'row',alignItems:'center',gap:10},style]}/>;
}
export function Group({style,...rest}:ViewProps) {
  return <Row {...rest} style={[{flexWrap:"wrap",gap:8},style]}/>;
}
export function Field({style,...rest}:TextInputProps) {
  return <TextInput placeholderTextColor={colors.muted} accessibilityLabel={rest.placeholder} {...rest}
    style={[{paddingHorizontal:14,paddingVertical:12,minHeight:48,backgroundColor:colors.paper,borderWidth:1,borderColor:colors.line,borderRadius:14,fontSize:16,color:colors.ink},rest.multiline && {minHeight:84,textAlignVertical:"top"},style]} />;
}
type ActionProps = {label:string;onPress:()=>void;disabled?:boolean;tone?:"primary"|"secondary"|"quiet"|"danger";icon?:IconName;style?:StyleProp<ViewStyle>};
export function Button({label,onPress,disabled,tone="primary",icon,style}: ActionProps) {
  const color = tone==='primary'||tone==='danger' ? colors.onPrimary : colors.primary;
  return <Pressable onPress={onPress} accessibilityLabel={label} accessibilityRole="button" disabled={disabled} accessibilityState={{disabled:!!disabled}}
    style={({pressed})=>[{backgroundColor:{primary:colors.primary,quiet:'transparent',secondary:colors.soft,danger:colors.danger}[tone],
      alignItems:'center',justifyContent:'center',flexDirection:'row',gap:8,borderRadius:14,minHeight:46,paddingHorizontal:14,paddingVertical:10,
      opacity:disabled?.50:pressed?.72:1},style]}>
    {icon && <Icon name={icon} size={18} color={color}/>}
    <Label style={{color,fontWeight:'600',textAlign:'center'}}>{label}</Label>
  </Pressable>;
}
export function Choice({label,onPress,active}:{label:string;onPress:()=>void;active?:boolean}) {
  return <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} accessibilityState={{selected:!!active}}
    style={({pressed})=>({minHeight:42,paddingHorizontal:14,paddingVertical:9,borderRadius:24,borderWidth:1,
      borderColor:active?colors.navy:colors.line,backgroundColor:active?colors.navy:colors.paper,opacity:pressed?.75:1,justifyContent:"center"})}>
    <Label style={{fontSize:14,fontWeight:'600',color:active?colors.onPrimary:colors.ink}}>{label}</Label>
  </Pressable>;
}
export function IconButton({onPress,icon,label}:{onPress:()=>void;icon:IconName;label:string}) {
  return <Pressable onPress={onPress} accessibilityLabel={label} accessibilityRole="button" style={({pressed})=>({backgroundColor:pressed?colors.soft:colors.paper,
    height:44,width:44,borderRadius:16,justifyContent:"center",alignItems:"center",borderWidth:1,borderColor:colors.line})}>
    <Icon name={icon} color={colors.ink}/></Pressable>;
}
export function ListLink({label,sub,icon,onPress,accent=false}:ActionProps & {sub?:string;accent?:boolean}) {
  return <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress} style={({pressed})=>({opacity:pressed?.65:1,paddingVertical:4})}>
    <Row style={{gap:13,minHeight:46}}>
      {icon && <View style={{width:44,height:44,borderRadius:15,backgroundColor:accent?colors.lavender:colors.soft,alignItems:"center",justifyContent:"center"}}>
        <Icon name={icon} color={accent?colors.purple:colors.primary}/>
      </View>}
      <View style={{flex:1,gap:2}}><Label style={{fontWeight:'600',fontSize:16}}>{label}</Label>{sub ? <Small>{sub}</Small> : null}</View>
      <Icon name="chevron-right" color={colors.muted}/>
    </Row>
  </Pressable>;
}
export function Badge({children,tone='green'}:PropsWithChildren<{tone?:'red'|'green'|'purple'|'amber'|'grey'}>) {
  const [fg,bg] = {red:[colors.danger,colors.dangerSoft],green:[colors.primary,colors.soft],purple:[colors.purple,colors.lavender],amber:[colors.amber,colors.amberSoft],grey:[colors.muted,colors.bg]}[tone];
  return <View style={{alignSelf:'flex-start',borderRadius:14,paddingHorizontal:10,paddingVertical:4,backgroundColor:bg}}>
    <Small style={{color:fg,fontWeight:'600'}}>{children}</Small></View>;
}
export function ErrorLine({text}:{text?:string}) {
  return text ? <Label accessibilityRole="alert" style={{color:colors.danger,fontWeight:'500'}}>{text}</Label> : null;
}
export function Hint({children}:PropsWithChildren) {
  return <Row style={{alignItems:'flex-start'}}><Icon name="info" size={17} color={colors.muted}/><Small>{children}</Small></Row>;
}
export function State({error,empty}:{error?:string;empty?:string}) {
  const {t,refresh}=useApp();
  if (error) return <Card><ErrorLine text={error}/><Button tone="secondary" label={t("Повторить","Қайталау")} onPress={refresh} /></Card>;
  if (empty) return <Card><Row><Icon name="inbox"/><Label>{empty}</Label></Row></Card>;
  return <ActivityIndicator color={colors.primary} style={{padding:28}}/>;
}
export function Brand({small=false}:{small?:boolean}) {
  const size=small ? 30:42;
  return <Row style={{gap:8}}>
    <View style={{width:size,height:size,borderRadius:size*.34,justifyContent:'center',alignItems:'center',backgroundColor:colors.primary}}>
      <View style={{width:size*.58,height:size*.19,borderRadius:3,backgroundColor:colors.onPrimary}}/>
      <View style={{position:'absolute',height:size*.58,width:size*.19,borderRadius:3,backgroundColor:colors.onPrimary}}/>
      <View style={{position:'absolute',right:size*.14,top:size*.14,height:size*.14,width:size*.14,borderRadius:5,backgroundColor:colors.ink}}/>
    </View>
    <Heading style={{fontSize:small?20:28,lineHeight:small?25:36,letterSpacing:-.8}}>MyDoc</Heading>
  </Row>
}
