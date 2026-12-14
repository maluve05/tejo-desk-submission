import { useRef, useState, type FormEvent } from "react";
import { api, Cancelled } from "../api/client";
import type { EarningsNote, EarningsNoteDraft } from "../api/types";
import { PlainText } from "../components/PlainText";
import { SourceList, SourceTag } from "../components/SourceTag";
import { Skeleton } from "../components/Skeleton";
import { ErrorState } from "../components/States";
import { useToast } from "../components/ToastContext";
import { useT, type T } from "../i18n/LanguageContext";
import { errorText } from "../lib/errors";

const ID_PATTERN = /^[A-Za-z0-9:.-]{1,20}$/;

function noteAsText(note: EarningsNoteDraft, t: T): string {
  const changed = (Array.isArray(note.what_changed) ? note.what_changed : []).map((c) => `- ${String(c)}`);
  const numbers = (Array.isArray(note.numbers) ? note.numbers : []).map((n) => `- ${String(n.label)}: ${String(n.value)}`);
  return [
    `${String(note.company ?? "")} (${String(note.equibles_id ?? "")}), ${String(note.period ?? "")}`,
    "",
    t("notes.changed"),
    ...changed,
    "",
    t("notes.thesis"),
    String(note.thesis ?? ""),
    "",
    t("notes.numbers"),
    ...numbers,
  ].join("\n");
}

function Draft({ note }: { note: EarningsNoteDraft }) {
  const t = useT();
  const toast = useToast();
  // An approved note shows the text that was approved, not a fresh draft.
  const [text, setText] = useState(() =>
    note.status === "approved" && note.approved_text ? String(note.approved_text) : noteAsText(note, t),
  );
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(note.status === "approved");
  const [error, setError] = useState("");

  async function approve() {
    if (busy || !text.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api.approveNote(note.id, text.trim());
      setDone(true);
      toast(t("notes.toast"));
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  const numbers = Array.isArray(note.numbers) ? note.numbers : [];
  const notices = Array.isArray(note.notices) ? note.notices.map(String).filter(Boolean) : [];

  return (
    <article className="panel detail" aria-labelledby="note-title">
      <header className="detail__section">
        <h2 id="note-title">
          {String(note.company ?? "")} ({String(note.equibles_id ?? "")})
        </h2>
        <span className="caption">
          {String(note.period ?? "")} · {done ? t("notes.approved") : t("notes.notApproved")}
        </span>
      </header>

      {notices.length > 0 ? (
        <div className="notice notice--spaced" role="note" aria-label={t("notes.notices")}>
          <ul className="notes-list">
            {notices.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <section className="detail__section">
        <h3>{t("notes.changed")}</h3>
        <ul className="bullets">
          {(Array.isArray(note.what_changed) ? note.what_changed : []).map((c, i) => (
            <li key={i}>{String(c)}</li>
          ))}
        </ul>
      </section>

      <section className="detail__section">
        <h3>{t("notes.thesis")}</h3>
        <PlainText text={note.thesis} />
      </section>

      <section className="detail__section">
        <h3>{t("notes.numbers")}</h3>
        {numbers.length === 0 ? (
          <p className="muted">{t("notes.noNumbers")}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t("notes.figure")}</th>
                  <th scope="col" className="num">{t("notes.value")}</th>
                  <th scope="col">{t("limits.source")}</th>
                </tr>
              </thead>
              <tbody>
                {numbers.map((n, i) => (
                  <tr key={i}>
                    <td>{String(n.label ?? "")}</td>
                    <td className="num">{String(n.value ?? "")}</td>
                    <td>
                      <SourceTag source={n.source} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <SourceList sources={note.sources} />
      </section>

      <section className="detail__section">
        <h3>
          <label htmlFor="note-text">{t("notes.final")}</label>
        </h3>
        <textarea
          id="note-text"
          className="textarea"
          rows={12}
          maxLength={8000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={done}
        />
      </section>

      {error ? (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      ) : null}
      <div className="actions">
        <button type="button" className="btn btn--primary" onClick={approve} disabled={busy || done || !text.trim()}>
          {done ? t("notes.approved") : busy ? t("notes.approving") : t("notes.approve")}
        </button>
        <span className="caption">{t("notes.who")}</span>
      </div>
    </article>
  );
}

export function EarningsNotePage() {
  const t = useT();
  const [company, setCompany] = useState("");
  const [note, setNote] = useState<EarningsNote | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef<AbortController | null>(null);

  async function draft(e: FormEvent) {
    e.preventDefault();
    const id = company.trim().toUpperCase();
    if (!ID_PATTERN.test(id) || busy) return;
    const ctrl = new AbortController();
    inFlight.current = ctrl;
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      setNote(await api.earningsNote(id, ctrl.signal));
    } catch (err) {
      if (!(err instanceof Cancelled)) setError(err);
    } finally {
      inFlight.current = null;
      setBusy(false);
    }
  }

  function cancel() {
    inFlight.current?.abort();
  }

  const valid = ID_PATTERN.test(company.trim());

  return (
    <section aria-labelledby="earnings-title">
      <div className="page-head">
        <div>
          <h1 id="earnings-title">{t("notes.title")}</h1>
          <p>{t("notes.intro")}</p>
        </div>
      </div>

      <form className="search-row panel" onSubmit={draft}>
        <div className="field">
          <label htmlFor="company">{t("notes.company")}</label>
          <input
            id="company"
            className="input"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            maxLength={20}
            value={company}
            onChange={(e) => setCompany(e.target.value)}
          />
        </div>
        {busy ? (
          <button type="button" className="btn btn--secondary" onClick={cancel}>
            {t("limits.cancel")}
          </button>
        ) : (
          <button type="submit" className="btn btn--primary" disabled={!valid}>
            {t("notes.draft")}
          </button>
        )}
      </form>

      <div className="stack">
        {busy ? (
          <>
            <p className="loading">
              <span className="spinner" aria-hidden="true" />
              <span>{t("notes.drafting")}</span>
            </p>
            <Skeleton kind="note" label={t("notes.drafting")} />
          </>
        ) : error ? (
          <ErrorState error={error} />
        ) : note && note.status === "unavailable" ? (
          <div className="state" role="status">
            <h2>{t("notes.none.title")}</h2>
            <PlainText text={(note as { reason?: string }).reason ?? t("notes.none.body")} />
          </div>
        ) : note ? (
          <Draft key={(note as EarningsNoteDraft).id} note={note as EarningsNoteDraft} />
        ) : (
          <div className="state">
            <h2>{t("notes.pick.title")}</h2>
            <p>{t("notes.pick.body")}</p>
          </div>
        )}
      </div>
    </section>
  );
}
