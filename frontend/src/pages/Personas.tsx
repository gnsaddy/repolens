import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowClockwise, ClockCounterClockwise, WarningCircle, Copy, Info, Lock, PencilSimple, ShareNetwork as Share2, Sparkle as Sparkles, Trash as Trash2 } from "@phosphor-icons/react";
import { useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useConfirm, useToast } from "@/components/feedback";
import Modal from "@/components/Modal";
import PersonaHistory, { FailedReviews, groupReviews, onlyFailed, stillFailed } from "@/components/PersonaHistory";
import Tabs from "@/components/Tabs";
import TryAgain from "@/components/TryAgain";
import { Badge, Button, Card, CardTitle, Empty, ErrorNote, Label, PageHeader, Panel, Spinner, Textarea } from "@/components/ui";
import { api, type Persona, type PersonaDesign, type PersonaOverview, type PersonaRunView, type PersonaRunShort, type Repo } from "@/lib/api";
import { canWrite, useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import Markdown from "./wiki/Markdown";

const TONE: Record<string, "red" | "amber" | "blue" | "gray"> = { high: "red", medium: "amber", low: "blue", info: "gray" };
const tokens = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));
/** The agent writes its requests this way. It reads the pull request's own files, which this page cannot send. */
const FROM_PULL_REQUEST = /^Review pull request #\d+: [^\n]*\n\nChanged files: /;
/** A few words under each name; the full description shows for the one chosen. */
const IN_SHORT: Record<string, string> = { "security-auditor": "Ways it could be attacked", "test-engineer": "What has no test", architect: "How it is put together", developer: "Bugs and edge cases", "dependency-reviewer": "Supply chain risk", "docs-reviewer": "Docs against the code" };

/** A named specialist (security auditor, test engineer) reads the code that matches your request and reports findings.
 *  A finding is shown only if it quotes code that is really in the file. */
export default function PersonasPage() {
  const { user } = useAuth();
  const write = canWrite(user);
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [personaKey, setPersonaKey] = useState("");
  const [repoId, setRepoId] = useState("");
  const [request, setRequest] = useState("");
  const [mode, setMode] = useState<"review" | "design">("review");
  const [sp, setSp] = useSearchParams();
  const linked = sp.get("run"); // a link such as /personas?run=ID opens that review
  const view = linked || sp.get("tab") === "reviews" ? "reviews" : sp.get("tab") === "failed" ? "failed" : "new";
  const [openId, setOpenId] = useState<string | null>(linked);
  const [how, setHow] = useState(false);
  const go = (to: "new" | "reviews" | "failed") => setSp(to === "new" ? {} : { tab: to }, { replace: true });
  const [reusedId, setReusedId] = useState<string | null>(null);
  const personas = useQuery({ queryKey: ["personas"], queryFn: () => api<{ personas: Persona[] }>("/personas") });
  const repos = useQuery({ queryKey: ["repos"], queryFn: () => api<Repo[]>("/repositories") });
  const list = useQuery({ queryKey: ["persona-runs"], queryFn: () => api<{ runs: PersonaRunShort[] }>("/personas/runs") });
  const runs = list.data?.runs ?? [];
  const groups = groupReviews(runs);
  const count = groups.filter((g) => !onlyFailed(g)).length; // what the list shows before anything folded is opened
  // with nothing chosen, show the newest result that finished, so the right side is never a blank
  const newest = groups.flatMap((g) => g.results).find((x) => x.run.status !== "failed")?.run.id ?? null;
  const failures = stillFailed(runs);
  const reading = openId ?? (view === "reviews" ? newest : view === "failed" ? (failures[0]?.id ?? null) : null);
  const one = useQuery({ queryKey: ["persona-run", reading], enabled: !!reading, queryFn: () => api<PersonaRunView>(`/personas/runs/${reading}`), retry: false });
  const all = personas.data?.personas ?? [];
  const persona = all.find((p) => p.key === personaKey) ?? all[0];
  const ready = (repos.data ?? []).filter((r) => r.source !== "docs" && r.status === "ready");
  const repo = repoId || ready[0]?.id || "";
  const canDesign = !!persona?.modes?.includes("design") && !!persona.overview;
  const design = canDesign && mode === "design";
  const asked = design && request.trim().length < 5 ? "Describe the design of this repository" : request;  // a blank box means the whole repository
  const make = useMutation({
    mutationFn: (fresh: boolean) => api<PersonaRunView>("/personas/runs", { method: "POST", json: { repo_id: repo, persona: persona?.key, request: asked, fresh, mode: design ? "design" : "review" } }),
    onSuccess: (d) => {
      setOpenId(d.id); setReusedId(d.reused ? d.id : null); go("reviews");
      qc.setQueryData(["persona-run", d.id], d); qc.invalidateQueries({ queryKey: ["persona-runs"] });
      toast(d.reused ? "Same as your earlier review, no tokens used" : "Review ready");
    },
    onError: () => qc.invalidateQueries({ queryKey: ["persona-runs"] }),
  });
  const share = useMutation({
    mutationFn: (v: { id: string; shared: boolean }) => api<PersonaRunView>(`/personas/runs/${v.id}`, { method: "PATCH", json: { shared: v.shared } }),
    onSuccess: (d) => { qc.setQueryData(["persona-run", d.id], d); qc.invalidateQueries({ queryKey: ["persona-runs"] }); toast(d.shared ? "Shared with the workspace" : "Now private to you"); },
  });
  // the same words and settings as the failed review, so nothing is typed twice
  const retry = useMutation({
    mutationFn: (v: { run: PersonaRunView; mode: string }) => api<PersonaRunView>("/personas/runs", { method: "POST", json: { repo_id: v.run.repo_id, persona: v.run.persona, request: v.run.request, fresh: true, mode: v.mode } }),
    onSuccess: (x) => { setOpenId(x.id); go("reviews"); setReusedId(null); qc.invalidateQueries({ queryKey: ["persona-runs"] }); qc.setQueryData(["persona-run", x.id], x); toast("Review ready"); },
    onError: () => qc.invalidateQueries({ queryKey: ["persona-runs"] }),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/personas/runs/${id}`, { method: "DELETE" }),
    onSuccess: () => { setOpenId(null); qc.invalidateQueries({ queryKey: ["persona-runs"] }); toast("Review deleted"); },
  });
  const ask = async (x: { id: string; title: string }) => { if (await confirm({ title: "Delete this review?", message: x.title || "Untitled", confirmLabel: "Delete", danger: true })) remove.mutate(x.id); };
  const d = one.data;
  return (
    <div className="space-y-4">
      <PageHeader title="Agent personas" subtitle="Ask a specialist to read your code and report what it finds. Nothing is run."
        actions={<Button size="sm" variant="outline" onClick={() => setHow(true)}><Info className="h-4 w-4" aria-hidden />How it works</Button>} />
      <Tabs label="Persona sections" value={view} onChange={(to) => { setOpenId(null); retry.reset(); go(to); }}
        items={[{ key: "new", label: "New review", icon: PencilSimple }, { key: "reviews", label: count ? `Reviews (${count})` : "Reviews", icon: ClockCounterClockwise },
          ...(failures.length || view === "failed" ? [{ key: "failed" as const, label: failures.length ? `Failed (${failures.length})` : "Failed", icon: WarningCircle }] : [])]} />

      {view === "new" ? (
        <Card aria-label="New review" className="max-w-3xl">
          {!write ? <p className="body-6 text-muted">Members can run reviews. You can read reviews others shared with the workspace.</p> : (
            <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); make.mutate(false); }}>
              <fieldset aria-label="Persona" className="space-y-2">
                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {all.map((p) => (
                    <label key={p.key} className={cn("block cursor-pointer rounded-lg border p-3 body-6", persona?.key === p.key ? "border-brand bg-brand/5" : "border-line hover:border-brand")}>
                      <input type="radio" name="persona" className="mr-2" checked={persona?.key === p.key} onChange={() => setPersonaKey(p.key)} />
                      <span className="font-medium">{p.name}</span>{IN_SHORT[p.key] && <span className="mt-0.5 block caption-5 text-muted">{IN_SHORT[p.key]}</span>}
                    </label>))}
                </div>
                {persona && <p className="rounded-lg bg-slate-50 p-3 caption-5 text-muted">{persona.summary}</p>}
              </fieldset>
              {canDesign && (
                <fieldset className="flex gap-2 body-6" aria-label={`What the ${persona.name.toLowerCase()} does`}>
                  {([["review", "Review (findings)"], ["design", persona.overview?.label ?? "Overview"]] as const).map(([k, label]) => (
                    <label key={k} className={`flex-1 cursor-pointer rounded-lg border p-2 ${mode === k ? "border-brand bg-brand/5" : "border-line"}`}>
                      <input type="radio" name="mode" className="mr-2" checked={mode === k} onChange={() => setMode(k)} />{label}</label>))}
                </fieldset>)}
              <Label>Repository
                <select aria-label="Repository" value={repo} onChange={(e) => setRepoId(e.target.value)} className="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2 body-6 text-ink">
                  {ready.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></Label>
              <Label>{design ? "What should it describe? (optional)" : "What should it look at?"}
                <Textarea aria-label={design ? "What should it describe?" : "What should it look at?"} rows={3} maxLength={2000} value={request} onChange={(e) => setRequest(e.target.value)} placeholder={design ? persona?.overview?.placeholder : persona?.placeholder} /></Label>
              <ErrorNote error={make.error} />
              <div className="flex flex-wrap items-center gap-3">
                <Button type="submit" disabled={make.isPending || !repo || !persona || (!design && request.trim().length < 5)}><Sparkles className="h-4 w-4" />{make.isPending ? (design ? "Writing…" : "Reviewing…") : design ? (persona?.overview?.action ?? "Write it") : `Ask the ${persona?.name.toLowerCase() ?? "specialist"}`}</Button>
                <span className="caption-5 text-muted">One model call, which spends tokens.{design ? "" : " Use names from the code."}</span>
              </div>
            </form>)}
        </Card>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-5">
          <div className="lg:col-span-2">
            {list.isLoading ? <Spinner /> : view === "failed" ? <FailedReviews runs={failures} openId={reading} onOpen={(id) => { setOpenId(id); retry.reset(); }} onDelete={ask} mayDelete={(x) => x.mine || user?.role === "admin"} /> : <PersonaHistory runs={runs} openId={reading} onOpen={(id) => { setOpenId(id); retry.reset(); }} onDelete={ask} mayDelete={(x) => x.mine || user?.role === "admin"} userMayBeAuthor />}
          </div>
          <div className="space-y-4 lg:col-span-3">
            {!reading ? (runs.length ? <Empty>Choose a review to read it.</Empty> : <Empty>Ask a specialist in New review.</Empty>) : one.isLoading ? <Spinner /> : !d ? <ErrorNote error={one.error} /> : (
              <Review d={d} titles={all.find((p) => p.key === d.persona)?.overview ?? undefined} reused={d.id === reusedId} admin={user?.role === "admin"} write={write} again={make.isPending ? undefined : () => make.mutate(true)}
                onShare={(shared) => share.mutate({ id: d.id, shared })} onDelete={() => ask(d)}
                failure={<Retry d={d} overview={all.find((p) => p.key === d.persona)?.overview?.label} write={write} admin={user?.role === "admin"} run={(m) => retry.mutate({ run: d, mode: m })} busy={retry.isPending} error={retry.error} />} />)}
          </div>
        </div>)}

      {how && (
        <Modal wide title="How it works" subtitle="Agent personas" onClose={() => setHow(false)}>
          <div className="space-y-3 body-6">
            <ul className="list-disc space-y-1 pl-5 caption-5 text-muted">
              <li>A specialist reads the code that matches your request. If nothing matches, it reads the repository's main files. It says which files it saw whole.</li>
              <li>Each finding quotes the code it is about. One whose quote is not in the file is dropped, and the review says how many.</li>
              <li>It reads the indexed commit and runs nothing. A finding is a lead to check, and no findings does not mean there is nothing to find.</li>
              <li>A review uses the language model once and needs one to be connected. It is private to you until you share it.</li>
            </ul>
            <dl className="grid gap-3 sm:grid-cols-2">{all.map((p) => <div key={p.key}><dt className="font-medium">{p.name}</dt><dd className="caption-5 text-muted">{p.summary}</dd></div>)}</dl>
          </div>
        </Modal>)}
    </div>
  );
}

/** How to ask a failed review again. An older failed run did not record its kind, so the reader says which. */
function Retry({ d, overview, write, admin, run, busy, error }: { d: PersonaRunView; overview?: string; write: boolean; admin: boolean; run: (mode: string) => void; busy: boolean; error: unknown }) {
  if (FROM_PULL_REQUEST.test(d.request)) return (
    <p className="mt-3 body-6">The agent made this review from a pull request's own files, so it is tried again from the agent.{" "}
      {admin ? <Link className="text-brand hover:underline" to="/agent?tab=pulls&runs=1">Open its recent runs</Link> : "An admin can do that."}</p>);
  const asked = d.notes?.mode;
  const kinds = asked ? [[asked, "Try again"]] : overview ? [["review", "Try again as a review"], ["design", `Try again as: ${overview}`]] : [["review", "Try again"]];
  return (
    <TryAgain request={d.request} error={error}>
      {write && (<>
        {!asked && overview && <p className="caption-5 text-muted">This older run did not record which of the two was asked for.</p>}
        <div className="flex flex-wrap items-center gap-3">
          {kinds.map(([mode, label], i) => <Button key={mode} size="sm" variant={i ? "outline" : undefined} disabled={busy} onClick={() => run(mode)}><ArrowClockwise className="h-4 w-4" aria-hidden />{busy ? "Trying again…" : label}</Button>)}
          <span className="caption-5 text-muted">Uses the model again and spends tokens.</span>
        </div>
      </>)}
    </TryAgain>
  );
}

function Review({ d, titles, reused, admin, write, again, onShare, onDelete, failure }: { d: PersonaRunView; titles?: PersonaOverview; reused: boolean; admin: boolean; write: boolean; again?: () => void; onShare: (shared: boolean) => void; onDelete: () => void; failure?: ReactNode }) {
  const toast = useToast();
  const copy = (text: string) => navigator.clipboard?.writeText(text).then(() => toast("Copied"), () => toast("Could not copy"));
  const t = d.tokens;
  return (
    <>
      <Card aria-label="Review summary">
        <CardTitle right={<span className="flex items-center gap-2">
          {d.mine && <Button size="sm" variant="outline" onClick={() => onShare(!d.shared)}>{d.shared ? <><Lock className="h-4 w-4" />Make private</> : <><Share2 className="h-4 w-4" />Share with workspace</>}</Button>}
          {(d.mine || admin) && <Button size="sm" variant="outline" aria-label="Delete review" onClick={onDelete}><Trash2 className="h-4 w-4" />Delete</Button>}</span>}>{d.persona_name}</CardTitle>
        <p className="mb-2 title-4">{d.title || "Review"}</p>
        {reused && (
          <p role="status" className="mb-2 rounded-lg bg-blue-50 p-2 caption-5 text-blue-800">This is your earlier review for the same request on the same code, so no tokens were used.
            {write && again && <Button size="sm" variant="outline" className="ml-2" onClick={again}>Ask again anyway</Button>}</p>)}
        <div className="mb-2 flex flex-wrap items-center gap-2 caption-5 text-muted">
          {d.status === "failed" && <Badge tone="red">failed</Badge>}
          <span className="inline-flex items-center gap-1">{d.shared ? <Share2 className="h-3 w-3" /> : <Lock className="h-3 w-3" />}{d.shared ? `shared by ${d.mine ? "you" : d.author_name}` : "private to you"}</span>
          <span>{d.repo}</span>
          <details>
            <summary className="cursor-pointer hover:text-ink">Details</summary>
            <p className="mt-1">Read at {d.base_sha.slice(0, 8)} · {d.model || "no model"} · <span aria-label="Tokens used">{tokens(t.input_tokens)} in, {tokens(t.output_tokens)} out, {t.calls} call{t.calls === 1 ? "" : "s"}{t.cost ? `, about $${t.cost.toFixed(4)}` : ""}</span></p>
          </details>
        </div>
        {d.status === "failed" ? (<>
          <p role="alert" className="rounded-lg bg-red-50 p-3 body-6 text-red-700">{d.error}</p>
          <p className="mt-2 caption-5 text-muted">This try produced no review. A busy or limited model usually works later.</p>
          {failure}
        </>) : <p className="body-6">{d.summary}</p>}
      </Card>
      {d.status === "done" && (<>
        {!!d.notes.standing_files?.length && (
          <p role="note" className="rounded-lg bg-blue-50 p-2 caption-5 text-blue-800">This kind of review always reads the repository's {d.persona === "docs-reviewer" ? "documentation" : "dependency and build files"}, whatever you ask about: {d.notes.standing_files.join(", ")}.</p>)}
        {!!d.notes.main_files?.length && d.notes.mode !== "design" && (
          <p role="note" className="rounded-lg bg-blue-50 p-2 caption-5 text-blue-800">Nothing in your request matched particular code, so it read the repository's main files: {d.notes.main_files.join(", ")}.</p>)}
        {d.notes.mode === "design" && d.notes.design ? <Design design={d.notes.design} titles={titles} copy={copy} /> : (
        <Card aria-label="Findings">
          <CardTitle>Findings ({d.findings.length})</CardTitle>
          {!d.findings.length ? <p className="body-6 text-muted">Nothing was found in the code it saw. That does not mean there is nothing to find.</p> : (
            <ul className="divide-y divide-line">{d.findings.map((f, i) => (
              <li key={i} className="py-3 body-6 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center gap-2"><Badge tone={TONE[f.severity] ?? "gray"}>{f.severity}</Badge><span className="font-medium">{f.title}</span>
                  <code className="caption-5 text-muted">{f.file}:{f.line}</code></div>
                <pre className="mt-2 overflow-auto rounded-md bg-slate-50 p-2 caption-5">{f.evidence}</pre>
                {f.explanation && <p className="mt-2">{f.explanation}</p>}
                {f.suggestion && <p className="mt-1 text-muted">{f.suggestion}</p>}
                {f.code && (<div className="mt-2">
                  <div className="flex items-center justify-between caption-5 text-muted"><span>Suggested code{f.code_ok === false ? " (does not parse, check it)" : ""}</span>
                    <Button size="sm" variant="ghost" aria-label={`Copy code for ${f.title}`} onClick={() => copy(f.code)}><Copy className="h-4 w-4" /></Button></div>
                  <pre className="overflow-auto rounded-md bg-slate-50 p-2 caption-5">{f.code}</pre></div>)}
              </li>))}</ul>)}
        </Card>)}
        {d.notes.dependencies && (
          <Card aria-label="Dependencies">
            <details><summary className="cursor-pointer body-4">What it was told about other repositories</summary><div className="mt-3">
            {!d.notes.dependencies.facts.length && !d.notes.dependencies.hidden ? <p className="body-6 text-muted">No other repository was found to use, or be used by, the code it read.</p> : (
              <ul className="space-y-2 body-6">{d.notes.dependencies.facts.map((f, i) => (
                <li key={i}><code>{f.path}</code> {f.direction === "used_by" ? "is used by" : "depends on"} <strong>{f.repo}</strong>
                  <span className="block caption-5 text-muted"><code>{f.from}</code> → <code>{f.to}</code>{f.evidence && ` — ${f.evidence}`}</span></li>))}</ul>)}
            {d.notes.dependencies.hidden > 0 && <p className="mt-2 caption-5 text-muted">{d.notes.dependencies.hidden} more link{d.notes.dependencies.hidden === 1 ? "" : "s"} involve repositories you cannot access; they are not described.</p>}
            </div></details>
          </Card>)}
        <Card aria-label="Coverage">
          <details><summary className="cursor-pointer body-4">What it saw ({d.notes.coverage.length} file{d.notes.coverage.length === 1 ? "" : "s"}{d.notes.dropped > 0 ? `, ${d.notes.dropped} left out` : ""})</summary><div className="mt-3">
          <ul className="space-y-0.5 caption-5">{d.notes.coverage.map((c) => <li key={c.file}><code>{c.file}</code> <span className="text-muted">{c.whole ? "whole file" : c.outline ? "its first lines and what it declares" : "only the parts around the match"}</span></li>)}</ul>
          {d.notes.dropped > 0 && <p className="mt-2 caption-5 text-muted">{d.notes.mode === "design" ? `${d.notes.dropped} part${d.notes.dropped === 1 ? " was" : "s were"} left out because ${d.notes.dropped === 1 ? "it named" : "they named"} no file that was shown, or ${d.notes.dropped === 1 ? "was" : "were"} not a plain diagram.` : `${d.notes.dropped} finding${d.notes.dropped === 1 ? " was" : "s were"} dropped because ${d.notes.dropped === 1 ? "it quoted" : "they quoted"} code that is not in the file, or a file that was not shown.`}</p>}
          <p className="mt-2 caption-5 text-muted">{d.notes.limit}</p>
          </div></details>
        </Card>
      </>)}
    </>
  );
}

/** The architect's design overview: the high-level and low-level design as text, the components and flows with the files
 *  they come from, and a Mermaid diagram as text to paste into any Mermaid viewer. */
function Design({ design, titles, copy }: { design: PersonaDesign; titles?: PersonaOverview; copy: (text: string) => void }) {
  const first = titles?.first ?? "High level design", second = titles?.second ?? "Low level design";
  return (
    <>
      <Card aria-label={first}><CardTitle>{first}</CardTitle><Markdown text={design.hld} onOpen={() => {}} />
        {!!design.components.length && (
          <ul className="mt-3 space-y-2 body-6" aria-label="Components">{design.components.map((c) => (
            <li key={c.name} className="rounded-lg bg-slate-50 p-3"><span className="font-medium">{c.name}</span>{c.responsibility && <span className="text-muted"> — {c.responsibility}</span>}
              <div className="mt-1 flex flex-wrap gap-1">{c.files.map((f) => <code key={f} className="caption-5 text-muted">{f}</code>)}</div></li>))}</ul>)}
      </Card>
      {design.diagram && (
        <Card aria-label="Diagram">
          <CardTitle right={<Button size="sm" variant="ghost" aria-label="Copy the diagram" onClick={() => copy(design.diagram)}><Copy className="h-4 w-4" /></Button>}>Diagram (Mermaid)</CardTitle>
          <pre className="overflow-auto rounded-md bg-slate-50 p-2 caption-5">{design.diagram}</pre>
          <p className="mt-1 caption-5 text-muted">Paste it into a Mermaid viewer (mermaid.live, or a Markdown file on GitHub) to see it drawn.</p>
        </Card>)}
      <Card aria-label={second}><CardTitle>{second}</CardTitle><Markdown text={design.lld} onOpen={() => {}} />
        {!!design.flows.length && (
          <div className="mt-3 space-y-2 body-6" aria-label="Flows">{design.flows.map((f) => (
            <Panel key={f.name}><div className="font-medium">{f.name}</div>
              <ol className="ml-4 list-decimal">{f.steps.map((st, i) => <li key={i}>{st}</li>)}</ol>
              <div className="mt-1 flex flex-wrap gap-1">{f.files.map((x) => <code key={x} className="caption-5 text-muted">{x}</code>)}</div></Panel>))}</div>)}
      </Card>
      {!!design.not_covered.length && (
        <Card aria-label="Not covered"><CardTitle>What it could not tell</CardTitle>
          <ul className="list-disc space-y-0.5 pl-4 body-6">{design.not_covered.map((n, i) => <li key={i}>{n}</li>)}</ul></Card>)}
    </>
  );
}
