import { useRef, useState, type KeyboardEvent } from "react";
import { cn } from "@/lib/utils";

/** A real screen from the app. `crop` is the part to show, in pixels of the full picture: left, top, right, bottom. */
type Shot = { key: string; label: string; file: string; size: [number, number]; crop: [number, number, number, number]; alt: string; note: string };

// These were taken from the running app on a throwaway database with invented repositories (orders-api, shipping-service, web-shop and
// user-service), never from a real workspace. The sidebar and the floating Ask button are cropped away so the screen itself is the subject.
const SHOTS: Shot[] = [
  { key: "ask", label: "Ask", file: "ask.png", size: [2250, 1290], crop: [360, 0, 2250, 1180],
    alt: "The Ask chat: a question about which routes the orders API has, answered with passages and numbered sources",
    note: "No language model was connected here, so the answer is the best passages, labelled as extracted and not written." },
  { key: "investigation", label: "Investigation", file: "investigation.png", size: [2040, 1290], crop: [360, 0, 1470, 900],
    alt: "An investigation: the likely root cause as a file and line, the commit that changed it, a confidence score and the checked citations",
    note: "The likely cause with its file, line and commit. It stays unconfirmed until a person confirms it." },
  { key: "graph", label: "Graph", file: "graph.png", size: [2040, 1290], crop: [360, 0, 2040, 1180],
    alt: "The Graph page: three repositories, with dashed lines showing which function or file of one uses another",
    note: "Three repositories, with dashed lines where one uses another. You can save a set as a system." },
  { key: "risk", label: "Change Risk", file: "change-risk.png", size: [2040, 1290], crop: [360, 0, 2040, 1170],
    alt: "Change Risk: a score for one commit, with the signals that explain it and the tests to run",
    note: "A score for one commit, and the evidence for each signal behind it." },
  { key: "personas", label: "Agent personas", file: "personas.png", size: [2040, 1290], crop: [360, 0, 1600, 1030],
    alt: "Agent personas: six specialists to choose from, such as a security auditor, test engineer and architect",
    note: "Choose a specialist and say what to look at. The model reads the code and reports findings." },
];

/** Shows only the cropped part of a picture, at the width of its box. */
function Cropped({ shot }: { shot: Shot }) {
  const [x0, y0, x1, y1] = shot.crop;
  const w = x1 - x0;
  return (
    <div className="relative w-full overflow-hidden bg-l-sunk" style={{ aspectRatio: `${w} / ${y1 - y0}` }}>
      <img src={`/screens/${shot.file}`} alt={shot.alt} loading="lazy" decoding="async" width={shot.size[0]} height={shot.size[1]}
        className="absolute left-0 top-0 block h-auto max-w-none select-none" style={{ width: `${(shot.size[0] / w) * 100}%`, marginLeft: `${(-x0 / w) * 100}%`, marginTop: `${(-y0 / w) * 100}%` }} />
    </div>
  );
}

/** Real screens of the app, one tab for each, in a browser style frame. */
export function RealScreens() {
  const [key, setKey] = useState(SHOTS[0].key);
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const i = Math.max(0, SHOTS.findIndex((s) => s.key === key));
  const cur = SHOTS[i];
  const move = (e: KeyboardEvent, n: number) => {
    const next = e.key === "ArrowRight" || e.key === "ArrowDown" ? (n + 1) % SHOTS.length : e.key === "ArrowLeft" || e.key === "ArrowUp" ? (n + SHOTS.length - 1) % SHOTS.length : -1;
    if (next < 0) return;
    e.preventDefault();
    setKey(SHOTS[next].key);
    refs.current[SHOTS[next].key]?.focus();
  };
  return (
    <div>
      <div role="tablist" aria-label="Choose a screen" className="mb-6 flex flex-wrap justify-center gap-2">
        {SHOTS.map((s, n) => (
          <button key={s.key} ref={(el) => { refs.current[s.key] = el; }} role="tab" id={`screen-tab-${s.key}`} aria-selected={key === s.key} aria-controls="screen-panel" tabIndex={key === s.key ? 0 : -1}
            onClick={() => setKey(s.key)} onKeyDown={(e) => move(e, n)}
            className={cn("button-sm rounded-lg border px-3 py-2 transition-colors duration-300 ease-land active:scale-[0.98]", key === s.key ? "border-brand bg-brand text-white" : "border-l-line bg-l-sunk text-l-text hover:bg-l-card")}>{s.label}</button>))}
      </div>
      <div role="tabpanel" id="screen-panel" aria-labelledby={`screen-tab-${cur.key}`} className="mx-auto max-w-[1000px]">
        <div className="overflow-hidden rounded-2xl border border-l-line bg-l-card">
          <div className="flex items-center gap-2 border-b border-l-line bg-l-sunk px-4 py-3" aria-hidden>
            <span className="h-3 w-3 rounded-full bg-l-line" /><span className="h-3 w-3 rounded-full bg-l-line" /><span className="h-3 w-3 rounded-full bg-l-line" />
            <span className="caption-4 ml-3 text-l-muted">RepoLens AI · {cur.label}</span>
          </div>
          <Cropped key={cur.key} shot={cur} />
        </div>
        <p className="caption-5 mt-3 text-center text-l-muted">{cur.note} A real screen from the app, using invented repositories.</p>
      </div>
    </div>
  );
}
