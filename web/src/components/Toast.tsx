import { useT } from "../i18n/LanguageContext";

/** A single glass toast. The live region around it (in ToastProvider) announces the text. */
export function Toast({ text, onClose }: { text: string; onClose: () => void }) {
  const t = useT();
  return (
    <div className="toast glass">
      <span className="toast__dot" aria-hidden="true" />
      <span>{text}</span>
      <button type="button" className="btn btn--quiet toast__close" onClick={onClose} aria-label={t("toast.close")}>
        ×
      </button>
    </div>
  );
}
