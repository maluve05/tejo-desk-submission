import type { Source } from "../api/types";
import { useT } from "../i18n/LanguageContext";

const EQUIBLES_URL = "https://equibles.com";

/** One source: "Equibles" (links to equibles.com) or "Pack" (a pack file), with its date. */
export function SourceTag({ source }: { source: Source | null | undefined }) {
  const t = useT();
  if (!source || (source.kind !== "equibles" && source.kind !== "pack")) {
    return <span className="source source--missing">{t("src.none")}</span>;
  }
  return (
    <span className="source">
      {source.kind === "equibles" ? (
        <a className="source__kind" href={EQUIBLES_URL} target="_blank" rel="noopener noreferrer">
          Equibles
        </a>
      ) : (
        <span className="source__kind">{t("src.pack")}</span>
      )}
      <span>{String(source.label ?? "").replace(/^Equibles /, "")}</span>
      {source.date ? <span className="muted">· {String(source.date)}</span> : null}
    </span>
  );
}

export function SourceList({ sources }: { sources: Source[] | null | undefined }) {
  const t = useT();
  if (!sources || sources.length === 0) return null;
  return (
    <div className="sources" aria-label={t("src.list")}>
      {sources.map((s, i) => (
        <SourceTag key={i} source={s} />
      ))}
    </div>
  );
}
