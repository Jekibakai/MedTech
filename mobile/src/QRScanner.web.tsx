import React, { useEffect, useRef } from "react";
import jsQR from "jsqr";
import type { ScannerProps } from "./QRScanner";

/** Bundle the decoder locally. Neither camera frames nor QR tokens leave MyDoc. */
export function QRScanner({ onScan, onError }: ScannerProps) {
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    let active = true;
    let stream: MediaStream | undefined;
    let timer: ReturnType<typeof setInterval> | undefined;
    const stop = () => {
      active = false;
      clearInterval(timer);
      stream?.getTracks().forEach(track => track.stop());
    };
    async function start() {
      const feed = video.current;
      const frame = document.createElement("canvas");
      const canvas = frame.getContext("2d", { willReadFrequently: true });
      if (!feed || !canvas) return onError();
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      if (!active) return stop();
      feed.srcObject = stream;
      await feed.play();
      if (!active) return;
      timer = setInterval(() => {
        if (!feed.videoWidth || !feed.videoHeight) return;
        frame.width = Math.min(feed.videoWidth, 640);
        frame.height = Math.round(frame.width * feed.videoHeight / feed.videoWidth);
        canvas.drawImage(feed, 0, 0, frame.width, frame.height);
        const { data, width, height } = canvas.getImageData(0, 0, frame.width, frame.height);
        const qr = jsQR(data, width, height);
        if (qr?.data) {
          stop();
          onScan(qr.data);
        }
      }, 220);
    }
    start().catch(() => { if (active) onError() });
    return stop;
  }, []);
  return <video ref={video} style={{ width: "100%", maxHeight: 360 }} muted playsInline />;
}
