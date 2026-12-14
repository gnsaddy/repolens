import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowClockwise, CaretDown as ChevronDown, CheckCircle, ClockCounterClockwise, Copy, Lock, PencilSimple, ShareNetwork as Share2, Sparkle as Sparkles, Trash as Trash2, WarningCircle } from "@phosphor-icons/react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useConfirm, useToast } from "@/components/feedback";
import Tabs from "@/components/Tabs";
import TryAgain from "@/components/TryAgain";
import { Badge, Button, Card, CardTitle, Empty, ErrorNote, Label, PageHeader, Spinner, Textarea } from "@/components/ui";
import { api, type FeatureDraft, type FeatureDraftView, type Repo } from "@/lib/api";
import { canWrite, useAuth } from "@/lib/auth";
import { cn, timeAgo } from "@/lib/utils";
import Markdown from "./wiki/Markdown";

const LEVEL: Record<string, "red" | "amber" | "gray"> = { error: "red", warn: "amber", info: "gray" };
const RELATED_MAX = 4;
const tokens = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));
const YOU_GET = [
  ["A plan", "What will change, in plain words."],
  ["Code and tests", "A diff you can copy into your own branch."],
  ["Checks", "Problems found by reading it, and what depends on it."],
  ["Pull request text", "A title and description, ready to paste."],
] as const;

/** Ask the model to draft a feature in one repository. The result is text to review: a spec, what depends on the files
 *  that change, a change that was read but not run, tests, a pull request text and the tokens it cost. */
export default function FeaturesPage() {
  const { user } = useAuth();
  const write = canWrite(user);
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [repoId, setRepoId] = useState("");
  const [request, setRequest] = useState("");
  const [related, setRelated] = useState<string[]>([]);  // other repositories whose code is shown to the model, read only
  const [sp, setSp] = useSearchParams();
  const view = sp.get("tab") === "drafts" ? "drafts" : sp.get("tab") === "failed" ? "failed" : "new";
  const go = (to: "new" | "drafts" | "failed") => setSp(to === "new" ? {} : { tab: to }, { replace: true });
  const [openId, setOpenId] = useState<string | null>(null);
  const [reusedId, setReusedId] = useState<string | null>(null);  // the page was opened by reusing this draft
  const repos = useQuery({ queryKey: ["repos"], queryFn: () => api<Repo[]>("/repositories") });
  const list = useQuery({ queryKey: ["features"], queryFn: () => api<{ drafts: FeatureDraft[] }>("/features") });
  const ready = (repos.data ?? []).filter((r) => r.source !== "docs" && r.status === "ready");
  const repo = repoId || ready[0]?.id || "";
  const others = ready.filter((r) => r.id !== repo);
  const chosen = related.filter((id) => others.some((o) => o.id === id));
  const drafts = list.data?.drafts ?? [];
  const made = drafts.filter((x) => x.status !== "failed");
  const failures = drafts.filter((x) => x.status === "failed");
  const listed = view === "failed" ? failures : made;
  const madeSince = (x: FeatureDraft) => made.some((m) => m.repo_id === x.repo_id && m.title === x.title && Date.parse(m.created_at) > Date.parse(x.created_at));
  // with nothing chosen, show the newest one in the list
  const reading = openId ?? (view === "new" ? null : (listed[0]?.id ?? null));
  const one = useQuery({ queryKey: ["feature", reading], enabled: !!reading, queryFn: () => api<FeatureDraftView>(`/features/${reading}`), retry: false });
  const make = useMutation({
    mutationFn: (fresh: boolean) => api<FeatureDraftView>("/features", { method: "POST", json: { repo_id: repo, request, fresh, related_repo_ids: chosen } }),
    onSuccess: (d) => { setOpenId(d.id); go("drafts"); setReusedId(d.reused ? d.id : null); qc.invalidateQueries({ queryKey: ["features"] }); qc.setQueryData(["feature", d.id], d); toast(d.reused ? "Same as your earlier draft, no tokens used" : "Draft ready"); },
    onError: () => qc.invalidateQueries({ queryKey: ["features"] }),
  });
  // the same words and settings as the failed draft, so nothing is typed twice
  const retry = useMutation({
    mutationFn: (x: FeatureDraftView) => api<FeatureDraftView>("/features", { method: "POST", json: { repo_id: x.repo_id, request: x.request, fresh: true, related_repo_ids: x.related.map((r) => r.id) } }),
    onSuccess: (x) => { setOpenId(x.id); go("drafts"); setReusedId(null); qc.invalidateQueries({ queryKey: ["features"] }); qc.setQueryData(["feature", x.id], x); toast("Draft ready"); },
    onError: () => qc.invalidateQueries({ queryKey: ["features"] }),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/features/${id}`, { method: "DELETE" }),
    onSuccess: () => { setOpenId(null); qc.invalidateQueries({ queryKey: ["features"] }); toast("Draft deleted"); },
  });
  const share = useMutation({
    mutationFn: (v: { id: string; shared: boolean }) => api<FeatureDraftView>(`/features/${v.id}`, { method: "PATCH", json: { shared: v.shared } }),
    onSuccess: (d) => { qc.setQueryData(["feature", d.id], d); qc.invalidateQueries({ queryKey: ["features"] }); toast(d.shared ? "Shared with the workspace" : "Now private to you"); },
  });
  const ask = async (x: FeatureDraft) => { if (await confirm({ title: "Delete this draft?", message: x.title || "Untitled", confirmLabel: "Delete", danger: true })) remove.mutate(x.id); };
  const d = one.data;
  return (
    <div className="space-y-4">
      <PageHeader title="Build a feature" subtitle="Say what you want. You get a plan, the code and its tests to review. Nothing in your repository changes." />
      <Tabs label="Feature sections" value={view} onChange={(to) => { setOpenId(null); retry.reset(); go(to); }}
        items={[{ key: "new", label: "New feature", icon: PencilSimple }, { key: "drafts", label: made.length ? `Drafts (${made.length})` : "Drafts", icon: ClockCounterClockwise },
          ...(failures.length || view === "failed" ? [{ key: "failed" as const, label: failures.length ? `Failed (${failures.length})` : "Failed", icon: WarningCircle }] : [])]} />

      {view === "new" ? (
        <div className="mx-auto max-w-3xl space-y-4">
          <Card aria-label="New draft" className="p-6">
            {!write ? <p className="body-6 text-muted">Members can draft features. You can read drafts others shared with the workspace.</p> : (
              <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); make.mutate(false); }}>
                <label className="block">
                  <span className="title-4">What do you want to build?</span>
                  <span className="mt-1 block caption-5 text-muted">Say what should change. Names from your code help it find the right files.</span>
                  <Textarea aria-label="What should it do?" className="mt-2" rows={5} maxLength={4000} value={request} onChange={(e) => setRequest(e.target.value)}
                    placeholder="Add a percentage discount to the order total, with validation and tests." />
                </label>
                <Label>Repository
                  <select aria-label="Repository" value={repo} onChange={(e) => setRepoId(e.target.value)} className="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2 body-6 text-ink">
                    {ready.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></Label>
                {repos.data && !ready.length && <p className="caption-5 text-muted">No code repository is ready yet. Add one under Repositories and wait for it to be indexed.</p>}
                {others.length > 0 && (
                  <fieldset className="space-y-1" aria-label="Other repositories">
                    <legend className="body-5">Also read other repositories <span className="font-normal text-muted">(optional)</span></legend>
                    <details className="rounded-lg border border-line bg-white body-6 text-ink">
                      <summary className="flex h-9 cursor-pointer list-none items-center justify-between gap-2 px-2" aria-label="Choose other repositories">
                        <span className="truncate">{chosen.length ? others.filter((o) => chosen.includes(o.id)).map((o) => o.name).join(", ") : "None"}</span>
                        <span className="flex shrink-0 items-center gap-1 caption-5 text-muted">{chosen.length ? `${chosen.length} of ${RELATED_MAX} max` : "choose"}<ChevronDown className="h-3.5 w-3.5" aria-hidden /></span>
                      </summary>
                      <div className="space-y-2 border-t border-line p-2">
                        <p className="caption-5 text-muted">The model reads these and can never change them. The draft says what must change there. Each adds up to about 3k tokens. It is always told which repositories use the files it is likely to change.</p>
                        <div className="max-h-48 space-y-1 overflow-auto">
                          {others.map((o) => (
                            <label key={o.id} className="flex items-center gap-2">
                              <input type="checkbox" checked={chosen.includes(o.id)} disabled={!chosen.includes(o.id) && chosen.length >= RELATED_MAX}
                                onChange={(e) => setRelated(e.target.checked ? [...chosen, o.id] : chosen.filter((x) => x !== o.id))} />{o.name}
                            </label>))}
                        </div>
                      </div>
                    </details>
                  </fieldset>)}
                <ErrorNote error={make.error} />
                <div className="flex flex-wrap items-center gap-3">
                  <Button type="submit" disabled={make.isPending || !repo || request.trim().length < 10}><Sparkles className="h-4 w-4" />{make.isPending ? "Drafting…" : "Draft the feature"}</Button>
                  <span role={make.isPending ? "status" : undefined} className="caption-5 text-muted">{make.isPending ? "Reading the code and writing the draft. This can take a minute or more." : "One model call, usually 5 to 15 thousand tokens."}</span>
                </div>
              </form>)}
          </Card>
          <section aria-label="What you get">
            <h2 className="mb-2 caption-4 text-muted">What you get back</h2>
            <ol className="grid gap-2 sm:grid-cols-4">
              {YOU_GET.map(([name, what], i) => (
                <li key={name} className="rounded-xl border border-line bg-surface p-3">
                  <span className="flex h-6 w-6 items-center justify-center rounded-full bg-indigo-50 caption-4 text-brand">{i + 1}</span>
                  <span className="mt-2 block body-5">{name}</span><span className="block caption-5 text-muted">{what}</span>
                </li>))}
            </ol>
          </section>
        </div>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-4">
          {list.isLoading ? <Spinner /> : !listed.length && !openId ? <div className="lg:col-span-4"><Empty>{view === "failed" ? "Nothing has failed." : "No drafts yet. Start one under New feature."}</Empty></div> : (<>
            <Card aria-label={view === "failed" ? "Failed drafts" : "Drafts"}>
              <ul className="divide-y divide-line body-6">{listed.map((x) => (
                <li key={x.id} className="flex items-start gap-1">
                  <button type="button" className={cn("min-w-0 flex-1 py-2 text-left hover:text-brand", reading === x.id && "font-medium text-brand")} onClick={() => { setOpenId(x.id); retry.reset(); }}>
                    <span className="block truncate">{x.title || "Untitled"}</span>
                    <span className="block caption-5 text-muted">{x.repo} · {x.mine ? "you" : x.author_name} · {timeAgo(x.created_at)}</span>
                    <span className="mt-1 flex flex-wrap items-center gap-2 caption-5 text-muted">
                      {x.status === "failed" ? <Badge tone="red">failed</Badge> : x.ok === false ? <Badge tone="amber">needs work</Badge> : <Badge tone="gray">drafted</Badge>}
                      {x.status === "failed" && madeSince(x) && <span>a later draft with this title was made</span>}
                      {x.shared && <span className="inline-flex items-center gap-1"><Share2 className="h-3 w-3" aria-hidden />shared</span>}</span>
                  </button>
                  {(x.mine || user?.role === "admin") && <Button size="sm" variant="ghost" aria-label={`Delete ${x.title || "draft"}`} className="mt-2" onClick={() => ask(x)}><Trash2 className="h-4 w-4" /></Button>}
                </li>))}</ul>
            </Card>
            <div className="min-w-0 space-y-4 lg:col-span-3">
              {!reading ? <Empty>Choose a draft to read it.</Empty> : one.isLoading ? <Spinner /> : !d ? <ErrorNote error={one.error} /> : <Draft key={d.id} d={d} reused={d.id === reusedId} write={write} admin={user?.role === "admin"} again={make.isPending ? undefined : () => make.mutate(true)}
                onShare={(shared) => share.mutate({ id: d.id, shared })} onDelete={() => ask(d)} retry={write ? () => retry.mutate(d) : undefined} retrying={retry.isPending} retryError={retry.error} />}
              <ErrorNote error={make.error} />
            </div>
          </>)}
        </div>)}
    </div>
  );
}

function Draft({ d, reused, write, admin, again, onShare, onDelete, retry, retrying, retryError }: { d: FeatureDraftView; reused: boolean; write: boolean; admin: boolean; again?: () => void; onShare: (shared: boolean) => void; onDelete: () => void; retry?: () => void; retrying: boolean; retryError: unknown }) {
  const toast = useToast();
  const copy = (text: string, what: string) => navigator.clipboard?.writeText(text).then(() => toast(`${what} copied`), () => toast("Could not copy"));
  const t = d.tokens;
  const [part, setPart] = useState<"plan" | "change" | "checks" | "impact" | "pr">("plan");
  const made = d.status === "drafted";
  return (
    <>
      <Card aria-label="Draft summary">
        <CardTitle right={<span className="flex items-center gap-2">
          {d.mine && <Button size="sm" variant="outline" onClick={() => onShare(!d.shared)}>{d.shared ? <><Lock className="h-4 w-4" />Make private</> : <><Share2 className="h-4 w-4" />Share with workspace</>}</Button>}
          {(d.mine || admin) && <Button size="sm" variant="outline" aria-label="Delete draft" onClick={onDelete}><Trash2 className="h-4 w-4" />Delete</Button>}</span>}>{d.title || "Draft"}</CardTitle>
        {reused && (
          <p role="status" className="mb-2 rounded-lg bg-blue-50 p-2 caption-5 text-blue-800">This is your earlier draft for the same request on the same code, so no tokens were used.
            {write && again && <Button size="sm" variant="outline" className="ml-2" onClick={again}>Draft again anyway</Button>}</p>)}
        <div className="flex flex-wrap items-center gap-2 caption-5 text-muted">
          {!made && <Badge tone="red">{d.status}</Badge>}
          <span>{d.repo}</span>
          <span className="inline-flex items-center gap-1">{d.shared ? <Share2 className="h-3 w-3" aria-hidden /> : <Lock className="h-3 w-3" aria-hidden />}{d.shared ? `shared by ${d.mine ? "you" : d.author_name}` : "private to you"}</span>
          <details>
            <summary className="cursor-pointer hover:text-ink">Details</summary>
            <p className="mt-1">Written against {d.base_sha.slice(0, 8)} · {d.model || "no model"} · <span aria-label="Tokens used">{tokens(t.input_tokens)} in, {tokens(t.output_tokens)} out, {t.calls} call{t.calls === 1 ? "" : "s"}{t.cost ? `, about $${t.cost.toFixed(4)}` : ""}</span></p>
          </details>
        </div>
        {!made ? (<>
          <p role="alert" className="mt-3 rounded-lg bg-red-50 p-3 body-6 text-red-700">{d.error}</p>
          <TryAgain request={d.request} error={retryError}>
            {retry && (<div className="flex flex-wrap items-center gap-3">
              <Button size="sm" disabled={retrying} onClick={retry}><ArrowClockwise className="h-4 w-4" aria-hidden />{retrying ? "Trying again…" : "Try again"}</Button>
              <span className="caption-5 text-muted">Uses the model again and spends tokens.{d.related_hidden > 0 ? " Repositories you cannot access are left out." : ""}</span>
            </div>)}
          </TryAgain>
        </>) : (
          <div className={cn("mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg p-3 body-6", d.review.ok ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-800")}>
            {d.review.ok ? <CheckCircle className="h-5 w-5 shrink-0" aria-hidden /> : <WarningCircle className="h-5 w-5 shrink-0" aria-hidden />}
            <span>{d.review.ok ? "No errors found by reading it. It has not been run." : `Needs work: the checks found ${d.review.errors} error${d.review.errors === 1 ? "" : "s"}.`}</span>
            {!d.review.ok && <button type="button" className="underline" onClick={() => setPart("checks")}>See what is wrong</button>}
          </div>)}
        <p className="mt-3 caption-5 text-muted">{d.note}</p>
      </Card>
      {made && (<>
        <Tabs label="Draft sections" value={part} onChange={setPart} items={[
          { key: "plan", label: "Plan" }, { key: "change", label: "Code change" },
          { key: "checks", label: <>Checks{d.review.errors > 0 && <Badge tone="red">{d.review.errors}</Badge>}</> },
          { key: "impact", label: "What it affects" }, { key: "pr", label: "Pull request text" }]} />
        {part === "plan" && <Card aria-label="Plan"><Markdown text={d.spec} onOpen={() => {}} /></Card>}
        {part === "impact" && (<>
        <Card aria-label="Context">
          <CardTitle>What the model knew about other repositories</CardTitle>
          {d.related.length > 0 && <p className="body-6">Code shown read only from: {d.related.map((r) => r.name).join(", ")}.</p>}
          {d.related_hidden > 0 && <p className="caption-5 text-muted">{d.related_hidden} more repositor{d.related_hidden === 1 ? "y was" : "ies were"} used that you cannot access.</p>}
          {d.context.files.length > 0 && (
            <ul className="mt-1 space-y-0.5 caption-5">{d.context.files.map((f) => <li key={`${f.repo_id}${f.path}`}><code>{f.repo}: {f.path}</code> <span className="text-muted">{f.why}</span></li>)}</ul>)}
          {d.context.facts.length > 0 ? (
            <ul className="mt-2 space-y-2 body-6">{d.context.facts.map((f, i) => (
              <li key={i}><code>{f.path}</code> {f.direction === "used_by" ? "is used by" : "depends on"} <strong>{f.repo}</strong>
                <span className="block caption-5 text-muted"><code>{f.from}</code> → <code>{f.to}</code>{f.evidence && ` — ${f.evidence}`}</span></li>))}</ul>
          ) : !d.related.length && !d.context.hidden ? <p className="body-6 text-muted">The model saw only this repository&apos;s code. No other repository was found to depend on the files it read, or to be depended on by them.</p> : null}
          {d.context.hidden > 0 && <p className="mt-2 caption-5 text-muted">{d.context.hidden} more link{d.context.hidden === 1 ? "" : "s"} involve repositories you cannot access; they are not described.</p>}
        </Card>
        <Card aria-label="Impact">
          <CardTitle>What depends on the files this changes</CardTitle>
          {!d.impact.length ? <p className="body-6 text-muted">The change touches no existing file, so nothing depends on it yet.</p> : (
            <ul className="space-y-2 body-6">{d.impact.map((i) => (
              <li key={i.file}><code>{i.file}</code>{" "}
                {i.dependants ? <span>is used by {i.dependants} place{i.dependants === 1 ? "" : "s"} in {i.repos.join(", ")}{i.hidden ? ` and ${i.hidden} you cannot access` : ""}
                  <span className="block caption-5 text-muted">{i.examples.join("; ")}</span></span>
                  : <span className="text-muted">has no dependants in other repositories that RepoLens can see</span>}</li>))}</ul>)}
        </Card>
        </>)}
        {part === "checks" && (
        <Card aria-label="Review">
          <CardTitle right={<Badge tone={d.review.ok ? "green" : "red"}>{d.review.ok ? "no errors" : `${d.review.errors} error${d.review.errors === 1 ? "" : "s"}`}</Badge>}>Review (read, not run)</CardTitle>
          <ul className="space-y-2 body-6">{d.review.findings.map((f, i) => (
            <li key={i} className="flex items-start gap-2"><Badge tone={LEVEL[f.level] ?? "gray"}>{f.level}</Badge><span>{f.file && <code className="mr-1">{f.file}</code>}{f.message}</span></li>))}</ul>
          <p className="mt-2 caption-5 text-muted">{d.review.note}</p>
        </Card>
        )}
        {part === "change" && (
        <Card aria-label="Change">
          <CardTitle right={<Button size="sm" variant="outline" onClick={() => copy(d.diff, "Diff")}><Copy className="h-4 w-4" />Copy diff</Button>}>The change</CardTitle>
          <p className="mb-2 caption-5 text-muted">Next: copy it into a branch of your own, then run your tests.</p>
          <Diff text={d.diff} />
          {d.new_files.length > 0 && <p className="mt-2 caption-5 text-muted">New files: {d.new_files.map((f) => `${f.path}${f.test ? " (test)" : ""}`).join(", ")}</p>}
        </Card>
        )}
        {part === "pr" && (
        <Card aria-label="Pull request text">
          <CardTitle right={<Button size="sm" variant="outline" onClick={() => copy(`${d.pr_title}\n\n${d.pr_body}`, "Pull request text")}><Copy className="h-4 w-4" />Copy</Button>}>Pull request text</CardTitle>
          <div className="font-medium">{d.pr_title}</div>
          <Markdown text={d.pr_body} onOpen={() => {}} />
        </Card>
        )}
      </>)}
    </>
  );
}

/** A diff with added and removed lines coloured. The text itself is unchanged. */
function Diff({ text }: { text: string }) {
  if (!text) return <pre className="rounded-lg bg-slate-50 p-3 caption-5">No change.</pre>;
  const tone = (line: string) => (/^(\+\+\+|---|diff )/.test(line) ? "font-medium" : line.startsWith("+") ? "bg-emerald-50 text-emerald-800" : line.startsWith("-") ? "bg-red-50 text-red-800" : line.startsWith("@@") ? "text-brand" : "");
  return (
    <pre className="max-h-[32rem] overflow-auto rounded-lg bg-slate-50 p-3 caption-5">
      {text.split("\n").map((line, i, all) => <span key={i} className={tone(line)}>{line}{i < all.length - 1 ? "\n" : ""}</span>)}
    </pre>
  );
}
