import { AccessDenied, Cancelled, NotFound, NotLoggedIn, RateLimited, ServerError, ApiError } from "../api/client";
import type { Key } from "../i18n/en";
import type { T } from "../i18n/LanguageContext";

/** A short, plain sentence for any error, in the interface language (S23). Never shows raw details. */
export function errorKey(err: unknown, fallback: Key = "err.generic"): Key {
  if (err instanceof Cancelled) return "err.stopped";
  if (err instanceof NotLoggedIn) return "err.signIn";
  if (err instanceof AccessDenied) return "err.denied";
  if (err instanceof NotFound) return "err.notFound";
  if (err instanceof RateLimited) return "err.rate";
  if (err instanceof ServerError) return err.status === 0 ? "err.offline" : "err.server";
  if (err instanceof ApiError) return "err.generic";
  return fallback;
}

export function errorText(err: unknown, t: T, fallback: Key = "err.generic"): string {
  return t(errorKey(err, fallback));
}
