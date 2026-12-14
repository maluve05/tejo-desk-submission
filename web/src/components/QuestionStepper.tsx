import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useT } from "../i18n/LanguageContext";
import { ArrowLeftIcon, ArrowRightIcon } from "./Icons";

// Follow a sample question through four steps. Quiet on purpose: the map is the page's showpiece (F30).
// Everything here is labelled sample (F35). With no animation it still reads top to bottom (F34).
const STEPS = 4;

function SampleTag() {
  const t = useT();
  return <span className="sample-tag">{t("land.sample")}</span>;
}

function Card({ n, active, title, children }: { n: number; active: boolean; title: string; children: ReactNode }) {
  const t = useT();
  return (
    <li
      className={`step-card${active ? " is-active" : ""}`}
      aria-current={active ? "step" : undefined}
      id={`step-${n}`}
    >
      <div className="step-card__head">
        <span className="step-card__num" aria-hidden="true">
          {n}
        </span>
        <h3>
          <span className="visually-hidden">{t("land.stepper.step", { n, total: STEPS })}: </span>
          {title}
        </h3>
        <SampleTag />
      </div>
      <div className="step-card__body">{children}</div>
    </li>
  );
}

export function QuestionStepper() {
  const t = useT();
  const [step, setStep] = useState(1);
  const listRef = useRef<HTMLOListElement>(null);
  const moved = useRef(false);

  // On phones the cards stack: bring the active one into view after a move (not on first load).
  useEffect(() => {
    if (!moved.current) return;
    if (!window.matchMedia?.("(max-width: 860px)").matches) return;
    const el = listRef.current?.querySelector<HTMLElement>(`#step-${step}`);
    el?.scrollIntoView({ block: "nearest" }); // no smooth scroll: the stepper stays quiet (decision 2)
  }, [step]);

  function goTo(n: number) {
    moved.current = true;
    setStep(Math.min(STEPS, Math.max(1, n)));
  }

  function onKeyDown(e: KeyboardEvent<HTMLElement>) {
    const target = e.target as HTMLElement;
    if (target.closest("input, textarea")) return;
    if (e.key === "ArrowRight") {
      e.preventDefault();
      goTo(step + 1);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      goTo(step - 1);
    } else if (e.key === "Home") {
      e.preventDefault();
      goTo(1);
    } else if (e.key === "End") {
      e.preventDefault();
      goTo(STEPS);
    }
  }

  const titles = [t("land.s1.title"), t("land.s2.title"), t("land.s3.title"), t("land.s4.title")];

  return (
    <section className="stepper" aria-labelledby="stepper-title" onKeyDown={onKeyDown} data-step={step}>
      <div className="stepper__head">
        <h2 id="stepper-title">{t("land.stepper.title")}</h2>
        <p>{t("land.stepper.intro")}</p>
      </div>

      <div className="stepper__rail" role="group" aria-label={t("land.stepper.rail")}>
        <span className="stepper__track" aria-hidden="true">
          <span className="stepper__fill" />
        </span>
        {titles.map((title, i) => (
          <button
            key={i}
            type="button"
            className="stepper__dot"
            aria-current={step === i + 1 ? "step" : undefined}
            aria-controls={`step-${i + 1}`}
            onClick={() => goTo(i + 1)}
          >
            <span className="stepper__dot-num" aria-hidden="true">
              {i + 1}
            </span>
            <span className="stepper__dot-label">{title}</span>
          </button>
        ))}
      </div>

      <ol className="stepper__cards" ref={listRef}>
        <Card n={1} active={step === 1} title={titles[0]}>
          <p className="step-card__who">{t("land.s1.who")}</p>
          <p className="bubble bubble--client">{t("land.s1.text")}</p>
        </Card>
        <Card n={2} active={step === 2} title={titles[1]}>
          <p className="step-card__who">{t("land.s2.who")}</p>
          <p className="bubble bubble--bot">{t("land.s2.text")}</p>
          <div className="sources">
            <span className="source">
              <span className="source__kind">Equibles</span>
              <span>{t("land.s2.src1")}</span>
            </span>
            <span className="source">
              <span className="source__kind">{t("src.pack")}</span>
              <span>{t("land.s2.src2")}</span>
            </span>
          </div>
        </Card>
        <Card n={3} active={step === 3} title={titles[2]}>
          <p className="step-card__who">{t("land.s3.who")}</p>
          <ul className="checks">
            <li className="check check--ok">{t("land.s3.ok1")}</li>
            <li className="check check--ok">{t("land.s3.ok2")}</li>
            <li className="check check--ok">{t("land.s3.ok3")}</li>
            <li className="check check--flag">{t("land.s3.flag")}</li>
          </ul>
        </Card>
        <Card n={4} active={step === 4} title={titles[3]}>
          <p className="step-card__who">{t("land.s4.who")}</p>
          <p className="bubble bubble--adviser">{t("land.s4.text")}</p>
          <p className="step-card__done">{t("land.s4.sent")}</p>
        </Card>
      </ol>

      <div className="stepper__controls">
        <button type="button" className="btn btn--secondary" onClick={() => goTo(step - 1)} disabled={step === 1}>
          <ArrowLeftIcon />
          {t("land.stepper.back")}
        </button>
        <span className="caption" aria-live="polite">
          {t("land.stepper.step", { n: step, total: STEPS })}
        </span>
        {step < STEPS ? (
          <button type="button" className="btn btn--primary" onClick={() => goTo(step + 1)}>
            {t("land.stepper.next")}
            <ArrowRightIcon />
          </button>
        ) : (
          <button type="button" className="btn btn--primary" onClick={() => goTo(1)}>
            {t("land.stepper.restart")}
          </button>
        )}
      </div>
    </section>
  );
}
