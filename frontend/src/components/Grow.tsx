import { useLayoutEffect, useRef, type ReactNode } from "react";

/** Gives what's inside a height that glides when the content changes, so the page below doesn't jump. */
export function Grow({ children, className }: { children: ReactNode; className?: string }) {
  const outer = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!outer.current || !inner.current) return;
    const box = outer.current;
    let timer = 0;
    const settle = () => box.classList.remove("grow--moving");
    const fit = new ResizeObserver(([entry]) => {
      const height = `${entry.borderBoxSize[0].blockSize}px`;
      if (box.style.height && box.style.height !== height) {
        // Clipped only while it moves, so shadows and focus rings are whole the rest of the time.
        box.classList.add("grow--moving");
        window.clearTimeout(timer);
        timer = window.setTimeout(settle, 560);
      }
      box.style.height = height;
    });
    fit.observe(inner.current);
    return () => {
      fit.disconnect();
      window.clearTimeout(timer);
    };
  }, []);

  return (
    <div ref={outer} className="grow">
      <div ref={inner} className={"grow__inner" + (className ? ` ${className}` : "")}>
        {children}
      </div>
    </div>
  );
}
