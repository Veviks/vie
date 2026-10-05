import { VieIcon } from "./VieIcon";

/** Icon, "Vie" and the tagline, as on the Login board. */
export function Brand() {
  return (
    <div className="brand">
      <VieIcon size={76} />
      <h1 className="brand__name">Vie</h1>
      <p className="brand__tagline">
        A whole life,
        <br />
        and you on it.
      </p>
    </div>
  );
}
