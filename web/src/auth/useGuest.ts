import { useRef, useState } from "react";
import { useT } from "../i18n/LanguageContext";
import { errorText } from "../lib/errors";
import { go } from "../router";
import { useSession } from "./SessionContext";

/** Opens the client chat without a password, as a fictional client. */
export function useGuest() {
  const { guest } = useSession();
  const t = useT();
  const running = useRef(false); // a fast double click must not send two requests
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function openChat() {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      await guest();
      go("#/chat");
    } catch (err) {
      setError(err);
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  return { openChat, busy, error: error ? errorText(error, t, "err.server") : "" };
}
