import { useEffect, useRef, type CSSProperties } from "react";

import { AREA_NAMES, animate, pose, still } from "../friends";
import type { Crew } from "../life";
import { FriendArt, parts } from "./Friend";

type Props = { crew: Crew[]; picked: Crew["area"] | null; asleep: boolean; onPick: (area: Crew["area"] | null) => void };

const SEATS = [
  [-62, -56],
  [62, -60],
  [64, 54],
  [-60, 60],
];
const CHEER_SECONDS = 6;

const grown = SEATS.map(() => 0); // how full each friend looks; kept, so they don't start over on every visit

/** Where friend `i` sits: around the bubble, in the middle when picked, out at the edge when another one is. */
function seat(i: number, picked: number): [number, number, number] {
  const [x, y] = SEATS[i];
  return picked < 0 ? [x, y, 0.64] : picked === i ? [0, -30, 0.98] : [x * 2.05, y * 1.9, 0.42];
}

const place = ([x, y, scale]: [number, number, number]) => `translate3d(${x}px, ${y}px, 0) scale(${scale})`;

/** The living bubble on Home: a soft ball that takes on the colors of what's going well, with the four friends in it. */
export function Bubble({ crew, picked, asleep, onPick }: Props) {
  const root = useRef<HTMLDivElement>(null);
  const ball = useRef<HTMLDivElement>(null);
  const live = useRef({ crew, picked, asleep });
  live.current = { crew, picked, asleep };

  useEffect(() => {
    const el = root.current;
    if (!el || !ball.current) return;
    const orb = theOrb(ball.current);
    el.classList.toggle("living--plain", !orb);
    const calm = still();
    const lively = SEATS.map(() => 0);
    let last = 0;
    const moves = new Map<string, ReturnType<typeof parts>>();
    const full: number[] = calm ? SEATS.map(() => 1) : grown;
    const was: (number | undefined)[] = [];
    const cheerUntil: number[] = [0, 0, 0, 0];

    const frame = (t: number) => {
      const now = live.current;
      const dt = Math.min(0.07, Math.max(0, t - last)); // the same speed on every screen, and no leap after a pause
      last = t;
      const pick = now.crew.findIndex((c) => c.area === now.picked);
      now.crew.forEach((c, i) => {
        const size = Math.max(0, Math.min(1, c.percent / 100));
        const before = was[i];
        if (before !== undefined && size > before) cheerUntil[i] = t + CHEER_SECONDS;
        was[i] = size;
        full[i] = calm ? size : full[i] + (size - full[i]) * ease(3, dt);
        const up = pick === i || cheerUntil[i] > t ? 1 : 0;
        lively[i] = calm ? up : lively[i] + (up - lively[i]) * ease(5, dt);
        let put = moves.get(c.area);
        if (!put) {
          const spot = el.querySelector(`[data-spot="${c.area}"]`);
          if (!spot) return;
          moves.set(c.area, (put = parts(spot)));
        }
        put(pose(c.area, t, { level: c.level, size: full[i], lively: lively[i], asleep: now.asleep }));
      });
      orb?.(t, full.map((n, i) => (pick < 0 ? 0.15 + 0.85 * n : i === pick ? 1.6 : 0.06)));
    };
    const stop = animate(el, frame);
    if (!calm) return stop;
    // With Reduce Motion nothing moves by itself, but a change still has to show.
    const again = new MutationObserver(() => frame(1));
    again.observe(el, { attributes: true, attributeFilter: ["data-state"] });
    return () => {
      again.disconnect();
      stop();
    };
  }, []);

  const at = crew.findIndex((c) => c.area === picked);
  const chosen = crew.find((c) => c.area === picked);
  return (
    <div className="living" ref={root} data-state={`${picked}-${asleep}-${crew.map((c) => `${c.percent}.${c.level}`).join("-")}`}>
      <div className="living__plain" aria-hidden="true" />
      <div ref={ball} aria-hidden="true" />
      {/* CSS carries the friends around and lets them float, so it stays smooth on a phone that's busy or saving battery. */}
      {crew.map((c, i) => (
        <button
          key={c.area}
          type="button"
          data-spot={c.area}
          className="living__friend"
          style={{ transform: place(seat(i, at)), "--i": i } as CSSProperties}
          aria-label={`${AREA_NAMES[c.area]}: ${c.value} ${c.label}`}
          aria-pressed={c.area === picked}
          onClick={() => onPick(c.area === picked ? null : c.area)}
        >
          <span className="living__float">
            <FriendArt area={c.area} level={c.level} asleep={asleep} size={168} shade />
          </span>
        </button>
      ))}
      {chosen && (
        <button key={chosen.area} type="button" className="living__value" aria-label="Back to everyone" onClick={() => onPick(null)}>
          <strong>{chosen.value}</strong>
          <span>{chosen.label}</span>
        </button>
      )}
    </div>
  );
}

/** The four numbers under the bubble. Tapping one is the same as tapping the friend. */
export function CrewChips({ crew, picked, onPick }: Omit<Props, "asleep">) {
  return (
    <div className="crew-chips">
      {crew.map((c) => (
        <button
          key={c.area}
          type="button"
          aria-pressed={c.area === picked}
          className={"crew-chip" + (c.area === picked ? " crew-chip--on" : "")}
          style={{ "--mine": `var(--${c.area}-orb)`, "--bar": `var(--${c.area}-bar)` } as CSSProperties}
          onClick={() => onPick(c.area === picked ? null : c.area)}
        >
          <span className={"crew-chip__value" + (c.empty ? " crew-chip__value--empty" : "")}>{c.value}</span>
          <span className="crew-chip__name">{AREA_NAMES[c.area]}</span>
          <span className="crew-chip__bar" aria-hidden="true">
            <span style={{ width: `${Math.max(0, Math.min(100, c.percent))}%` }} />
          </span>
        </button>
      ))}
    </div>
  );
}

const VERTEX = "attribute vec2 p;varying vec2 v;void main(){v=p;gl_Position=vec4(p,0.,1.);}";
// A slowly swirling glass ball. A-D are the friends' colors, w how much of each.
const FRAGMENT = `precision highp float;varying vec2 v;uniform float t;uniform vec4 w;uniform float dark;uniform vec3 A;uniform vec3 B;uniform vec3 C;uniform vec3 D;
void main(){
  float r=length(v),a=atan(v.y,v.x);
  float R=.7+.014*sin(3.*a+t*.6)+.006*sin(5.*a-t*.7)+.014*sin(2.*a+t*.45);
  float q=r/R,z=sqrt(max(0.,1.-q*q));
  vec2 p=v/R*(1.15-.35*z);
  for(int i=1;i<5;i++){float f=float(i);p.x+=.3/f*sin(f*1.7*p.y+t*.26+f*1.3);p.y+=.3/f*cos(f*1.6*p.x-t*.22+f*2.1);}
  vec4 k=vec4(.5+.5*sin(p.x*2.3+p.y),.5+.5*sin(p.y*2.6-p.x*.8+2.),.5+.5*sin(-p.x*2.2+p.y*1.4+4.),.5+.5*sin(p.x*1.3-p.y*2.4+5.4));
  k=pow(k,vec4(2.2))*(w*1.5+.12);
  vec3 c=(A*k.x+B*k.y+C*k.z+D*k.w)/(k.x+k.y+k.z+k.w+.001);
  c=mix(c,vec3(1.),.38);
  vec3 n=normalize(vec3(v/R,z+.05)),l=normalize(vec3(-.62,.95,.62));
  c=mix(c,vec3(1.,.985,.98),.42*smoothstep(.2,1.,z));
  c*=.985+.045*max(0.,dot(n,l));
  c+=vec3(1.,.93,.97)*pow(1.-z,3.)*.55;
  c+=pow(max(0.,dot(reflect(-l,n),vec3(0.,0.,1.))),30.)*.45;
  float m=smoothstep(1.008,.992,q);
  float g=exp(-max(0.,q-1.)*7.)*(.3+.05*dark)*smoothstep(1.,.86,r);
  vec3 gc=normalize(A*w.x+B*w.y+C*w.z+D*w.w+.02)*1.6;
  float al=max(m,g);
  gl_FragColor=vec4(mix(min(gc,1.)*g,min(c,1.)*(1.-.1*dark),m),al);
}`;

type Orb = (t: number, weights: number[]) => void;
let made: { canvas: HTMLCanvasElement; paint: Orb } | null = null;

/** The ball is set up once and moves back in whenever Home opens, so returning to Home doesn't stutter. */
function theOrb(host: HTMLElement): Orb | null {
  if (!made) {
    const canvas = document.createElement("canvas");
    canvas.className = "living__orb";
    canvas.width = canvas.height = 640; // soft enough to need no more, and half the work for a phone
    const paint = makeOrb(canvas);
    if (!paint) return null;
    made = { canvas, paint };
    // The phone can take the graphics away in the background: show the plain ball, and set up again next time.
    canvas.addEventListener("webglcontextlost", () => {
      made = null;
      canvas.closest(".living")?.classList.add("living--plain");
      canvas.remove();
    });
  }
  host.replaceChildren(made.canvas);
  return made.paint;
}

/** Paints the ball. Null when the device can't, and a plain gradient shows instead. */
function makeOrb(canvas: HTMLCanvasElement): ((t: number, weights: number[]) => void) | null {
  const gl = canvas.getContext("webgl", { premultipliedAlpha: true });
  const program = gl?.createProgram();
  if (!gl || !program) return null;
  for (const [kind, source] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, FRAGMENT],
  ] as const) {
    const shader = gl.createShader(kind);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, "p");
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  const at = (name: string) => gl.getUniformLocation(program, name);
  const [time, mix, dark] = [at("t"), at("w"), at("dark")];
  const colors = (["money", "body", "mind", "love"] as const).map((area, i) => [at("ABCD"[i]), `--${area}-orb`] as const);

  let seen = "";
  let weights: number[] | null = null;
  let last = 0;
  const calm = still();
  return (t, want) => {
    weights = weights && !calm ? weights.map((x, i) => x + (want[i] - x) * ease(3.2, Math.min(0.07, t - last))) : want;
    last = t;
    const html = document.documentElement;
    const look = `${html.dataset.palette}/${html.dataset.look}`;
    if (look !== seen) {
      seen = look;
      const style = getComputedStyle(html);
      for (const [place, name] of colors) gl.uniform3fv(place, rgb(style.getPropertyValue(name).trim()));
      gl.uniform1f(dark, style.colorScheme.includes("dark") ? 1 : 0);
    }
    gl.uniform1f(time, t % 10_000);
    gl.uniform4fv(mix, weights);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
}

/** How far to go this frame toward a goal, whatever the screen's speed. */
const ease = (rate: number, dt: number) => 1 - Math.exp(-rate * dt);

const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
