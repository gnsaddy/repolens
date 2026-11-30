import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Brain, Check, Stack as Layers, MagnifyingGlass as Search, Trash as Trash2, X } from "@phosphor-icons/react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ConnectionCard, StatusPill, selectCls } from "@/components/ConnectionCard";
import { useConfirm, useToast } from "@/components/feedback";
import LocalModelFields, { apiProvider, DEFAULT_LOCAL_URL, LOCAL, LOCAL_KEY_HELP, LOCAL_LABEL } from "@/components/LocalModelFields";
import Modal from "@/components/Modal";
import { providerLabel } from "@/components/LanguageModelCard";
import { Badge, Button, ErrorNote, Input, Label } from "@/components/ui";
import { api, type MemoryStats, type ModelRegistry, type Tier } from "@/lib/api";
import { cn } from "@/lib/utils";

const TIERS: [Tier, string][] = [["light", "Light — quick, cheap"], ["standard", "Standard"], ["strong", "Strong — hard problems"]];
const PROVIDERS = [["gemini", "Google Gemini"], ["anthropic", "Anthropic Claude"], ["openai", "OpenAI compatible"], [LOCAL, LOCAL_LABEL]] as const;
const guessTier = (id: string): Tier => (/(^|[-_.:/])(lite|mini|nano|small|haiku|flash-8b)([-_.:/]|$)/i.test(id) ? "light" : /(^|[-_.:/])(pro|opus|ultra|large|o1|o3)([-_.:/]|$)/i.test(id) ? "strong" : "standard");
const tierTone = (t: Tier) => (t === "light" ? "green" : t === "strong" ? "brand" : "gray") as "green" | "brand" | "gray";

/** Several models and providers at once: each task goes to the cheapest model that can do it. */
export default function ModelRoutingCard({ admin }: { admin: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const ask = useConfirm();
  const { data } = useQuery({ queryKey: ["model-registry"], queryFn: () => api<ModelRegistry>("/settings/models") });
  const [open, setOpen] = useState(false);
  const put = (d: ModelRegistry) => { qc.setQueryData(["model-registry"], d); qc.invalidateQueries({ queryKey: ["outbound"] }); };
  const savings = useMutation({ mutationFn: (v: boolean) => api<ModelRegistry>("/settings/routing", { method: "PUT", json: { savings_mode: v } }), onSuccess: put });
  const review = useMutation({ mutationFn: (v: boolean) => api<ModelRegistry>("/settings/review", { method: "PUT", json: { enabled: v } }), onSuccess: put });
  const explorer = useMutation({ mutationFn: (v: boolean) => api<ModelRegistry>("/settings/explorer", { method: "PUT", json: { enabled: v } }), onSuccess: put });
  const patch = useMutation({ mutationFn: (v: { id: string; tier?: Tier; enabled?: boolean }) => api<ModelRegistry>(`/settings/models/${v.id}`, { method: "PUT", json: { tier: v.tier, enabled: v.enabled } }), onSuccess: put });
  const del = useMutation({ mutationFn: (id: string) => api<ModelRegistry>(`/settings/models/${id}`, { method: "DELETE" }), onSuccess: put });
  const delConn = useMutation({ mutationFn: (id: string) => api<ModelRegistry>(`/settings/models/connections/${id}`, { method: "DELETE" }), onSuccess: (d) => { put(d); toast("Provider removed"); } });
  if (!data?.connections) return null;

  return (
    <>
      <ConnectionCard icon={Layers} tint="indigo" title="Models and routing" status={<StatusPill on={data.active > 0} onLabel={`${data.active} model${data.active === 1 ? "" : "s"} active`} offLabel="No model" />}
        description="Add several models, even from different providers. Each task uses the cheapest one that can do it, and moves up only when it is hard."
        footer={admin ? <Button size="sm" variant="outline" onClick={() => setOpen(true)}>Add models</Button> : undefined}>
        {data.connections.length === 0 ? <p className="body-6 text-muted">{admin ? "Add a model to get AI written answers; everything also works without one." : "No models configured."}</p> : (
          <div className="space-y-4">
            {data.connections.map((c) => (
              <section key={c.id} aria-label={`${providerLabel(c.local ? LOCAL : c.provider)} models`} className="rounded-lg border border-line">
                <header className="flex items-center justify-between bg-slate-50 px-3 py-2 body-6">
                  <span className="font-medium">{providerLabel(c.local ? LOCAL : c.provider)}{c.base_url && <span className="ml-2 caption-5 text-muted">{c.base_url}</span>}</span>
                  {admin && !c.legacy && <button className="caption-5 text-red-600 hover:underline" onClick={async () => { if (await ask({ title: `Remove ${providerLabel(c.provider)}?`, message: "Its key and its models are deleted. Tasks move to your other models.", confirmLabel: "Remove", danger: true })) delConn.mutate(c.id); }}>Remove provider</button>}
                </header>
                <ul className="divide-y divide-line">
                  {c.models.map((m) => (
                    <li key={m.id} className={cn("flex flex-wrap items-center gap-3 px-3 py-2 body-6", !m.enabled && "opacity-60")}>
                      <code className="rounded-md bg-slate-100 px-2 py-0.5 caption-4">{m.model}</code>
                      {admin && !c.legacy ? (<>
                        <select aria-label={`Tier for ${m.model}`} className={cn(selectCls, "h-8 w-auto caption-5")} value={m.tier} onChange={(e) => patch.mutate({ id: m.id, tier: e.target.value as Tier })}>{TIERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
                        <label className="flex items-center gap-2 caption-5 text-muted"><input type="checkbox" checked={m.enabled} onChange={(e) => patch.mutate({ id: m.id, enabled: e.target.checked })} />In use</label>
                        <button aria-label={`Remove ${m.model}`} className="ml-auto text-muted hover:text-red-600" onClick={() => del.mutate(m.id)}><Trash2 className="h-4 w-4" /></button>
                      </>) : <Badge tone={tierTone(m.tier)}>{m.tier}</Badge>}
                    </li>))}
                </ul>
              </section>))}
            <label className="flex items-start gap-3 rounded-lg bg-emerald-50 p-3 body-6">
              <input type="checkbox" className="mt-1" checked={data.savings_mode} disabled={!admin || savings.isPending} onChange={(e) => savings.mutate(e.target.checked)} />
              <span><span className="font-medium">Savings mode</span><span className="block caption-5 text-muted">Plain tasks use the next cheaper tier. Long, multi repository or low confidence work moves up. Off: every task uses its normal tier.</span></span>
            </label>
            <label className="flex items-start gap-3 rounded-lg bg-slate-50 p-3 body-6">
              <input type="checkbox" className="mt-1" aria-label="Independent review of investigations" checked={!!data.independent_review} disabled={!admin || review.isPending} onChange={(e) => review.mutate(e.target.checked)} />
              <span><span className="font-medium">Independent review of investigations</span><span className="block caption-5 text-muted">Off by default. When on, each investigation gets a second model pass that sees only the evidence, not the conclusion, and the report shows whether it agrees. It costs one extra model call per investigation and never changes the confidence score.</span></span>
            </label>
            <label className="flex items-start gap-3 rounded-lg bg-slate-50 p-3 body-6">
              <input type="checkbox" className="mt-1" aria-label="Let investigations look further" checked={!!data.explorer} disabled={!admin || explorer.isPending} onChange={(e) => explorer.mutate(e.target.checked)} />
              <span><span className="font-medium">Let investigations look further</span><span className="block caption-5 text-muted">Off by default. When on, an investigation can make up to five more read only looks at the code, chosen by the model: search with other words, open a file, find who calls a function. What it finds is ordinary indexed code and goes through the same ranking and checks, and the report shows what it looked at. It never runs or changes anything, and it costs a few short model calls per investigation.</span></span>
            </label>
            {data.active > 1 && (
              <table className="w-full body-6" aria-label="Routing plan">
                <thead><tr className="text-left caption-5 text-muted"><th className="py-1 font-normal">Task</th><th className="font-normal">Model now</th><th className="font-normal">Why</th></tr></thead>
                <tbody>{data.plan.map((r) => <tr key={r.kind} className="border-t border-line"><td className="py-2">{r.label}</td><td><code className="caption-5">{r.model ?? "—"}</code> <Badge tone={tierTone(r.tier)}>{r.tier}</Badge></td><td className="caption-5 text-muted">{r.why}</td></tr>)}</tbody>
              </table>)}
          </div>)}
        <ErrorNote error={patch.error ?? del.error ?? savings.error ?? review.error ?? explorer.error} />
      </ConnectionCard>
      {open && <Modal title="Add models" subtitle="Test the key, tick the models to use and give each a tier." onClose={() => setOpen(false)}><AddModels data={data} onDone={(d) => { put(d); setOpen(false); toast("Models added"); }} /></Modal>}
    </>
  );
}

function AddModels({ data, onDone }: { data: ModelRegistry; onDone: (d: ModelRegistry) => void }) {
  const [provider, setProvider] = useState("gemini");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [models, setModels] = useState<string[] | null>(null);
  const [picked, setPicked] = useState<Record<string, Tier>>({});
  const [filter, setFilter] = useState("");
  const [err, setErr] = useState("");
  const [results, setResults] = useState<Record<string, { ok: boolean; text: string; warning?: string }>>({});
  const [testing, setTesting] = useState(false);
  const local = provider === LOCAL;
  const stored = data.connections.some((c) => c.provider === apiProvider(provider) && !c.legacy && c.has_key && !!c.local === local && (apiProvider(provider) !== "openai" || c.base_url === (baseUrl.trim() || "https://api.openai.com/v1")));
  const ready = local ? !!baseUrl : !!apiKey || stored;
  const check = useMutation({
    mutationFn: () => api<{ ok: boolean; error?: string; models?: { id: string }[] }>("/settings/llm/check", { method: "POST", json: { provider: apiProvider(provider), api_key: apiKey, base_url: baseUrl, model: "" } }),
    onSuccess: (r) => { if (r.ok) { setErr(""); setModels((r.models ?? []).map((m) => m.id)); } else { setErr(r.error ?? "Failed"); setModels(null); } },
  });
  const save = useMutation({
    mutationFn: () => api<ModelRegistry>("/settings/models/connections", { method: "POST", json: { provider: apiProvider(provider), api_key: apiKey, base_url: baseUrl, models: Object.entries(picked).map(([model, tier]) => ({ model, tier })) } }),
    onSuccess: onDone,
  });
  const reset = () => { setModels(null); setPicked({}); setErr(""); setResults({}); };
  const testAll = async () => {
    setTesting(true);
    for (const m of Object.keys(picked)) {
      if (results[m]?.ok) continue;
      try {
        const r = await api<{ ok: boolean; error?: string; warning?: string; latency_ms?: number }>("/settings/llm/check", { method: "POST", json: { provider: apiProvider(provider), api_key: apiKey, base_url: baseUrl, model: m } });
        setResults((x) => ({ ...x, [m]: { ok: r.ok, warning: r.warning, text: r.ok ? `works, ${r.latency_ms} ms` : r.error ?? "Failed" } }));
      } catch (e) { setResults((x) => ({ ...x, [m]: { ok: false, text: (e as Error).message } })); }
    }
    setTesting(false);
  };
  const shown = (models ?? []).filter((m) => m.toLowerCase().includes(filter.toLowerCase()));
  const count = Object.keys(picked).length;
  const allOk = count > 0 && Object.keys(picked).every((m) => results[m]?.ok);
  return (
    <form className="space-y-4" onSubmit={(e: FormEvent) => { e.preventDefault(); if (count) save.mutate(); }}>
      <label className="block"><Label>Provider</Label><select className={selectCls} value={provider} onChange={(e) => { setProvider(e.target.value); setBaseUrl(e.target.value === LOCAL ? DEFAULT_LOCAL_URL : ""); reset(); }}>{PROVIDERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      {local && <LocalModelFields url={baseUrl} onUrl={(v) => { setBaseUrl(v); reset(); }} />}
      {provider === "openai" && <label className="block"><Label>Base URL</Label><Input value={baseUrl} onChange={(e) => { setBaseUrl(e.target.value); reset(); }} placeholder="https://api.openai.com/v1" /></label>}
      <label className="block"><Label>API key {local && "(optional) "}{stored && <span className="text-emerald-700">(stored — leave blank to keep)</span>}</Label>
        <Input type="password" autoComplete="off" value={apiKey} onChange={(e) => { setApiKey(e.target.value); reset(); }} placeholder={stored ? "••••••••••••" : local ? "Usually not needed" : "Paste your API key"} />{local && <span className="mt-1 block caption-5 text-muted">{LOCAL_KEY_HELP}</span>}</label>
      <Button type="button" variant={models ? "outline" : "primary"} disabled={check.isPending || !ready} onClick={() => check.mutate()}>{check.isPending ? "Testing…" : "Test connection"}</Button>
      {err && <p role="alert" className="body-6 text-red-600">{err}</p>}
      {models && (
        <div className="space-y-2 border-t border-line pt-3">
          <p role="status" className="body-6 text-emerald-700">{local ? "Connected to the server" : "Key accepted"}. Tick the models to use, then test them.</p>
          <Input aria-label="Filter models" placeholder="Filter models…" className="h-8" value={filter} onChange={(e) => setFilter(e.target.value)} />
          <ul className="max-h-56 space-y-1 overflow-auto">{shown.map((m) => (
            <li key={m} className="flex items-center gap-2 body-6">
              <label className="flex flex-1 items-center gap-2"><input type="checkbox" checked={m in picked} onChange={(e) => { setPicked((p) => { const n = { ...p }; if (e.target.checked) n[m] = guessTier(m); else delete n[m]; return n; }); setResults((x) => { const n = { ...x }; delete n[m]; return n; }); }} /><code className="caption-5">{m}</code></label>
              {results[m] && <span role="status" className={cn("caption-5", results[m].ok ? "text-emerald-700" : "text-red-600")}>{results[m].ok ? <Check className="mr-1 inline h-3 w-3" aria-hidden /> : <X className="mr-1 inline h-3 w-3" aria-hidden />}{results[m].text}</span>}
              {m in picked && <select aria-label={`Tier for ${m}`} className={cn(selectCls, "h-7 w-auto caption-5")} value={picked[m]} onChange={(e) => setPicked((p) => ({ ...p, [m]: e.target.value as Tier }))}>{TIERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>}
            </li>))}</ul>
          {count > 0 && <Button type="button" variant={allOk ? "outline" : "primary"} disabled={testing || allOk} onClick={testAll}>{testing ? "Testing…" : allOk ? "All models work" : `Test ${count} selected model${count === 1 ? "" : "s"}`}</Button>}
          {Object.keys(picked).filter((m) => results[m]?.warning).map((m) => <p key={m} role="alert" className="rounded-lg bg-amber-50 p-3 caption-5 text-amber-900">{m}: {results[m].warning}</p>)}
          <p className="caption-5 text-muted">Tiers are guessed from the name; change them if needed. Cheap models take simple tasks, strong ones take hard tasks.</p>
        </div>)}
      <ErrorNote error={save.error} />
      <div className="flex justify-end"><Button disabled={!allOk || save.isPending} title={allOk ? "" : "Test the selected models first"}>{count ? `Add ${count} model${count === 1 ? "" : "s"}` : "Add models"}</Button></div>
    </form>
  );
}

/** What the local answer memory has saved. */
export function MemoryCard({ admin }: { admin: boolean }) {
  const qc = useQueryClient();
  const ask = useConfirm();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["answer-memory"], queryFn: () => api<MemoryStats>("/settings/memory") });
  const clear = useMutation({ mutationFn: () => api<{ cleared: number }>("/settings/memory", { method: "DELETE" }), onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["answer-memory"] }); toast(`Forgot ${r.cleared} answers`); } });
  if (data?.entries === undefined) return null;
  return (
    <ConnectionCard icon={Brain} tint="violet" title="Answer memory" status={<StatusPill on={data.enabled} onLabel="On" offLabel="Off" />}
      description="Answers are remembered on this server. A repeated or reworded question is answered from memory, with no model call and no tokens, until the underlying docs or code change."
      footer={data.entries > 0 ? (<>
        <Link to="/knowledge?tab=memory" className="inline-flex h-8 items-center gap-2 rounded-lg bg-brand px-3 body-5 text-white hover:bg-brand-600"><Search className="h-3.5 w-3.5" />Browse and search memory</Link>
        {admin && <Button size="sm" variant="outline" onClick={async () => { if (await ask({ title: "Forget all remembered answers?", message: "Questions will be sent to the model again.", confirmLabel: "Forget", danger: true })) clear.mutate(); }}>Clear memory</Button>}</>) : undefined}>
      <dl className="grid gap-4 body-6 sm:grid-cols-3">
        <div><dt className="caption-5 text-muted">Remembered answers</dt><dd className="font-medium">{data.entries}</dd></div>
        <div><dt className="caption-5 text-muted">Times reused</dt><dd className="font-medium">{data.hits}</dd></div>
        <div><dt className="caption-5 text-muted">Tokens saved</dt><dd className="font-medium">{data.tokens_saved.toLocaleString()}</dd></div>
      </dl>
      <p className="mt-2 caption-5 text-muted">Matches questions that are {Math.round(data.threshold * 100)}% similar, kept {data.ttl_hours} hours, never shared between people with different repository access.</p>
    </ConnectionCard>
  );
}
