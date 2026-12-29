// Access to the server. All addresses are relative: behind Home Assistant ingress the page
// lives in a folder with a changing name.
import { toast } from "./dom.js";

export const request = async (method, path, body) => {
  const response = await fetch(`api/${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(answer.error || `HTTP ${response.status}`);
  }
  return answer;
};

// For actions of the user: shows an error instead of throwing it.
export const attempt = async (action) => {
  try {
    return await action();
  } catch (error) {
    toast(error.message);
    return null;
  }
};

export const live = (onStatus, onOffline) => {
  const connect = () => {
    const address = new URL("api/live", window.location.href);
    address.protocol = address.protocol.replace("http", "ws");
    const socket = new WebSocket(address);
    socket.addEventListener("message", (message) =>
      onStatus(JSON.parse(message.data))
    );
    socket.addEventListener("close", () => {
      onOffline();
      setTimeout(connect, 3000);
    });
  };
  connect();
};
