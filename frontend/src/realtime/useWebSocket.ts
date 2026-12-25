import { useEffect, useRef, useState } from "react";
import { backoffDelay } from "./backoff";
import { connectionReducer, initialConnectionState, type ConnectionState } from "./connectionState";

export interface DashboardMessage {
  event: string;
  data: Record<string, unknown>;
  timestamp: string;
}

export interface UseWebSocketOptions {
  getToken: () => string | null;
  onOpen: () => void;
  onMessage: (message: DashboardMessage) => void;
}

export const WS_SUBPROTOCOL = "wardex";

export function useDashboardSocket(options: UseWebSocketOptions): ConnectionState["status"] {
  const [state, setState] = useState<ConnectionState>(initialConnectionState);
  const optionsRef = useRef(options);
  optionsRef.current = options;
  const timerRef = useRef<number | null>(null);
  const closedByUserRef = useRef(false);

  useEffect(() => {
    closedByUserRef.current = false;

    const connect = (): void => {
      const token = optionsRef.current.getToken();
      if (!token) {
        setState((prev) => connectionReducer(prev, { type: "offline" }));
        return;
      }
      const base = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/^http/, "ws");
      const wsUrl = `${base}/ws/dashboard`;
      const socket = new WebSocket(wsUrl, [WS_SUBPROTOCOL, `wardex.token.${token}`]);

      socket.onopen = () => {
        setState((prev) => connectionReducer(prev, { type: "open" }));
        optionsRef.current.onOpen();
      };
      socket.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data) as DashboardMessage;
          optionsRef.current.onMessage(parsed);
        } catch {
          // ignore malformed messages
        }
      };
      socket.onclose = () => {
        if (closedByUserRef.current) return;
        setState((prev) => {
          const next = connectionReducer(prev, { type: "close" });
          const delay = backoffDelay(next.attempt);
          if (timerRef.current) window.clearTimeout(timerRef.current);
          timerRef.current = window.setTimeout(connect, delay);
          return next;
        });
      };
      socket.onerror = () => {
        // close event will handle reconnect
      };
    };

    connect();

    return () => {
      closedByUserRef.current = true;
      if (timerRef.current) window.clearTimeout(timerRef.current);
    };
  }, []);

  return state.status;
}
