import { useQuery } from "@tanstack/react-query";
import { ChatCircleText, ClockCounterClockwise, FileMagnifyingGlass, GitMerge, GitPullRequest, Info, Lightning, Moon, PauseCircle, Sliders, Tray, UserCheck } from "@phosphor-icons/react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import AgentInbox from "@/components/AgentInbox";
import AutomationPanel, { RunsDialog, useAutomations, type AgentView } from "@/components/AutomationPanel";
import GitHubConnection from "@/components/GitHubConnection";
import Modal from "@/components/Modal";
import { Button, PageHeader } from "@/components/ui";
import { api, type AgentDraft, type AutomationOverview, type AutomationRun } from "@/lib/api";
import { cn } from "@/lib/utils";

type Flow = { icon: typeof Lightning; title: string; steps: readonly string[] };

const CI_FAILS: Flow = {
  icon: Lightning, title: "A CI run fails", steps: [
    "RepoLens hears that a workflow run failed from a signed GitHub message, or, with \"Check GitHub for failures\" on, by asking GitHub about every minute. A message that is not signed is ignored.",
    "It reads the end of up to three failed job logs and masks keys and tokens.",
    "It starts one investigation for each failing test or error, up to three for one run.",
    "The report waits in Investigations, marked automatic. For a pull request, a draft comment also waits in the Inbox.",
  ],
};
const PR_OPENED: Flow = {
  icon: GitPullRequest, title: "A pull request is opened", steps: [
    "GitHub sends a signed message that a pull request was opened, reopened or taken out of draft. This needs a webhook, and so does reviewing new commits.",
    "It reads the changed files as the pull request has them, up to ten, and the lines that changed.",
    "The Developer and the Security auditor each review them. A finding is kept only if it quotes real code. This needs a language model.",
    "The reviews are kept on the Agent personas page and wait in the Inbox as a draft comment. It is posted on the pull request only if an admin approves it.",
  ],
};
const PR_MERGED: Flow = {
  icon: GitMerge, title: "A pull request is merged", steps: [
    "With \"Review when merged\" on, RepoLens asks GitHub about every minute for merged pull requests. No webhook or public address is needed.",
    "Only pull requests merged after you turned it on are reviewed, and each one once.",
    "A review is made and waits in the Inbox as above, under the same daily limit, pause and token budget.",
  ],
};
const COMMAND: Flow = {
  icon: ChatCircleText, title: "Someone writes a command in a pull request", steps: [
    "An owner, a member or a collaborator writes /repolens review, or /repolens ask followed by a question, as the first line of a comment. Anyone else, and any bot, is ignored.",
    "It runs under the same switch, daily limit, pause and token budget as the review of a new pull request.",
    "A review is made as above. A question is answered from the repository's index, and only if a model is connected.",
    "The result waits in the Inbox as a draft. It is posted on the pull request only if an admin approves it.",
  ],
};
const STALE_PAGE: Flow = {
  icon: FileMagnifyingGlass, title: "A page goes stale", steps: [
    "After an index, a wiki page that describes code that changed has an open drift alert.",
    "RepoLens drafts an update for it, as an AI model or from a template if none is connected.",
    "The draft waits in the wiki proposals and the Inbox. Nothing is written to the page until you approve it.",
  ],
};
const NIGHTLY: Flow = {
  icon: Moon, title: "Every night", steps: [
    "A plain list, with no model, of pages that have described changed code for more than two weeks.",
    "At most one list a week for each repository, in the Inbox.",
  ],
};
const ALL_FLOWS = [CI_FAILS, PR_OPENED, PR_MERGED, COMMAND, STALE_PAGE, NIGHTLY];

type Tab = {
  id: "inbox" | AgentView;
  label: string;
  icon: typeof Lightning;
  /** The kinds of run this tab is about. It lights the tab when one of them is on and narrows "Recent runs". None: all. */
  events?: AutomationRun["event"][];
  flows: Flow[];
};

/** The parts of the page. Something new the agent does is one more line here, and its view in AutomationPanel. */
const TABS: Tab[] = [
  { id: "inbox", label: "Inbox", icon: Tray, flows: ALL_FLOWS },
  { id: "pulls", label: "Pull requests", icon: GitPullRequest, events: ["pr_review"], flows: [PR_OPENED, PR_MERGED, COMMAND] },
  { id: "ci", label: "CI failures", icon: Lightning, events: ["ci_failure"], flows: [CI_FAILS] },
  { id: "wiki", label: "Wiki pages", icon: FileMagnifyingGlass, events: ["drift_draft", "watch"], flows: [STALE_PAGE, NIGHTLY] },
  { id: "setup", label: "Limits and GitHub", icon: Sliders, flows: ALL_FLOWS },
];

function HowItWorks({ tab, onClose }: { tab: Tab; onClose: () => void }) {
  return (
    <Modal wide title="How it works" subtitle={tab.events ? tab.label : "Everything the agent does"} onClose={onClose}>
      <div aria-label="How the agent works" className="space-y-4">
        <div className={cn("grid gap-6", tab.flows.length > 1 && "md:grid-cols-2")}>
          {tab.flows.map(({ icon: Icon, title, steps }) => (
            <div key={title} className="space-y-2">
              <h3 className="flex items-center gap-2 title-4"><Icon className="h-5 w-5 text-brand" aria-hidden />{title}</h3>
              <ol className="list-decimal space-y-1 pl-6 caption-5 text-muted">{steps.map((s) => <li key={s}>{s}</li>)}</ol>
            </div>))}
        </div>
        <p className="flex items-start gap-2 rounded-lg bg-slate-50 p-3 caption-5 text-muted"><UserCheck className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />You decide. It only drafts: nothing reaches GitHub unless an admin posts a drafted comment from the Inbox, and nothing is merged. It runs as the admin who switches it on, with that person's access, and stops if they are no longer an admin. A daily limit and an optional token budget bound the model use, you can pause it or cancel a run, every run keeps the reasons it started, and every start is in the audit log.</p>
      </div>
    </Modal>
  );
}

const isOn = (o: AutomationOverview | undefined, tab: Tab) => !!tab.events?.some((e) => {
  const rules = o?.events?.[e as keyof AutomationOverview["events"]];
  return !!rules && (rules.all.enabled || rules.repositories.some((r) => r.enabled));
});

/** The agent that starts work by itself: what waits for you, one tab for each thing it does, and its limits. What
 *  explains it and what it did are behind two buttons, which follow the tab. */
export default function AgentPage() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.find((t) => t.id === params.get("tab")) ?? TABS[0];
  const [how, setHow] = useState(false);
  const runsOpen = params.get("runs") === "1"; // in the address, so the Dashboard can link to what failed
  const set = (change: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(change)) if (v === null) next.delete(k); else next.set(k, v);
    setParams(next, { replace: true });
  };
  const overview = useAutomations().data;
  // the same key and request as the Inbox, so the count on its tab costs nothing more
  const waiting = useQuery({ queryKey: ["agent-inbox", "open"], queryFn: () => api<{ drafts: AgentDraft[]; counts: Record<"open", number> }>("/automations/inbox?status=open"), refetchInterval: 15000 }).data?.counts?.open;
  const runs = (overview?.runs ?? []).filter((r) => !tab.events || tab.events.includes(r.event));
  const controls = overview?.controls;
  return (
    <div className="space-y-4">
      <PageHeader title="Agent" subtitle="Works by itself when something happens on GitHub. It only drafts: you decide."
        actions={<div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => setHow(true)}><Info className="h-4 w-4" aria-hidden />How it works</Button>
          <Button size="sm" variant="outline" onClick={() => set({ runs: "1" })}><ClockCounterClockwise className="h-4 w-4" aria-hidden />Recent runs{overview ? ` (${runs.length})` : ""}</Button>
        </div>} />

      {tab.id !== "setup" && controls && (controls.paused || controls.problems.length > 0) && (
        <div role="status" className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg bg-amber-50 p-3 caption-5 text-amber-800">
          {controls.paused && <span className="flex items-center gap-2 font-medium"><PauseCircle className="h-4 w-4" aria-hidden />The agent is paused: nothing starts by itself.</span>}
          {controls.problems.map((p) => <span key={p}>{p}</span>)}
          <button type="button" className="ml-auto text-brand hover:underline" onClick={() => set({ tab: "setup" })}>Open limits</button>
        </div>)}

      <div role="tablist" aria-label="Agent sections" className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-line">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab.id === t.id} onClick={() => set({ tab: t.id === "inbox" ? null : t.id })}
            className={cn("-mb-px flex shrink-0 items-center gap-2 border-b-2 px-4 py-3 body-6", tab.id === t.id ? "border-brand font-medium text-brand" : "border-transparent text-muted hover:text-ink")}>
            <t.icon className="h-4 w-4" aria-hidden />{t.label}
            {t.id === "inbox" && !!waiting && <span className="rounded-full bg-indigo-50 px-2 caption-4 text-brand">{waiting}</span>}
            {isOn(overview, t) && <span title="On for at least one repository"><span className="block h-2 w-2 rounded-full bg-emerald-500" aria-hidden /><span className="sr-only"> on</span></span>}
          </button>))}
      </div>

      <div role="tabpanel" aria-label={`${tab.label} tab`} className="space-y-4">
        {tab.id === "inbox" ? <AgentInbox /> : <AutomationPanel view={tab.id} />}
        {tab.id === "setup" && <GitHubConnection />}
      </div>

      {how && <HowItWorks tab={tab} onClose={() => setHow(false)} />}
      {runsOpen && <RunsDialog runs={runs} about={tab.events ? tab.label : "Everything the agent did"} loading={!overview} onClose={() => set({ runs: null })} />}
    </div>
  );
}
