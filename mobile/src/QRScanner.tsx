import React, { useEffect, useState } from "react";
import { Camera, CameraView } from "expo-camera";
import { State } from "./ui";

export type ScannerProps = { onScan: (token: string) => void; onError: () => void };

export function QRScanner({ onScan, onError }: ScannerProps) {
  const [granted, setGranted] = useState(false);
  useEffect(() => {
    let active = true;
    Camera.requestCameraPermissionsAsync().then(result => {
      if (!active) return;
      if (result.granted) setGranted(true);
      else onError();
    }).catch(() => { if (active) onError() });
    return () => { active = false; };
  }, []);
  if (!granted) return <State />;
  return <CameraView style={{ width: "100%", height: 260 }} facing="back"
    barcodeScannerSettings={{ barcodeTypes: ["qr"] }} onMountError={onError}
    onBarcodeScanned={({ data }) => onScan(data)} />;
}
