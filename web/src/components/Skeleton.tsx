import { useT } from "../i18n/LanguageContext";

// Grey blocks shaped like the page that is loading (F25). The shimmer stops under reduced motion,
// and the label is read out to screen readers.
function Bar({ w = "100%", h = 14 }: { w?: string; h?: number }) {
  return <span className="sk" style={{ width: w, height: h }} />;
}

export type SkeletonKind = "inbox" | "limits" | "note" | "briefing" | "detail";

export function Skeleton({ kind, label }: { kind: SkeletonKind; label?: string }) {
  const t = useT();
  return (
    <div className="skeleton" role="status" aria-live="polite">
      <span className="visually-hidden">{label ?? t("state.loading")}…</span>
      <div aria-hidden="true">{body(kind)}</div>
    </div>
  );
}

function body(kind: SkeletonKind) {
  switch (kind) {
    case "inbox":
      return (
        <>
          <div className="stats">
            {[0, 1, 2].map((i) => (
              <div key={i} className="stat sk-card">
                <Bar w="40%" h={28} />
                <Bar w="80%" />
              </div>
            ))}
          </div>
          <div className="inbox">
            <div className="sk-list">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="sk-card">
                  <Bar w="50%" h={16} />
                  <Bar />
                  <Bar w="70%" />
                </div>
              ))}
            </div>
            <div className="panel sk-card hide-narrow">
              <Bar w="40%" h={20} />
              <Bar />
              <Bar w="90%" />
            </div>
          </div>
        </>
      );
    case "detail":
      return (
        <div className="panel sk-card">
          <Bar w="40%" h={20} />
          <Bar w="60%" />
          <Bar />
          <Bar h={120} />
        </div>
      );
    case "limits":
      return (
        <div className="panel sk-card">
          <Bar w="35%" h={20} />
          <div className="figures">
            {[0, 1, 2].map((i) => (
              <div key={i} className="sk-card sk-card--flat">
                <Bar w="60%" h={24} />
                <Bar w="80%" />
              </div>
            ))}
          </div>
          {[0, 1, 2, 3].map((i) => (
            <Bar key={i} h={18} />
          ))}
        </div>
      );
    case "note":
      return (
        <div className="panel sk-card">
          <Bar w="45%" h={20} />
          <Bar w="30%" />
          <Bar />
          <Bar w="85%" />
          <Bar h={160} />
        </div>
      );
    case "briefing":
      return (
        <>
          {[0, 1].map((i) => (
            <div key={i} className="panel sk-card">
              <Bar w="30%" h={20} />
              <Bar />
              <Bar w="90%" />
              <Bar w="75%" />
            </div>
          ))}
        </>
      );
  }
}
