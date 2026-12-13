import React, { useEffect, useState } from "react";
import { Image, ScrollView, View } from "react-native";
import { feedback, useApp } from "./context";
import { Button, State } from "./ui";

/** Fetch in the current authorised scope. Keep the preview in memory only. */
export function PrivateImage({ path, onPages }: { path: string; onPages?: (count: number) => void }) {
  const { raw, t, revision } = useApp();
  const [result, setResult] = useState<{ path: string; uri?: string; error?: string }>();
  const [width, setWidth] = useState(0);
  const [ratio, setRatio] = useState(1);
  const [zoom, setZoom] = useState(false);
  useEffect(() => {
    let active = true;
    const failed = (err: unknown) => {
      if (active) setResult({ path, error: feedback(err, t) });
    };
    setZoom(false);
    setResult(undefined);
    raw(path).then(response => {
      if (active) onPages?.(Number(response.headers.get("X-Page-Count")) || 1);
      return response.blob();
    }).then(blob => {
      if (!active) return;
      const reader = new FileReader();
      reader.onload = () => {
        if (!active || typeof reader.result !== "string") return;
        const uri = reader.result;
        Image.getSize(uri, (w, h) => {
          if (!active) return;
          if (w && h) setRatio(w / h);
          setResult({ path, uri });
        }, () => {
          if (active) setResult({ path, error: t("Не удалось показать страницу.", "Бетті көрсету мүмкін емес.") });
        });
      };
      reader.onerror = failed;
      reader.readAsDataURL(blob);
    }).catch(failed);
    return () => { active = false; };
  }, [path, raw, revision, t, onPages]);
  if (result?.path !== path || !result.uri) return <State error={result?.path === path ? result.error : undefined} />;
  return <View onLayout={e => setWidth(e.nativeEvent.layout.width)}>
    {width > 0 && <ScrollView horizontal>
      <Image source={{ uri: result.uri }} resizeMode="contain" style={{ width: width * (zoom ? 2 : 1), aspectRatio: ratio }}
        onError={() => setResult({ path, error: t("Не удалось показать страницу.", "Бетті көрсету мүмкін емес.") })} />
    </ScrollView>}
    <Button tone="quiet" icon={zoom ? "zoom-out" : "zoom-in"} onPress={() => setZoom(!zoom)}
      label={zoom ? t("По ширине", "Ені бойынша") : t("Увеличить", "Үлкейту")} />
  </View>;
}
