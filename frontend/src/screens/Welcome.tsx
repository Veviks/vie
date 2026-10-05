import { useState } from "react";
import { useNavigate } from "react-router";

import { useMe } from "../auth";
import { VieIcon } from "../components/VieIcon";

const DEFER_KEY = "vie.onboardingDeferred";
const topics = ["You", "Money", "Body", "Food", "Mind and love", "Manifesto", "Connect"];

export function onboardingDeferred(): boolean {
  try {
    return sessionStorage.getItem(DEFER_KEY) === "1";
  } catch {
    return false;
  }
}

/** Onboarding step 1. The questionnaire itself arrives in milestone 10. */
export function Welcome() {
  const me = useMe();
  const navigate = useNavigate();
  const [soon, setSoon] = useState(false);

  const skip = () => {
    try {
      sessionStorage.setItem(DEFER_KEY, "1");
    } catch {
      // Without storage the user is asked again next visit, which is fine.
    }
    navigate("/", { replace: true });
  };

  return (
    <main className="screen screen--welcome">
      <div className="wordmark">
        <VieIcon size={48} />
        <span>Vie</span>
      </div>
      <div className="welcome__intro">
        <h1 className="title">Hi, {me.name.split(" ")[0]}</h1>
        <p className="manifesto-line manifesto-line--md">Let's build an app that knows you.</p>
        <p className="body-text body-text--lg">
          I'll ask you about your money, your body, your mind and the people you love. It takes about 10 minutes, and you can stop anytime and pick up later.
        </p>
      </div>
      <div className="welcome__topics">
        <span className="eyebrow">What we'll cover</span>
        <div className="chips">
          {topics.map((t) => (
            <span key={t} className="chip">
              {t}
            </span>
          ))}
        </div>
      </div>
      <div className="privacy-note">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="5" y="11" width="14" height="10" rx="2" />
          <path d="M8 11V7a4 4 0 0 1 8 0v4" />
        </svg>
        <span>Your answers are only used to build your app. Skip anything you'd rather not share.</span>
      </div>
      <div className="welcome__actions">
        {soon && <p className="notice" role="status">The questionnaire is coming soon. You can use the app in the meantime.</p>}
        <button className="button button--primary" onClick={() => (soon ? skip() : setSoon(true))}>
          {soon ? "Go to the app for now" : "Let's start"}
        </button>
      </div>
    </main>
  );
}
