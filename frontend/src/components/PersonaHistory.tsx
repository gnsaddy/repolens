import { ShareNetwork as Share2, Trash as Trash2 } from "@phosphor-icons/react";
import { useState } from "react";
import { Badge, Button, Card, Empty } from "@/components/ui";
import type { PersonaRunShort } from "@/lib/api";
import { cn, timeAgo } from "@/lib/utils";

/** The runs that asked the same thing of the same repository: several specialists, and tries again, are one entry. */
export interface ReviewGroup {
  key: string;
  title: string;
  repo: string;
  /** Newest first. */
  runs: PersonaRunShort[];
  /** For each specialist the run to show: its newest that finished, else its newest. */
  results: { run: PersonaRunShort; laterFailed: boolean }[];
}

const when = (r: PersonaRunShort) => Date.parse(r.created_at);

export function groupReviews(runs: PersonaRunShort[]): ReviewGroup[] {
  const groups = new Map<string, PersonaRunShort[]>();
  for (const run of [...runs].sort((a, b) => when(b) - when(a))) {
    const key = `${run.repo_id}\n${run.title}`;
    groups.set(key, [...(groups.get(key) ?? []), run]);
  }
  return [...groups].map(([key, list]) => {
    const specialists = [...new Set(list.map((r) => `${r.persona}\n${r.mode ?? "review"}`))];
    const results = specialists.map((who) => {
      const theirs = list.filter((r) => `${r.persona}\n${r.mode ?? "review"}` === who);
      const run = theirs.find((r) => r.status !== "failed") ?? theirs[0];
      return { run, laterFailed: run !== theirs[0] && theirs[0].status === "failed" };
    });
    return { key, title: list[0].title || "Untitled", repo: list[0].repo, runs: list, results };
  });
}

const outcome = (r: PersonaRunShort) => (r.status === "failed" ? "failed" : r.mode === "design" ? "overview" : r.found ? `${r.found} finding${r.found === 1 ? "" : "s"}` : "no findings");
export const onlyFailed = (g: ReviewGroup) => g.results.every((x) => x.run.status === "failed");
/** What still needs another try: each question and specialist whose newest run failed. An older failure that a later
 *  try got past is history, and stays with its review. */
export function stillFailed(runs: PersonaRunShort[]): PersonaRunShort[] {
  const newest = new Map<string, PersonaRunShort>();
  for (const r of [...runs].sort((a, b) => when(b) - when(a))) {
    const key = `${r.repo_id}\n${r.title}\n${r.persona}\n${r.mode ?? "review"}`;
    if (!newest.has(key)) newest.set(key, r);
  }
  return [...newest.values()].filter((r) => r.status === "failed");
}
const PAGE = 8;

export default function PersonaHistory({ runs, openId, onOpen, onDelete, mayDelete, userMayBeAuthor }: {
  runs: PersonaRunShort[];
  openId: string | null;
  onOpen: (id: string) => void;
  onDelete: (run: PersonaRunShort) => void;
  mayDelete: (run: PersonaRunShort) => boolean;
  userMayBeAuthor?: boolean;
}) {
  const [who, setWho] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [unfolded, setUnfolded] = useState<string | null>(null);
  const specialists = [...new Map(runs.map((r) => [r.persona, r.persona_name]))];
  const all = groupReviews(runs.filter((r) => !who || r.persona === who));
  // entries where every try failed are under the Failed tab; one a link opened stays in sight here
  const list = all.filter((g) => !onlyFailed(g) || g.runs.some((r) => r.id === openId));

  if (!runs.length) return <Empty>No reviews yet.</Empty>;
  return (
    <Card aria-label="Reviews" className="space-y-3">
      {specialists.length > 1 && (
        <select aria-label="Specialist" value={who} onChange={(e) => { setWho(e.target.value); setShown(PAGE); }} className="h-9 w-full rounded-lg border border-line bg-white px-2 body-6 text-ink">
          <option value="">All specialists</option>
          {specialists.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>)}
      {!list.length && <p className="body-6 text-muted">Nothing to show here.</p>}
      <ul className="divide-y divide-line body-6">
        {list.slice(0, shown).map((g) => {
          const first = g.results[0].run;
          const reading = g.runs.some((r) => r.id === openId);
          const earlier = g.runs.filter((r) => !g.results.some((x) => x.run.id === r.id));
          const author = first.mine ? (userMayBeAuthor ? "you" : first.author_name) : first.author_name;
          return (
            <li key={g.key} className={cn("space-y-2 py-3 first:pt-0", reading && "relative")}>
              <div className="flex items-start gap-1">
                <button type="button" className="min-w-0 flex-1 text-left hover:text-brand" onClick={() => onOpen(first.id)}>
                  <span className={cn("block truncate", reading ? "font-medium text-brand" : "font-medium")}>{g.title}</span>
                  <span className="block caption-5 text-muted">{g.repo} · {author} · {timeAgo(g.runs[0].created_at)}{g.runs.some((r) => r.shared) && <span className="ml-2 inline-flex items-center gap-1"><Share2 className="h-3 w-3" aria-hidden />shared</span>}</span>
                </button>
                {g.runs.length === 1 && mayDelete(first) && <Button size="sm" variant="ghost" aria-label={`Delete ${first.title || "review"}`} onClick={() => onDelete(first)}><Trash2 className="h-4 w-4" /></Button>}
              </div>
              <div className="flex flex-wrap gap-2">
                {g.results.map(({ run, laterFailed }) => (
                  <button key={run.id} type="button" aria-pressed={openId === run.id} onClick={() => onOpen(run.id)}
                    className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-1 caption-5", openId === run.id ? "border-brand bg-indigo-50 text-brand" : "border-line hover:border-brand")}>
                    {run.persona_name}
                    {run.high > 0 ? <Badge tone="red">{run.high} high</Badge> : <span className={run.status === "failed" ? "text-red-600" : "text-muted"}>{outcome(run)}</span>}
                    {laterFailed && <span className="text-amber-700" title="This is the last result that finished">· a later try failed</span>}
                  </button>))}
              </div>
              {earlier.length > 0 && (<>
                <button type="button" aria-expanded={unfolded === g.key} className="caption-5 text-muted hover:text-ink" onClick={() => setUnfolded(unfolded === g.key ? null : g.key)}>
                  {unfolded === g.key ? "Hide" : "Show"} {earlier.length} earlier {earlier.length === 1 ? "try" : "tries"}</button>
                {unfolded === g.key && (
                  <ul className="space-y-1 border-l-2 border-line pl-3">
                    {earlier.map((r) => (
                      <li key={r.id}><button type="button" className={cn("caption-5 hover:text-brand", openId === r.id ? "text-brand" : "text-muted")} onClick={() => onOpen(r.id)}>{r.persona_name} · {outcome(r)} · {timeAgo(r.created_at)}</button></li>))}
                  </ul>)}
              </>)}
            </li>);
        })}
      </ul>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 caption-5">
        {list.length > shown && <Button size="sm" variant="outline" onClick={() => setShown(shown + PAGE)}>Show more ({list.length - shown})</Button>}
        {runs.length >= 50 && <span className="text-muted">From the latest 50 runs.</span>}
      </div>
    </Card>
  );
}

/** The Failed tab: one line for each thing that still needs another try. */
export function FailedReviews({ runs, openId, onOpen, onDelete, mayDelete }: {
  runs: PersonaRunShort[];
  openId: string | null;
  onOpen: (id: string) => void;
  onDelete: (run: PersonaRunShort) => void;
  mayDelete: (run: PersonaRunShort) => boolean;
}) {
  if (!runs.length) return <Empty>Nothing is waiting for another try.</Empty>;
  return (
    <Card aria-label="Failed reviews">
      <ul className="divide-y divide-line body-6">
        {runs.map((r) => (
          <li key={r.id} className="flex items-start gap-1 py-2 first:pt-0">
            <button type="button" aria-pressed={openId === r.id} className={cn("min-w-0 flex-1 text-left hover:text-brand", openId === r.id && "text-brand")} onClick={() => onOpen(r.id)}>
              <span className="block truncate font-medium">{r.title || "Untitled"}</span>
              <span className="block caption-5 text-muted">{r.persona_name} · {r.repo} · {timeAgo(r.created_at)}</span>
            </button>
            {mayDelete(r) && <Button size="sm" variant="ghost" aria-label={`Delete ${r.title || "review"}`} onClick={() => onDelete(r)}><Trash2 className="h-4 w-4" /></Button>}
          </li>))}
      </ul>
    </Card>
  );
}
