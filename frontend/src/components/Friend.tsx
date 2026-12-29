import { useEffect, useId, useRef } from "react";

import { animate, AREA_NAMES, faceFor, pose, SPARK, type AreaKey, type Face } from "../friends";

type ArtProps = { area: AreaKey; level: number; face?: Face; asleep?: boolean; size: number; label?: string; shade?: boolean };

/** One friend, drawn. The parts that move carry data-part, so a frame loop can reach them. */
export function FriendArt({ area, level, face, asleep = false, size, label, shade = false }: ArtProps) {
  const id = useId();
  const at = pose(area, 1, { level, asleep });
  const f = face ?? faceFor(level, asleep);
  const happy = !asleep && !face && level >= 4;
  const fill = `url(#${id})`;
  return (
    <svg className="friend" width={size} height={size} viewBox="-84 -84 168 168" role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <defs>
        <radialGradient id={id} cx=".34" cy=".26" r=".85">
          <stop offset="0" style={{ stopColor: `var(--${area}-hi)` }} />
          <stop offset=".5" style={{ stopColor: `var(--${area}-mid)` }} />
          <stop offset="1" style={{ stopColor: `var(--${area}-lo)` }} />
        </radialGradient>
      </defs>
      {shade && <ellipse data-part="shade" className="friend__shade" cy="70" rx={at.shade} ry="6" />}
      {happy && <path className={"friend__spark" + (shade ? " friend__spark--light" : "")} d={SPARK} />}
      <g data-part="body">
        <Shape area={area} fill={fill} />
        <g data-part="look" transform={`translate(0 ${area === "body" ? 6 : 0})`}>
          <g className="friend__ink">
            <ellipse data-part="eye" cx="-17" cy="2" rx="6.5" ry={f.eye} />
            <ellipse data-part="eye" cx="17" cy="2" rx="6.5" ry={f.eye} />
          </g>
          <g data-part="glint" className="friend__glint" opacity={f.eye > 5 ? 1 : 0}>
            <circle cx="-15" cy="-1" r="2.4" />
            <circle cx="19" cy="-1" r="2.4" />
          </g>
          <g className="friend__cheek">
            <ellipse cx="-30" cy="14" rx="7" ry="4.5" />
            <ellipse cx="30" cy="14" rx="7" ry="4.5" />
          </g>
          {f.brow && <path className="friend__line friend__line--brow" d={f.brow} />}
          {f.joy && <path className="friend__line" d={f.joy} />}
          <path className={"friend__line" + (happy ? " friend__line--laugh" : "")} d={f.mouth} />
          {area === "mind" && (
            <g className="friend__line friend__line--glasses">
              <circle cx="-17" cy="2" r="14" />
              <circle cx="17" cy="2" r="14" />
              <path d="M-3 1H3" />
            </g>
          )}
        </g>
      </g>
    </svg>
  );
}

function Shape({ area, fill }: { area: AreaKey; fill: string }) {
  if (area === "money")
    return (
      <>
        <circle r="60" fill={fill} />
        <circle r="50" className="friend__rim" />
      </>
    );
  if (area === "body")
    return (
      <>
        <path d="M-44 -30C-40 -66 40 -70 48 -30C58 8 60 58 4 60C-54 62 -50 6 -44 -30Z" fill={fill} />
        <path className="friend__band" d="M-46 -26C-20 -36 20 -37 49 -26L51 -13C20 -24 -20 -23 -48 -12Z" />
        <path className="friend__band" d="M49 -20L66 -30L64 -14L70 -4L50 -14Z" />
      </>
    );
  if (area === "mind") return <path d="M-40 44C-74 44 -76 2 -46 -4C-48 -42 -6 -58 14 -36C38 -52 66 -28 54 -4C78 8 68 46 38 44Z" fill={fill} />;
  if (area === "love") return <path d="M0 60C-30 42 -66 14 -62 -20C-58 -52 -18 -58 0 -30C18 -58 58 -52 62 -20C66 14 30 42 0 60Z" fill={fill} />;
  if (area === "work")
    return <path d="M0 -50L15 -18L50 -13L25 12L31 47L0 31L-31 47L-25 12L-50 -13L-15 -18Z" fill={fill} stroke={fill} strokeWidth="22" strokeLinejoin="round" />;
  return <path d="M-48 -8L0 -50L48 -8V42C48 50 42 54 36 54H-36C-42 54 -48 50 -48 42Z" fill={fill} stroke={fill} strokeWidth="12" strokeLinejoin="round" />;
}

/** The moving parts of a drawn friend, found once and updated every frame. */
export function parts(root: ParentNode) {
  const one = (name: string) => root.querySelector(`[data-part="${name}"]`);
  const body = one("body");
  const look = one("look");
  const glint = one("glint");
  const shade = one("shade");
  const eyes = root.querySelectorAll('[data-part="eye"]');
  return (p: ReturnType<typeof pose>, fixedFace = false) => {
    body?.setAttribute("transform", p.body);
    look?.setAttribute("transform", p.look);
    shade?.setAttribute("rx", p.shade.toFixed(1));
    if (fixedFace) return;
    eyes.forEach((e) => e.setAttribute("ry", p.eye.toFixed(2)));
    glint?.setAttribute("opacity", p.awake ? "1" : "0");
  };
}

type Props = Omit<ArtProps, "shade" | "label"> & { named?: boolean; className?: string };

/** A friend that lives a little: it breathes, blinks and does its own thing when it's happy. */
export function Friend({ area, level, face, asleep = false, size, named = false, className }: Props) {
  const el = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!el.current) return;
    const put = parts(el.current);
    return animate(el.current, (t) => put(pose(area, t, { level, asleep }), Boolean(face)));
  }, [area, level, asleep, face]);
  return (
    <span ref={el} className={"friend-box" + (className ? ` ${className}` : "")}>
      <FriendArt area={area} level={level} face={face} asleep={asleep} size={size} label={named ? AREA_NAMES[area] : undefined} />
    </span>
  );
}
