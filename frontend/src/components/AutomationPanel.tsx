import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowSquareOut, FileMagnifyingGlass, GitPullRequest, Moon, PauseCircle, Robot, Sliders } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useConfirm, useToast } from "@/components/feedback";
import Modal from "@/components/Modal";
import { Badge, Button, Card, CardTitle, Empty, ErrorNote, Spinner, statusTone } from "@/components/ui";
import { api, type AutomationEvent, type AutomationOverview, type AutomationRule, type AutomationRun } from "@/lib/api";
import { timeAgo } from "@/lib/utils";

type Row = { key: string; name: string; rule: AutomationRule };
type EventKey = "ci_failure" | "pr_review" | "drift_draft" | "watch";
const PERSONA_NAMES: Record<string, string> = { developer: "Developer", "security-auditor": "Security auditor" };
const EVENT_LABEL: Record<EventKey, string> = { ci_failure: "CI failure", pr_review: "pull request review", drift_draft: "stale page", watch: "nightly watch" };
const WHAT: Record<EventKey, string> = { ci_failure: "Investigate failures of", pr_review: "Review pull requests of", drift_draft: "Draft updates for stale pages of", watch: "Watch" };

type Patch = Partial<Pick<AutomationRule, "enabled" | "daily_limit" | "all_branches" | "re_review" | "on_merge" | "watch_ci">>;
const OPTION_NAME = { enabled: "", daily_limit: "limit ", all_branches: "every branch ", re_review: "review new commits ", on_merge: "review when merged ", watch_ci: "check GitHub " };

/** One line of switches. A tick saves at once; only the daily limit, a number to type, has its own Save. */
function RuleRow({ row, event, saved, mergeKnown, ciKnown }: { row: Row; event: EventKey; saved: () => void; mergeKnown: boolean; ciKnown: boolean }) {
  const toast = useToast();
  const [limit, setLimit] = useState(String(row.rule.daily_limit));
  useEffect(() => setLimit(String(row.rule.daily_limit)), [row.rule.daily_limit]);
  const n = Number(limit);
  const valid = Number.isInteger(n) && n >= 1 && n <= 50;
  const save = useMutation({
    mutationFn: (p: Patch) => api<AutomationRule>(`/automations/rules/${row.key}`, { method: "PUT", json: {
      event, enabled: row.rule.enabled, daily_limit: row.rule.daily_limit, all_branches: row.rule.all_branches,
      re_review: !!row.rule.re_review, on_merge: !!row.rule.on_merge, watch_ci: !!row.rule.watch_ci, ...p } }),
    onSuccess: (_d, p) => {
      saved();
      const k = (Object.keys(p) as (keyof Patch)[])[0];
      toast(`${row.name}: ${OPTION_NAME[k]}${k === "daily_limit" ? `${p.daily_limit} a day` : p[k] ? "on" : "off"}`);
    },
  });
  // while a save is going on, show what was just ticked; if it fails, the saved state comes back
  const r = save.isPending && save.variables ? { ...row.rule, ...save.variables } : row.rule;
  const busy = save.isPending;
  const limitChanged = n !== row.rule.daily_limit;
  const branches = event === "ci_failure" || event === "pr_review";
  return (
    <li className="flex flex-wrap items-center gap-x-6 gap-y-2 py-3">
      <label className="flex min-w-48 flex-1 items-center gap-2 title-4"><input type="checkbox" disabled={busy} aria-label={`${WHAT[event]} ${row.name}`} checked={r.enabled} onChange={(e) => save.mutate({ enabled: e.target.checked })} />{row.name}</label>
      {event !== "watch" && (
        <span className="flex items-center gap-2 caption-5 text-muted">
          <label className="flex items-center gap-2">At most<input aria-label={`Daily limit for ${row.name} (${event})`} className="h-8 w-16 rounded-lg border border-line bg-white px-2 body-6 text-ink" inputMode="numeric" value={limit} onChange={(e) => setLimit(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && valid && limitChanged && !busy) save.mutate({ daily_limit: n }); }} />a day</label>
          {limitChanged && <Button size="sm" variant="outline" disabled={!valid || busy} onClick={() => save.mutate({ daily_limit: n })}>Save limit</Button>}
        </span>)}
      {branches && <label className="flex items-center gap-2 caption-5 text-muted"><input type="checkbox" disabled={busy} aria-label={`Every branch of ${row.name} (${event})`} checked={r.all_branches} onChange={(e) => save.mutate({ all_branches: e.target.checked })} />Every branch</label>}
      {event === "pr_review" && <label className="flex items-center gap-2 caption-5 text-muted" title="Review the pull request again each time a new commit is pushed, at most five times. RepoLens learns of new commits only from a GitHub webhook."><input type="checkbox" disabled={busy} aria-label={`Review again after new commits of ${row.name}`} checked={!!r.re_review} onChange={(e) => save.mutate({ re_review: e.target.checked })} />Review new commits too (needs a webhook)</label>}
      {event === "pr_review" && <label className="flex items-center gap-2 caption-5 text-muted" title="Review each pull request when it is merged. RepoLens asks GitHub, so no webhook is needed. Only merges after you turn this on are reviewed."><input type="checkbox" disabled={!mergeKnown || busy} aria-label={`Review merged pull requests of ${row.name}`} checked={!!r.on_merge} onChange={(e) => save.mutate({ on_merge: e.target.checked })} />Review when merged</label>}
      {event === "ci_failure" && <label className="flex items-center gap-2 caption-5 text-muted" title="RepoLens asks GitHub for failed runs, so no webhook is needed. Only runs that fail after you turn this on are investigated."><input type="checkbox" disabled={!ciKnown || busy} aria-label={`Check GitHub for failures of ${row.name}`} checked={!!r.watch_ci} onChange={(e) => save.mutate({ watch_ci: e.target.checked })} />Check GitHub for failures</label>}
      {save.error ? <div className="w-full"><ErrorNote error={save.error} /></div> : null}
    </li>
  );
}

function EventCard({ event, data, title, icon, children, saved, mergeKnown = false, ciKnown = false }: { event: EventKey; data: AutomationEvent; title: string; icon: typeof Robot; children: React.ReactNode; saved: () => void; mergeKnown?: boolean; ciKnown?: boolean }) {
  const rows: Row[] = [{ key: "all", name: "Every repository", rule: data.all }, ...data.repositories.map((r) => ({ key: r.id, name: r.name, rule: r }))];
  return (
    <Card aria-label={title}>
      <CardTitle icon={icon} right={<span className="caption-5 text-muted">{data.used_today} in the last day</span>}>{title}</CardTitle>
      <div className="space-y-4">
        <div className="body-6 text-muted">{children}</div>
        <ul className="divide-y divide-line">{rows.map((r) => <RuleRow key={`${event}-${r.key}`} row={r} event={event} saved={saved} mergeKnown={mergeKnown} ciKnown={ciKnown} />)}</ul>
        {!data.repositories.length && <Empty>No repository was added by a git address yet. Only those can have their own line; the line for every repository still applies to the ones you add.</Empty>}
      </div>
    </Card>
  );
}

/** Pause the agent, give it a daily token budget, and see what it has used. */
function ControlsCard({ o, saved }: { o: AutomationOverview; saved: () => void }) {
  const toast = useToast();
  const confirm = useConfirm();
  const c = o.controls;
  const [budget, setBudget] = useState(String(c.token_budget));
  useEffect(() => setBudget(String(c.token_budget)), [c.token_budget]);
  const n = Number(budget);
  const valid = Number.isInteger(n) && n >= 0 && n <= 100_000_000;
  const save = useMutation({
    mutationFn: (v: { paused: boolean; token_budget: number }) => api(`/automations/controls`, { method: "PUT", json: v }),
    onSuccess: (_d, v) => { saved(); toast(v.paused !== c.paused ? (v.paused ? "Agent paused" : "Agent resumed") : "Budget saved"); },
  });
  return (
    <Card aria-label="Controls">
      <CardTitle icon={Sliders} right={c.paused ? <Badge tone="amber">paused</Badge> : undefined}>Controls</CardTitle>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
          <Button size="sm" variant={c.paused ? "primary" : "outline"} disabled={save.isPending}
            onClick={async () => { if (c.paused || await confirm({ title: "Pause the agent?", message: "Nothing starts by itself until you resume it. Runs you start yourself still go ahead, and work that is already going on finishes.", confirmLabel: "Pause" })) save.mutate({ paused: !c.paused, token_budget: c.token_budget }); }}>
            <PauseCircle className="h-4 w-4" aria-hidden />{c.paused ? "Resume the agent" : "Pause the agent"}</Button>
          <label className="flex items-center gap-2 caption-5 text-muted">Daily token budget<input aria-label="Daily token budget" className="h-8 w-28 rounded-lg border border-line bg-white px-2 body-6 text-ink" inputMode="numeric" value={budget} onChange={(e) => setBudget(e.target.value)} />tokens (0 means no limit)</label>
          <Button size="sm" variant="outline" disabled={!valid || n === c.token_budget || save.isPending} onClick={() => save.mutate({ paused: c.paused, token_budget: n })}>Save budget</Button>
        </div>
        <p className="caption-5 text-muted">Used in the last day: <strong className="text-ink">{c.tokens_used.toLocaleString()}</strong> tokens{c.token_budget ? ` of ${c.token_budget.toLocaleString()}` : ""}. When the budget is used, nothing starts by itself until the next day. Failed runs in the last day: {c.failed_24h}.</p>
        {c.problems.length > 0 && <ul role="alert" className="space-y-1 rounded-lg bg-amber-50 p-3 caption-5 text-amber-800">{c.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        {save.error ? <ErrorNote error={save.error} /> : null}
      </div>
    </Card>
  );
}

const LOOKS = {
  merge: { on: (r: AutomationRule) => !!r.on_merge, what: "merged pull requests", name: "Review when merged" },
  ci: { on: (r: AutomationRule) => !!r.watch_ci, what: "failed CI runs", name: "Check GitHub for failures" },
};

/** Whether a check of GitHub that needs no webhook is working: this is where a problem shows. */
function GitHubCheck({ kind, data, check }: { kind: keyof typeof LOOKS; data: AutomationEvent; check?: AutomationOverview["merge_check"] }) {
  const look = LOOKS[kind];
  // a server from before this switch drops it without a word, so say so instead of letting a save look fine
  if (!check) return <p role="alert" className="rounded-lg bg-amber-50 p-3 caption-5 text-amber-800">"{look.name}" needs a newer server than the one running, so it cannot be turned on yet. Restart the backend (and apply the database migrations), then reload.</p>;
  if (![data.all, ...data.repositories].some((r) => r.enabled && look.on(r))) return null;
  if (!check.every_seconds) return <p role="alert" className="rounded-lg bg-amber-50 p-3 caption-5 text-amber-800">The check for {look.what} is turned off on this server (REPOLENS_MERGE_CHECK_SECONDS is 0).</p>;
  if (check.problems.length) return <ul role="alert" className="space-y-1 rounded-lg bg-amber-50 p-3 caption-5 text-amber-800">{check.problems.map((p) => <li key={p}>{p}</li>)}</ul>;
  return <p className="caption-5 text-muted">RepoLens asks GitHub for {look.what} every {Math.max(check.every_seconds, 30)} seconds. {check.at ? `Last checked ${timeAgo(check.at)}.` : "Not checked yet since the server started."}</p>;
}

function modelNote(ai: boolean, models: string[]) {
  return ai ? <Badge tone="green" title="The text of this report was written by an AI model">AI written{models.length ? ` · ${models.join(", ")}` : ""}</Badge> : <Badge tone="gray" title="No model wrote text for this: it is built from evidence by code">evidence only</Badge>;
}

const RETRY_LABEL = { try_again: "Try again", run_anyway: "Run anyway", review_again: "Review again", answer_again: "Answer again" } as const;

function RunItem({ r }: { r: AutomationRun }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const refresh = () => { qc.invalidateQueries({ queryKey: ["automations"] }); qc.invalidateQueries({ queryKey: ["agent-inbox"] }); };
  const retry = useMutation({ mutationFn: () => api(`/automations/runs/${r.id}/retry`, { method: "POST" }), onSuccess: () => { refresh(); toast("Started again"); } });
  const cancel = useMutation({ mutationFn: () => api(`/automations/runs/${r.id}/cancel`, { method: "POST" }), onSuccess: () => { refresh(); toast("Cancelled"); } });
  return (
    <li className="space-y-2 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="title-4">{r.title || "CI run"}</span>
        <span className="caption-5 text-muted">{EVENT_LABEL[r.event]} · {r.repo} · {timeAgo(r.created_at)}{r.tokens > 0 ? ` · ${r.tokens.toLocaleString()} tokens` : ""}</span>
        {r.status !== "started" && <Badge tone={statusTone(r.status === "skipped" || r.status === "cancelled" ? "unconfirmed" : r.status)}>{r.status}</Badge>}
        {r.link && <a className="inline-flex items-center gap-1 caption-5 text-brand hover:underline" href={r.link} target="_blank" rel="noopener noreferrer">{r.event === "pr_review" ? "Pull request" : "CI run"}<ArrowSquareOut className="h-3 w-3" aria-hidden /></a>}
      </div>
      <p className="caption-5 text-muted">{r.reason}</p>
      {r.investigations.map((i, n) => (
        <p key={i.id} className="flex flex-wrap items-center gap-2 caption-5"><Link className="text-brand hover:underline" to={`/investigations/${i.id}`}>Investigation {n + 1}</Link><span className="text-muted">{i.status}</span>{modelNote(i.ai, i.models)}</p>))}
      {r.reviews.map((v) => (
        <p key={v.persona} className="flex flex-wrap items-center gap-2 caption-5">
          {v.id ? <Link className="text-brand hover:underline" to={`/personas?run=${v.id}`}>{PERSONA_NAMES[v.persona] ?? v.persona} review</Link> : <span>{PERSONA_NAMES[v.persona] ?? v.persona} review</span>}
          <span className="text-muted">{v.status === "done" ? `${v.findings} finding${v.findings === 1 ? "" : "s"}${(v.attempts ?? 1) > 1 ? " (second try)" : ""}` : `${v.status}: ${v.summary}`}</span>{v.status === "done" && modelNote(v.ai, v.model ? [v.model] : [])}</p>))}
      {r.files.length > 0 && <p className="caption-5 text-muted">Read: {r.files.join(", ")}</p>}
      {!!r.skipped?.length && <p className="caption-5 text-muted">Not read: {r.skipped.map((s) => `${s.file} (${s.why})`).join(", ")}</p>}
      {r.trace.length > 0 && (
        <details className="caption-5">
          <summary className="cursor-pointer text-muted hover:text-ink">Why it ran, and what it did</summary>
          <ol className="mt-2 list-decimal space-y-1 pl-6 text-muted">{r.trace.map((t, i) => <li key={i}>{t.what}</li>)}</ol>
        </details>)}
      <div className="flex flex-wrap gap-2">
        {r.retry && <Button size="sm" variant="outline" disabled={retry.isPending} onClick={() => retry.mutate()}>{RETRY_LABEL[r.retry]}</Button>}
        {r.can_cancel && <Button size="sm" variant="danger-outline" disabled={cancel.isPending} onClick={async () => { if (await confirm({ title: "Cancel this run?", message: "Its work stops at the next step and what it drafted so far is dismissed. A model call that is already going on is not interrupted.", confirmLabel: "Cancel run" })) cancel.mutate(); }}>Cancel</Button>}
      </div>
      {retry.error ? <ErrorNote error={retry.error} /> : null}
      {cancel.error ? <ErrorNote error={cancel.error} /> : null}
    </li>
  );
}

export const useAutomations = () => useQuery({ queryKey: ["automations"], queryFn: () => api<AutomationOverview>("/automations"), refetchInterval: 15000 });

/** What the agent did lately, in a card over the page. */
export function RunsDialog({ runs, about, loading, onClose }: { runs: AutomationRun[]; about: string; loading: boolean; onClose: () => void }) {
  return (
    <Modal wide title="Recent runs" subtitle={`${about}, from the latest 30 runs`} onClose={onClose}>
      {loading ? <Spinner /> : !runs.length ? <Empty>Nothing has run yet.</Empty> : <ul className="divide-y divide-line">{runs.map((r) => <RunItem key={r.id} r={r} />)}</ul>}
    </Modal>
  );
}

export type AgentView = "pulls" | "ci" | "wiki" | "setup";

/** Admins: the switches for one thing the agent does, or its limits. One view at a time keeps the page short. */
export default function AutomationPanel({ view }: { view: AgentView }) {
  const qc = useQueryClient();
  const q = useAutomations();
  const o = q.data;
  const refresh = () => qc.invalidateQueries({ queryKey: ["automations"] });
  if (q.isLoading) return <Card><Spinner /></Card>;
  if (!o) return <Card><ErrorNote error={q.error} /></Card>;
  if (!o.events || !o.controls) return <Card><p role="alert" className="body-6 text-red-600">The server is older than this page and does not send the new data. Restart the backend (it applies the new migration on start), then reload.</p></Card>;
  return (
    <div className="space-y-4">
      {view === "setup" && <ControlsCard o={o} saved={refresh} />}
      {view === "ci" && (
        <EventCard event="ci_failure" data={o.events.ci_failure} title="Investigate CI failures" icon={Robot} saved={refresh} ciKnown={!!o.ci_check}>
          <p>A failed GitHub Actions run is investigated, one investigation for each failing test or error. "Check GitHub for failures" needs no webhook.</p>
          <GitHubCheck kind="ci" data={o.events.ci_failure} check={o.ci_check} />
        </EventCard>)}
      {view === "pulls" && (
        <EventCard event="pr_review" data={o.events.pr_review} title="Review pull requests" icon={GitPullRequest} saved={refresh} mergeKnown={!!o.merge_check}>
          <p>Two reviewers leave a draft in the Inbox, and nothing is posted unless you approve it. Needs a language model. Opened pull requests and new commits need a webhook; reviewing merged ones needs none.</p>
          <GitHubCheck kind="merge" data={o.events.pr_review} check={o.merge_check} />
        </EventCard>)}
      {view === "wiki" && (<>
        <EventCard event="drift_draft" data={o.events.drift_draft} title="Draft updates for stale pages" icon={FileMagnifyingGlass} saved={refresh}>
          <p>A page that describes changed code gets a drafted update. Nothing is written to it until you approve.</p>
        </EventCard>
        <EventCard event="watch" data={o.events.watch} title="Nightly watch" icon={Moon} saved={refresh}>
          <p>A list of pages out of date for more than 14 days, at most weekly for each repository (no model is used).</p>
        </EventCard>
      </>)}
    </div>
  );
}
