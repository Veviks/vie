import { useAuth } from "../auth";

/** On Home in a demo: what's real here, what isn't, and the way out. */
export function DemoNote() {
  const { signOut } = useAuth();
  return (
    <aside className="demo-note" aria-label="About this demo">
      <p>This is Maya's Vie. She's made up, and Vie's replies are samples. Change anything: only you see it, and it's gone within a day.</p>
      <button type="button" className="button button--small button--outline" onClick={() => void signOut()}>
        Leave
      </button>
    </aside>
  );
}
