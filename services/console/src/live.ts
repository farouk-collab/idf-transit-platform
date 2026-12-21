/** Flux temps réel de l'API (WebSocket /ws/live) avec reconnexion automatique. */
import { useEffect, useRef, useState } from "react";
import { API_URL } from "./api";

export interface LiveMessage {
  type: "line_status" | "disruption" | "stop_alert";
  data: Record<string, any>;
}

export function useLive(onMessage: (m: LiveMessage) => void): boolean {
  const [connected, setConnected] = useState(false);
  const handler = useRef(onMessage);
  handler.current = onMessage;

  useEffect(() => {
    let ws: WebSocket | undefined;
    let retry: ReturnType<typeof setTimeout>;
    let stopped = false;
    const open = () => {
      ws = new WebSocket(`${API_URL.replace(/^http/, "ws")}/ws/live`);
      ws.onopen = () => setConnected(true);
      ws.onmessage = (e) => handler.current(JSON.parse(e.data));
      ws.onclose = () => {
        setConnected(false);
        if (!stopped) retry = setTimeout(open, 3000);
      };
    };
    open();
    return () => {
      stopped = true;
      clearTimeout(retry);
      ws?.close();
    };
  }, []);
  return connected;
}
