import { ArrowRight, Bug, ChatCircleText, CheckCircle, Database, FileText, GitBranch, GitPullRequest, Hammer, Robot, ShieldCheck, Ticket } from "@phosphor-icons/react";
import { useEffect, useRef, useState, type ElementType, type KeyboardEvent, type ReactNode } from "react";
import { cn } from "@/lib/utils";

// Everything in the windows below is an illustration with invented names and numbers. Each window says so.

type TabKey = "ask" | "investigate" | "build" | "agent";

const TABS: { key: TabKey; label: string; icon: typeof Robot; line: string; title: string; text: string }[] = [
  { key: "ask", label: "Ask", icon: ChatCircleText, line: "A question in plain words", title: "Answers that show where they came from", text: "Ask about your code and documents. Every claim carries a numbered citation that opens the file and line, and search works without a language model." },
  { key: "investigate", label: "Investigate", icon: Bug, line: "A bug report or a CI log", title: "Ranked suspects with the evidence", text: "Paste a bug report or a failing log. You get the likely causes in order, each with the code, commits and pull requests that point to it." },
  { key: "build", label: "Build a feature", icon: Hammer, line: "What you want built", title: "A plan, a code change and tests to review", text: "Describe a change. You get a plan, a diff, tests and pull request text, with checks that read it for mistakes. Nothing is applied or run for you." },
  { key: "agent", label: "Agent", icon: Robot, line: "Pull requests and CI runs", title: "Reviews drafted while you work", text: "An admin can turn on an agent that reads new pull requests and failed CI runs. Its drafts wait in an inbox, and only you decide what is posted." },
];

/** True once the element has scrolled into view (and stays true). Without IntersectionObserver it is simply true. */
export function useInView<T extends HTMLElement>(margin = "0px 0px -10% 0px") {
  const ref = useRef<T | null>(null);
  const [shown, setShown] = useState(() => typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const el = ref.current;
    if (shown || !el) return;
    const io = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) { setShown(true); io.disconnect(); } }, { rootMargin: margin });
    io.observe(el);
    return () => io.disconnect();
  }, [shown, margin]);
  return [ref, shown] as const;
}

/** One line of a drawn window: it rises into place a moment after the one before it. */
function Line({ i, children, className, as: Tag = "div" }: { i: number; children: ReactNode; className?: string; as?: ElementType }) {
  return <Tag className={cn("land-win-line", className)} style={{ ["--i" as string]: i }}>{children}</Tag>;
}

function Cite({ n }: { n: string }) {
  return <span className="caption-3 ml-1 inline-block rounded-md border border-l-line bg-l-sunk px-2 py-1 text-l-link">{n}</span>;
}

function AskWindow() {
  return (
    <div className="space-y-4">
      <Line i={0} className="ml-auto max-w-[85%] rounded-lg bg-brand px-3 py-2 body-6 text-white">Where is the discount applied to an order total?</Line>
      <Line i={2} className="max-w-[92%] rounded-lg border border-l-line bg-l-sunk px-3 py-3 body-6 text-l-text">
        The discount is applied in <code className="caption-3 rounded-md bg-l-card px-1">compute_total</code>, after the tax lines are added and before the total is rounded.
        <Cite n="S1" /><Cite n="S2" />
      </Line>
      <Line i={4}>
        <ul className="grid gap-2 sm:grid-cols-2">
          {[["S1", "orders/totals.py", "line 48"], ["S2", "tests/test_totals.py", "line 12"]].map(([n, f, l]) => (
            <li key={n} className="flex items-center gap-2 rounded-lg border border-l-line bg-l-card px-3 py-2 caption-5 text-l-muted"><FileText size={16} className="shrink-0 text-l-link" aria-hidden /><span className="min-w-0 flex-1 truncate text-l-text">{f}</span><span>{l}</span></li>))}
        </ul>
      </Line>
    </div>
  );
}

function InvestigateWindow() {
  const suspects = [["orders/totals.py", "Changed in the latest commit; its name is in the stack trace", 0.82], ["payments/client.py", "A timeout setting changed two weeks ago", 0.46], ["config/settings.py", "Edited in the same pull request", 0.21]] as const;
  return (
    <div className="space-y-4">
      <Line i={0} className="rounded-lg border border-l-line bg-l-sunk px-3 py-2 body-6 text-l-text">Checkout returns a server error after the last deploy.</Line>
      <ol className="space-y-3">
        {suspects.map(([file, why, v], i) => (
          <Line key={file} as="li" i={i + 1} className="list-none rounded-lg border border-l-line bg-l-card px-3 py-3">
            <div className="flex items-center justify-between gap-3"><span className="title-4 text-l-text"><span className="text-l-muted">{i + 1}. </span>{file}</span><span className="caption-4 text-l-muted">likelihood</span></div>
            <p className="caption-5 mt-1 text-l-muted">{why}</p>
            <span className="mt-2 block h-2 overflow-hidden rounded-full bg-l-sunk"><i className="land-meter block h-2 w-full rounded-full bg-brand" style={{ ["--v" as string]: v, ["--i" as string]: i }} /></span>
          </Line>))}
      </ol>
    </div>
  );
}

function BuildWindow() {
  const diff = [["", "def compute_total(items, discount=0):"], ["+", "    if not 0 <= discount <= 100:"], ["+", "        raise ValueError(\"discount must be 0 to 100\")"], ["−", "    return sum(i.price for i in items)"], ["+", "    return sum(i.price for i in items) * (100 - discount) / 100"]] as const;
  return (
    <div className="space-y-4">
      <Line i={0} className="rounded-lg border border-l-line bg-l-sunk px-3 py-2 body-6 text-l-text">Add a percentage discount to compute_total and reject values above 100.</Line>
      <Line i={1}>
        <ul className="space-y-2">
          {["Add a discount argument, default 0", "Reject values outside 0 to 100", "Add two tests for the new rule"].map((s) => (
            <li key={s} className="flex items-center gap-2 body-6 text-l-text"><CheckCircle size={16} className="shrink-0 text-l-link" aria-hidden />{s}</li>))}
        </ul>
      </Line>
      <Line i={2} className="overflow-x-auto rounded-lg border border-l-line bg-l-card py-2 font-mono caption-5">
        {diff.map(([m, t], i) => (
          <div key={i} className={cn("whitespace-pre px-3 py-0.5", m === "+" && "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300", m === "−" && "bg-red-500/10 text-red-700 dark:text-red-300", !m && "text-l-muted")}>{m || " "} {t}</div>))}
      </Line>
      <Line i={4} className="flex items-center gap-2 rounded-lg bg-emerald-500/10 px-3 py-2 caption-5 text-emerald-700 dark:text-emerald-300"><ShieldCheck size={16} aria-hidden />No errors found by reading it. It has not been run.</Line>
    </div>
  );
}

function AgentWindow() {
  const steps = [
    [GitPullRequest, "A pull request is opened on shop", "RepoLens hears about it from GitHub, or asks GitHub every minute."],
    [Robot, "Two reviewers read the changed files", "A developer and a security auditor read up to ten files."],
    [FileText, "A draft comment waits in the inbox", "Nothing has been posted. You can edit every word."],
    [CheckCircle, "You press Post", "Only then does a comment reach the pull request, and it is recorded in the audit log."],
  ] as const;
  return (
    <ol className="relative space-y-4 pl-2">
      <span aria-hidden className="absolute bottom-6 left-[1.1rem] top-6 w-0.5 bg-l-line" />
      {steps.map(([Icon, title, text], i) => (
        <Line key={title} as="li" i={i} className="relative flex list-none gap-3">
          <span className={cn("relative z-10 grid h-8 w-8 shrink-0 place-items-center rounded-lg border bg-l-card", i === 3 ? "border-brand text-brand" : "border-l-line text-l-link")}>
            {i === 2 && <span aria-hidden className="land-pulse absolute inset-0 rounded-lg border border-brand" />}<Icon size={16} aria-hidden /></span>
          <div><p className="title-4 text-l-text">{title}</p><p className="caption-5 mt-1 text-l-muted">{text}</p></div>
        </Line>))}
    </ol>
  );
}

const WINDOW: Record<TabKey, { title: string; body: ReactNode }> = {
  ask: { title: "Ask", body: <AskWindow /> },
  investigate: { title: "Investigations", body: <InvestigateWindow /> },
  build: { title: "Build a feature", body: <BuildWindow /> },
  agent: { title: "Agent inbox", body: <AgentWindow /> },
};

/** A tab for each main job, with a small drawn window that shows what the result looks like. */
export function ProductTour() {
  const [tab, setTab] = useState<TabKey>("ask");
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const cur = TABS.find((t) => t.key === tab) ?? TABS[0];
  const move = (e: KeyboardEvent, i: number) => {
    const next = e.key === "ArrowRight" || e.key === "ArrowDown" ? (i + 1) % TABS.length : e.key === "ArrowLeft" || e.key === "ArrowUp" ? (i + TABS.length - 1) % TABS.length : -1;
    if (next < 0) return;
    e.preventDefault();
    setTab(TABS[next].key);
    refs.current[TABS[next].key]?.focus();
  };
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,320px)_minmax(0,1fr)]">
      <div role="tablist" aria-label="What you can try" aria-orientation="vertical" className="flex gap-2 overflow-x-auto lg:flex-col lg:overflow-visible">
        {TABS.map(({ key, label, icon: Icon, line }, i) => (
          <button key={key} ref={(el) => { refs.current[key] = el; }} role="tab" id={`tour-tab-${key}`} aria-selected={tab === key} aria-controls="tour-panel" tabIndex={tab === key ? 0 : -1}
            onClick={() => setTab(key)} onKeyDown={(e) => move(e, i)}
            className={cn("flex min-w-44 shrink-0 items-center gap-3 rounded-2xl border px-4 py-3 text-left transition-colors duration-300 ease-land active:scale-[0.98] lg:min-w-0",
              tab === key ? "border-brand bg-l-card" : "border-l-line bg-l-sunk hover:bg-l-card")}>
            <span className={cn("grid h-10 w-10 shrink-0 place-items-center rounded-lg border border-l-line", tab === key ? "bg-brand text-white" : "bg-l-card text-l-link")}><Icon size={20} aria-hidden /></span>
            <span><span className="title-3 block text-l-text">{label}</span><span className="caption-5 block text-l-muted">{line}</span></span>
          </button>))}
      </div>
      <div role="tabpanel" id="tour-panel" aria-labelledby={`tour-tab-${tab}`} className="min-w-0">
        <div className="overflow-hidden rounded-2xl border border-l-line bg-l-card">
          <div className="flex items-center gap-2 border-b border-l-line bg-l-sunk px-4 py-3" aria-hidden>
            <span className="h-3 w-3 rounded-full bg-l-line" /><span className="h-3 w-3 rounded-full bg-l-line" /><span className="h-3 w-3 rounded-full bg-l-line" />
            <span className="caption-4 ml-3 text-l-muted">RepoLens AI · {WINDOW[tab].title}</span>
          </div>
          <div key={tab} className="min-h-[22rem] p-4 sm:p-6">{WINDOW[tab].body}</div>
        </div>
        <p className="caption-5 mt-3 text-l-muted">Illustration with invented names and numbers. {cur.text}</p>
      </div>
    </div>
  );
}

const SOURCES = [[GitBranch, "Repositories"], [FileText, "Documents"], [Ticket, "Tickets"]] as const;
const RESULTS = ["Answers", "Graph", "Investigations", "Agent"] as const;

/** What goes in, what happens to it, and what comes out. */
export function HowItFits() {
  const [ref, shown] = useInView<HTMLDivElement>("0px 0px -15% 0px");
  return (
    <div ref={ref} className={cn("land-flow grid items-center gap-6 md:grid-cols-[1fr_auto_minmax(0,1fr)_auto_1fr]", shown && "is-in")} aria-label="Where RepoLens fits">
      <ul className="space-y-3">
        {SOURCES.map(([Icon, name], i) => (
          <li key={name} className="land-step flex items-center gap-3 rounded-lg border border-l-line bg-l-card px-3 py-3" style={{ transitionDelay: `${i * 150}ms` }}><Icon size={20} className="text-l-link" aria-hidden /><span className="title-4 text-l-text">{name}</span></li>))}
      </ul>
      <Arrow />
      <div className="land-step rounded-2xl border border-brand bg-l-card p-4 text-center" style={{ transitionDelay: "450ms" }}>
        <Database size={24} className="mx-auto text-brand" aria-hidden />
        <p className="title-3 mt-2 text-l-text">One index on your server</p>
        <p className="caption-5 mt-1 text-l-muted">Keys and tokens are masked first.</p>
      </div>
      <Arrow />
      <ul className="grid gap-3 sm:grid-cols-2 md:grid-cols-1">
        {RESULTS.map((name, i) => (
          <li key={name} className="land-step flex items-center gap-3 rounded-lg border border-l-line bg-l-card px-3 py-3" style={{ transitionDelay: `${700 + i * 150}ms` }}><CheckCircle size={20} className="text-l-link" aria-hidden /><span className="title-4 text-l-text">{name}</span></li>))}
      </ul>
    </div>
  );
}

function Arrow() {
  return <span aria-hidden className="land-step grid place-items-center text-l-muted max-md:rotate-90"><ArrowRight size={24} /></span>;
}
