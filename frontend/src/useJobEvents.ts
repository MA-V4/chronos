import { useEffect, useRef } from 'react';

export interface JobEventMessage {
  job_id: string;
  status: string;
  name?: string;
  worker_id?: string;
  retry_count?: number;
  next_retry_at?: string;
  [key: string]: unknown;
}

const WS_URL = 'ws://localhost:8000/ws/events';
const RECONNECT_DELAY_MS = 2000;

export function useJobEvents(onEvent: (event: JobEventMessage) => void) {
  const onEventRef = useRef(onEvent);

  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    function connect() {
      socket = new WebSocket(WS_URL);

      socket.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data) as JobEventMessage;
          onEventRef.current(data);
        } catch {
          // ignore malformed messages
        }
      };

      socket.onclose = () => {
        if (!cancelled) {
          reconnectTimer = setTimeout(connect, RECONNECT_DELAY_MS);
        }
      };

      socket.onerror = () => {
        socket?.close();
      };
    }

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, []);
}