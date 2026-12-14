import React, { Children, createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { AppState, Pressable, Share, Switch, Text, TextInput, View } from 'react-native';
import { randomUUID } from 'expo-crypto';
import { API_URL } from '@/config';
import { colors as c } from '@/ui/theme';
export { Fragment } from 'react';
export const uuid = randomUUID;
export const clipboard = false;
export const origin = API_URL.replace(/\/+$/, '');
export const active = () => AppState.currentState === 'active';
export const focus = (refresh: () => void) =>
  AppState.addEventListener('change', (state) => {
    if (state === 'active') refresh();
  });
export const share = (message: string) => Share.share({ message });

type Field = { value: string };
type Registry = Map<string, Field>;
export function values(form: { fields: Registry }) {
  return new Map(Array.from(form.fields, ([name, field]) => [name, field.value]));
}
type Props = Record<string, any> & { children?: ReactNode };
const Form = createContext<{
  fields: Registry;
  disabled: boolean;
  change: () => void;
  submit: () => void;
} | null>(null);
export const Ink = createContext(c.text as string);

function NativeForm(p: Props) {
  const [fields] = useState<Registry>(() => new Map());
  function submit() {
    if (!p.inert)
      p.onSubmit({
        preventDefault() {},
        currentTarget: { fields, elements: { namedItem: (k: string) => fields.get(k) } },
      });
  }
  return (
    <Form.Provider value={{ fields, submit, disabled: !!p.inert, change: () => p.onChange?.() }}>
      <Block {...p} />
    </Form.Provider>
  );
}

function Control(p: Props) {
  const form = useContext(Form);
  const choices = Children.toArray(p.children).filter(React.isValidElement) as React.ReactElement<Props>[];
  const optionValue = (opt: React.ReactElement<Props>) => String(opt.props.value ?? opt.props.children);
  const [local, set] = useState(String(p.defaultValue ?? (choices.length ? optionValue(choices[0]) : '')));
  const value = String(p.value ?? local);
  const [expanded, expand] = useState(false);
  const disabled = !!(p.disabled || form?.disabled);
  const fields = form?.fields;
  useEffect(() => {
    if (!fields || !p.name || disabled) return;
    fields.set(p.name, {
      get value() {
        return value;
      },
      set value(v: string) {
        set(v);
      },
    });
    return () => {
      fields.delete(p.name);
    };
  }, [fields, p.name, disabled, value]);
  const change = (next: string, checked?: boolean) => {
    set(next);
    p.onChange?.({ target: { value: next, checked } });
    form?.change();
  };
  const style = {
    backgroundColor: c.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: c.border,
    padding: 12,
    minHeight: 46,
    opacity: disabled ? 0.55 : 1,
  };
  if (p.type === 'checkbox' || p.type === 'radio')
    return (
      <Switch
        accessibilityLabel={p['aria-label']}
        disabled={disabled}
        value={!!p.checked}
        onValueChange={(v) => change(value, v)}
        trackColor={{ true: c.primary }}
      />
    );
  if (p.tag === 'select') {
    const selected = choices.find((o) => optionValue(o) === value) ?? choices[0];
    return (
      <View style={{ gap: 4 }}>
        <Pressable
          accessibilityRole="button"
          disabled={disabled}
          style={style}
          onPress={() => expand(!expanded)}
        >
          <Text style={{ color: c.text }}>{selected?.props.children} ▾</Text>
        </Pressable>
        {expanded &&
          choices.map((o, i) => (
            <Pressable
              key={i}
              disabled={disabled || o.props.disabled}
              onPress={() => {
                change(optionValue(o));
                expand(false);
              }}
              style={[style, { backgroundColor: o === selected ? c.tint : c.surface }]}
            >
              <Text style={{ color: c.primary }}>{o.props.children}</Text>
            </Pressable>
          ))}
      </View>
    );
  }
  const hints: Record<string, string> = {
    date: 'YYYY-MM-DD',
    time: 'HH:MM',
    'datetime-local': 'YYYY-MM-DDTHH:MM',
  };
  return (
    <TextInput
      accessibilityLabel={p['aria-label']}
      editable={!disabled && !p.readOnly}
      multiline={p.tag === 'textarea'}
      style={[style, { color: c.text, fontSize: 16 }]}
      autoCapitalize="none"
      secureTextEntry={p.type === 'password'}
      keyboardType={p.type === 'number' ? 'numeric' : 'default'}
      value={value}
      maxLength={p.maxLength}
      placeholder={p.placeholder ?? hints[p.type]}
      placeholderTextColor={c.textMuted}
      onChangeText={(v) => change(v)}
    />
  );
}

function Block(p: Props) {
  const form = useContext(Form);
  const ink = useContext(Ink);
  const classes = String(p.className ?? '').split(' ');
  const button = p.tag === 'button';
  const secondary = classes.some((k) => ['secondary', 'link', 'item', 'icon'].includes(k));
  const disabled = !!(p.disabled || form?.disabled);
  const heading = ['h2', 'h3', 'summary', 'strong', 'b'].includes(p.tag);
  const compact = p.tag === 'small' || classes.includes('small');
  const color = button
    ? secondary
      ? c.primary
      : c.onPrimary
    : compact || classes.includes('muted')
      ? c.textMuted
      : ink;
  const row = button || classes.some((k) => ['row', 'between', 'badge'].includes(k));
  const card = classes.some((k) => ['card', 'item', 'notice', 'badge'].includes(k));
  const children = Children.map(p.children, (v) =>
    typeof v === 'string' || typeof v === 'number' ? (
      <Text
        selectable={!button}
        style={{
          color,
          flexShrink: 1,
          fontFamily: heading || button ? 'Manrope_700Bold' : 'Manrope_400Regular',
          fontWeight: heading || button ? '700' : '400',
          fontSize: p.tag === 'h2' ? 20 : compact ? 13 : 16,
        }}
      >
        {v}
      </Text>
    ) : (
      v
    ),
  );
  const content = <Ink.Provider value={color}>{children}</Ink.Provider>;
  if (button)
    return (
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={p['aria-label']}
        disabled={disabled}
        onPress={p.onClick ?? (p.type === 'button' ? undefined : form?.submit)}
        style={({ pressed }) => ({
          flexDirection: 'row',
          flexWrap: 'wrap',
          justifyContent: 'center',
          alignItems: 'center',
          gap: 7,
          padding: 12,
          minHeight: 44,
          opacity: disabled ? 0.5 : pressed ? 0.75 : 1,
          borderRadius: 12,
          backgroundColor: secondary ? c.tint : classes.includes('danger') ? c.danger : c.primary,
        })}
      >
        {content}
      </Pressable>
    );
  return (
    <View
      style={{
        gap: row ? 6 : 10,
        flexShrink: 1,
        flexDirection: row ? 'row' : 'column',
        flexWrap: row ? 'wrap' : 'nowrap',
        alignItems: row ? 'center' : 'stretch',
        ...(card
          ? {
              padding: 13,
              backgroundColor: classes.includes('badge') ? c.tint : c.surface,
              borderRadius: 14,
              borderColor: c.border,
              borderWidth: 1,
            }
          : {}),
      }}
    >
      {content}
    </View>
  );
}

// Only component types and native views leave this factory. Options are read by Control.
export function element(type: any, props: Props | null, ...children: ReactNode[]) {
  if (typeof type !== 'string') return React.createElement(type, props, ...children);
  const host =
    type === 'form' ? NativeForm : ['select', 'input', 'textarea'].includes(type) ? Control : Block;
  return React.createElement(host, { ...props, tag: type }, ...children);
}
