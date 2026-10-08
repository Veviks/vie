import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router";

import { ApiError } from "../api";
import { PageLoader } from "../components/Breath";
import { Chat } from "../components/onboarding/Chat";
import { DraftStep } from "../components/onboarding/DraftStep";
import { SetupStep } from "../components/onboarding/SetupStep";
import { onboardingApi, type Onboarding as State } from "../onboarding";
import { deferOnboarding } from "./Welcome";

/** Steps 2 to 4 of onboarding: the questionnaire chat, the manifesto draft, and the setup. */
export function Onboarding() {
  const navigate = useNavigate();
  const [state, setState] = useState<State | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    onboardingApi
      .get()
      .then(setState)
      .catch(() => setError("Couldn't load your answers. Try again."));
  }, []);
  useEffect(load, [load]);

  // A new step starts at the top (the chat scrolls itself to its latest message).
  const step = state?.step;
  useEffect(() => {
    if (step && step !== "chat") window.scrollTo({ top: 0 });
  }, [step]);

  /** Run a step; a 409 means this screen is out of date, so reload it. */
  const run = useCallback(
    async (action: () => Promise<State>) => {
      try {
        setState(await action());
        return true;
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) load();
        else throw err;
        return false;
      }
    },
    [load],
  );

  const goBack = () => {
    if (!state || (state.step === "chat" && state.question?.key === "name")) {
      navigate("/welcome");
      return;
    }
    void run(onboardingApi.back);
  };

  const later = () => {
    deferOnboarding();
    navigate("/", { replace: true });
  };

  if (!state) {
    return <main className="screen screen--onboarding">{error ? <p className="notice">{error}</p> : <PageLoader />}</main>;
  }

  const total = state.sections.length;
  const title = state.step === "setup" || state.step === "done" ? "Your setup" : state.sections[state.section];

  return (
    <main className="screen screen--onboarding">
      <header className="ob-header">
        <div className="ob-header__row">
          <button type="button" className="icon-button" aria-label="Back" onClick={goBack}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="m15 18-6-6 6-6" />
            </svg>
          </button>
          <div className="ob-header__text">
            <span className="ob-header__title">{title}</span>
            <span className="eyebrow">
              Step {state.section + 1} of {total}
            </span>
          </div>
          <button type="button" className="text-button" onClick={later}>
            Finish later
          </button>
        </div>
        <div className="ob-progress" role="progressbar" aria-valuemin={1} aria-valuemax={total} aria-valuenow={state.section + 1} aria-label="Onboarding progress">
          {state.sections.map((s, i) => (
            <span key={s} className={"ob-progress__step" + (i <= state.section ? " ob-progress__step--on" : "")} />
          ))}
        </div>
      </header>

      {state.step === "chat" && <Chat state={state} run={run} />}
      {state.step === "manifesto" && <DraftStep state={state} run={run} />}
      {(state.step === "setup" || state.step === "done") && <SetupStep state={state} run={run} />}
    </main>
  );
}
