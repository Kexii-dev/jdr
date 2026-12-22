// WebSocket qui se reconnecte tout seul (veille du téléphone, Wi-Fi qui saute).

export type Message =
  | { type: "tv"; view: unknown }
  | { type: "player"; view: unknown }
  | { type: "error"; message: string };

export interface Live {
  send: (msg: object) => void;
  close: () => void;
}

export function connect(path: string, onMessage: (m: Message) => void,
                        onStatus: (online: boolean) => void,
                        onGone?: () => void): Live {
  let ws: WebSocket | null = null;
  let closed = false;
  let delay = 500;

  const open = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}${path}`);
    ws.onopen = () => {
      delay = 500;
      onStatus(true);
    };
    ws.onmessage = (e) => onMessage(JSON.parse(e.data) as Message);
    ws.onclose = (e) => {
      onStatus(false);
      // 4404 : la partie n'existe pas ou vient d'être supprimée.
      if (e.code === 4404) {
        closed = true;
        onGone?.();
      }
      if (closed || e.code === 4401) return;
      setTimeout(open, delay);
      delay = Math.min(delay * 2, 8000);
    };
  };
  open();
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && !closed && ws?.readyState === WebSocket.CLOSED) open();
  });
  return {
    send: (msg) => ws?.readyState === WebSocket.OPEN && ws.send(JSON.stringify(msg)),
    close: () => {
      closed = true;
      ws?.close();
    },
  };
}
