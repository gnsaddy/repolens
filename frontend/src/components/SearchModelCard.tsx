import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MagnifyingGlass } from "@phosphor-icons/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ConnectionCard, selectCls } from "@/components/ConnectionCard";
import { useConfirm, useToast } from "@/components/feedback";
import { DEFAULT_LOCAL_URL, LocalServerPicker } from "@/components/LocalModelFields";
import Modal from "@/components/Modal";
import { Button, ErrorNote, Input, Label } from "@/components/ui";
import { api, type CompareList, type CompareRun, type Repo, type SearchModelState } from "@/lib/api";
import { cn } from "@/lib/utils";

const pc = (v: number) => `${Math.round(v * 100)}%`;
const place = (rank: number | null) => (rank == null ? "missed" : `#${rank}`);

/** The model behind search by meaning: try one on a local server, compare it on a repository, then use it. */
export default function SearchModelCard() {
  const qc = useQueryClient();
  const ask = useConfirm();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const { data } = useQuery({
    queryKey: ["search-model"], queryFn: () => api<SearchModelState>("/settings/search-model"),
    refetchInterval: (q) => (q.state.data?.job?.status === "running" ? 2000 : false),
  });
  const job = data?.job;
  // what the other cards show changes with the model
  const refreshOthers = useCallback(() => { for (const key of ["retrieval-status", "outbound", "answer-memory"]) qc.invalidateQueries({ queryKey: [key] }); }, [qc]);
  const was = useRef<string | undefined>(undefined);
  useEffect(() => { // a change that took a while has just finished
    if (was.current === "running" && job?.status !== "running") refreshOthers();
    was.current = job?.status;
  }, [job?.status, refreshOthers]);
  const reset = useMutation({
    mutationFn: () => api<SearchModelState>("/settings/search-model/reset", { method: "POST" }),
    onSuccess: (d) => { qc.setQueryData(["search-model"], d); refreshOthers(); },
  });
  if (!data?.current) return null;
  const running = job?.status === "running";
  const chosen = data.current.source === "settings";

  return (
    <>
      <ConnectionCard icon={MagnifyingGlass} tint="emerald" title="Local search model"
        description="Search by meaning with an embedding model on your own hardware. Compare it on one of your repositories before you use it."
        footer={<>
          <Button size="sm" variant="outline" disabled={running} onClick={() => setOpen(true)}>Try a local search model</Button>
          {chosen && !data.why_not && <Button size="sm" variant="outline" disabled={running || reset.isPending} onClick={async () => {
            if (await ask({ title: "Return to the server default?", message: `All search data on this server is made again with ${data.default.model}. Search keeps using ${data.current.model} until it is ready. Remembered answers are cleared.`, confirmLabel: "Return to default" })) reset.mutate();
          }}>Return to the server default</Button>}
        </>}>
        <dl className="grid gap-4 body-6 sm:grid-cols-2">
          <div><dt className="caption-5 text-muted">Model in use</dt><dd className="font-medium">{data.current.model}</dd><dd className="caption-5 text-muted">{data.current.dim} dimensions</dd></div>
          <div><dt className="caption-5 text-muted">Set by</dt><dd className="font-medium">{chosen ? "chosen here" : "the server default"}</dd>{chosen && <dd className="caption-5 text-muted">{data.current.base_url}</dd>}</div>
        </dl>
        {running && <p role="status" className="mt-3 rounded-lg bg-slate-50 p-3 body-6">Making search data again with {job.target}{job.total ? `: ${(job.done ?? 0).toLocaleString()} of ${job.total.toLocaleString()}` : ""}. Search keeps using {data.current.model} until it is ready.</p>}
        {job?.status === "failed" && <p role="alert" className="mt-3 rounded-lg bg-red-50 p-3 body-6 text-red-700">The change to {job.target ?? "the new model"} failed. {job.error}</p>}
        {job?.status === "done" && job.warning && <p role="alert" className="mt-3 rounded-lg bg-amber-50 p-3 body-6 text-amber-900">{job.warning}</p>}
        {data.why_not && <p className="mt-3 caption-5 text-muted">{data.why_not}</p>}
        <ErrorNote error={reset.error} />
      </ConnectionCard>
      {open && <Modal wide title="Try a local search model" subtitle="Test it, compare it on a repository, then decide." onClose={() => setOpen(false)}>
        <TryModel state={data} onSwitched={(d) => { qc.setQueryData(["search-model"], d); setOpen(false); toast(d.job?.status === "running" ? "Making search data again" : d.job?.status === "failed" ? "The change failed" : "Search model changed"); refreshOthers(); }} />
      </Modal>}
    </>
  );
}

interface Tested { ok: boolean; error?: string; dim?: number; ms?: number }

function TryModel({ state, onSwitched }: { state: SearchModelState; onSwitched: (d: SearchModelState) => void }) {
  const ask = useConfirm();
  const [url, setUrl] = useState(state.current.base_url || DEFAULT_LOCAL_URL);
  const [models, setModels] = useState<string[] | null>(null);
  const [model, setModel] = useState("");
  const [tested, setTested] = useState<Tested | null>(null);
  const [error, setError] = useState("");
  const reset = () => { setModels(null); setModel(""); setTested(null); setError(""); };

  const list = useMutation({
    mutationFn: () => api<{ ok: boolean; error?: string; models?: string[] }>("/settings/search-model/list", { method: "POST", json: { base_url: url } }),
    onSuccess: (r) => { setTested(null); if (r.ok) { setError(""); setModels(r.models ?? []); } else { setError(r.error ?? "Failed"); setModels(null); } },
  });
  const test = useMutation({
    mutationFn: () => api<Tested>("/settings/search-model/test", { method: "POST", json: { base_url: url, model } }),
    onSuccess: setTested,
  });
  const use = useMutation({
    mutationFn: () => api<SearchModelState>("/settings/search-model/switch", { method: "POST", json: { base_url: url, model } }),
    onSuccess: onSwitched,
  });

  return (
    <div className="space-y-4 body-6">
      <LocalServerPicker url={url} onUrl={(v) => { setUrl(v); reset(); }} />
      <p className="rounded-lg bg-slate-50 p-3 caption-5 text-muted">Download an embedding model in the server first (for example <code>ollama pull nomic-embed-text</code>); a model that writes answers is a different kind. Every piece of indexed code and every search is sent to this server, so only one on this machine or your own network can be used here.</p>
      <Button type="button" variant={models ? "outline" : "primary"} disabled={!url || list.isPending} onClick={() => list.mutate()}>{list.isPending ? "Looking…" : "List models"}</Button>
      {error && <p role="alert" className="text-red-600">{error}</p>}
      <ErrorNote error={list.error ?? test.error} />
      {models && (
        <div className="space-y-2 border-t border-line pt-3">
          {models.length > 0 && <ul aria-label="Models on the server" className="flex max-h-32 flex-wrap gap-2 overflow-auto">{models.map((m) => (
            <li key={m}><button type="button" aria-pressed={model === m} onClick={() => { setModel(m); setTested(null); }}
              className={cn("rounded-full border px-3 py-1 caption-5", model === m ? "border-brand bg-indigo-50 font-medium text-brand" : "border-line bg-white hover:border-brand")}>{m}</button></li>))}</ul>}
          <label className="block"><Label>Model name</Label><Input aria-label="Model name" value={model} onChange={(e) => { setModel(e.target.value); setTested(null); }} placeholder="e.g. nomic-embed-text" /></label>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" disabled={!model || test.isPending} onClick={() => test.mutate()}>{test.isPending ? "Testing…" : "Test model"}</Button>
            {tested && <span role="status" className={tested.ok ? "text-emerald-700" : "text-red-600"}>{tested.ok ? `Works: ${tested.dim} dimensions, two short texts in ${tested.ms} ms` : tested.error}</span>}
          </div>
        </div>)}
      {tested?.ok && <>
        <Comparison url={url} model={model} />
        <div className="space-y-2 border-t border-line pt-3">
          {state.why_not ? <p className="caption-5 text-muted">{state.why_not}</p> : (
            <Button type="button" disabled={use.isPending} onClick={async () => {
              if (await ask({ title: `Use ${model} for search?`, message: "All search data on this server is made again with this model. Search keeps using the current one until it is ready, and nothing changes if it fails. Remembered answers are cleared. A large repository can take a long time.", confirmLabel: "Use this model" })) use.mutate();
            }}>{use.isPending ? "Starting…" : "Use this model"}</Button>)}
          <ErrorNote error={use.error} />
        </div>
      </>}
    </div>
  );
}

function Comparison({ url, model }: { url: string; model: string }) {
  const qc = useQueryClient();
  const repos = useQuery({ queryKey: ["repositories"], queryFn: () => api<Repo[]>("/repositories") });
  const code = (repos.data ?? []).filter((r) => r.source !== "docs" && r.status === "ready");
  const [picked, setPicked] = useState("");
  const repoId = picked || code[0]?.id || "";
  const [cases, setCases] = useState(10);
  const runs = useQuery({
    queryKey: ["compare", repoId], enabled: !!repoId, queryFn: () => api<CompareList>(`/repositories/${repoId}/measure/compare`),
    refetchInterval: (q) => (q.state.data?.items[0]?.status === "running" ? 3000 : false),
  });
  const start = useMutation({
    mutationFn: () => api<CompareRun>(`/repositories/${repoId}/measure/compare`, { method: "POST", json: { base_url: url, model, cases } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["compare", repoId] }),
  });
  const latest = runs.data?.items[0];
  const busy = latest?.status === "running" || start.isPending;
  if (repos.data && !code.length) return <p className="border-t border-line pt-3 caption-5 text-muted">Index a code repository to compare models on its past bug fixes.</p>;

  return (
    <section aria-label="Compare on a repository" className="space-y-3 border-t border-line pt-3">
      <p className="caption-5 text-muted">Takes the repository's own bug fix commits and checks which model finds the files each fix changed. Your search data is not touched. With a local model on a laptop this can take many minutes.</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="caption-5 text-muted">Repository<select aria-label="Repository" value={repoId} onChange={(e) => setPicked(e.target.value)} disabled={busy} className={cn(selectCls, "mt-1 block w-56")}>{code.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></label>
        <label className="caption-5 text-muted">Bug fixes to test<select aria-label="Bug fixes to test" value={cases} onChange={(e) => setCases(+e.target.value)} disabled={busy} className={cn(selectCls, "mt-1 block w-20")}>{[5, 10, 15].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
        <Button type="button" variant="outline" disabled={busy || !repoId} onClick={() => start.mutate()}>{busy ? "Comparing…" : "Run comparison"}</Button>
      </div>
      <ErrorNote error={start.error} />
      {latest?.status === "running" && <p role="status" className="text-muted">Running… this updates when it finishes. You can close this window.</p>}
      {latest?.status === "failed" && <p role="alert" className="rounded-lg bg-red-50 p-3 text-red-700">{latest.error}</p>}
      {latest?.status === "completed" && latest.result && <Result result={latest.result} />}
    </section>
  );
}

function Result({ result }: { result: NonNullable<CompareRun["result"]> }) {
  return (
    <div aria-label="Comparison result" className="space-y-2">
      <p className="font-medium">{result.verdict}</p>
      <div className="overflow-x-auto">
        <table className="w-full body-6">
          <thead><tr className="text-left caption-5 text-muted"><th className="py-1 font-normal">Model</th><th className="font-normal">Top 1</th><th className="font-normal">Top 3</th><th className="font-normal">Top 5</th><th className="font-normal">Time</th></tr></thead>
          <tbody>{[result.current, result.candidate].map((s, i) => (
            <tr key={i} className="border-t border-line"><td className="py-2">{s.model} <span className="caption-5 text-muted">{i ? "tried" : "in use"}</span></td><td>{pc(s.top1)}</td><td>{pc(s.top3)}</td><td>{pc(s.top5)}</td><td>{s.seconds} s</td></tr>))}</tbody>
        </table>
      </div>
      <p className="caption-5 text-muted">Share of {result.cases} bug fixes where a changed file was among the top 1, 3 or 5 found. Better on {result.better}, worse on {result.worse}, the same on {result.same}.</p>
      <details><summary className="cursor-pointer caption-4">Per bug fix</summary>
        <ul className="mt-2 space-y-1 caption-5">{result.rows.map((x) => (<li key={x.commit} className="flex items-center gap-2"><code className="text-muted">{x.commit}</code><span className="min-w-0 flex-1 truncate">{x.report}</span><span className="text-muted">in use {place(x.current_rank)}, tried {place(x.candidate_rank)}</span></li>))}</ul></details>
      <ul className="list-disc space-y-0.5 pl-4 caption-5 text-muted">{result.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
    </div>
  );
}
