import { useQuery } from "@tanstack/react-query";
import { Pulse as Activity, Cpu, Database, Gauge, Graph as Network, PiggyBank, Sparkle as Sparkles, Users } from "@phosphor-icons/react";
import { useState, type ReactNode } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Meter, Spark } from "@/components/charts";
import { Badge, Card, CardTitle, Empty, PageHeader } from "@/components/ui";
import { api, type Calibration, type FeedbackSummary, type MetricsOverview, type SysHealth, type SysMetrics } from "@/lib/api";
import AgentSummary from "@/components/AgentSummary";
import { useAuth } from "@/lib/auth";
import { Link } from "react-router-dom";
import { dailyTokenSeries, fmtBytes, fmtCost, fmtDuration, fmtRate, fmtTokens, timeAgo } from "@/lib/utils";

const n = (v: number) => v.toLocaleString();

function Kpi({ icon, label, value, hint, tone = "text-brand" }: { icon: ReactNode; label: string; value: ReactNode; hint?: ReactNode; tone?: string }) {
  return (
    <Card className="p-4">
      <div className="flex items-center gap-2 caption-5 text-muted"><span className={tone}>{icon}</span>{label}</div>
      <div className="mt-2 heading-5 tracking-tight">{value}</div>
      {hint && <div className="mt-1 caption-5 text-muted">{hint}</div>}
    </Card>
  );
}

/** What the workspace did, what AI used and saved, and how busy the server is. */
export default function Insights() {
  const { user } = useAuth();
  const [days, setDays] = useState(30);
  const { data: m } = useQuery({ queryKey: ["metrics", days], queryFn: () => api<MetricsOverview>(`/metrics/overview?days=${days}`) });
  const sys = useQuery({ queryKey: ["system"], enabled: user?.role === "admin", refetchInterval: 5000, retry: false, queryFn: () => api<SysMetrics>("/metrics/system") });
  const health = useQuery({ queryKey: ["health"], enabled: user?.role === "admin", refetchInterval: 30000, retry: false, queryFn: () => api<SysHealth>("/metrics/health") });
  const fb = useQuery({ queryKey: ["feedback", days], queryFn: () => api<FeedbackSummary>(`/feedback/summary?days=${days}`) });
  const cal = useQuery({ queryKey: ["calibration"], queryFn: () => api<Calibration>("/dashboard/calibration") });
  const models = (m?.ai.by_model ?? []).filter((x) => x.input_tokens + x.output_tokens > 0 || x.cost > 0); // models that did nothing are not worth a row
  const top = Math.max(...models.map((x) => x.input_tokens + x.output_tokens), 1);
  const wouldHave = m ? m.ai.tokens + m.ai.tokens_avoided : 0;

  return (
    <div>
      <PageHeader title="Insights" subtitle="What your team did, what AI used and what it saved, and how busy the server is."
        actions={<select aria-label="Period" className="h-9 rounded-lg border border-line bg-white px-2 body-6" value={days} onChange={(e) => setDays(+e.target.value)}>{[7, 30, 90].map((d) => <option key={d} value={d}>Last {d} days</option>)}</select>} />
      {!m ? <p className="body-6 text-muted">Loading…</p> : (<div className="space-y-8">
        <section aria-label="AI utilisation" className="space-y-4">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Kpi icon={<Sparkles className="h-4 w-4" />} label="Tokens used" value={fmtTokens(m.ai.tokens)} hint={`${n(m.ai.requests)} model requests${m.ai.errors ? ` · ${m.ai.errors} failed` : ""}`} />
            <Kpi icon={<Gauge className="h-4 w-4" />} label="Spend" value={fmtCost(m.ai.cost)} hint={m.ai.cost === 0 && m.ai.tokens > 0 ? <>no prices set; <Link className="underline" to="/settings?tab=ai">add them in Settings</Link></> : `last ${days} days`} />
            <Kpi icon={<PiggyBank className="h-4 w-4" />} label="Tokens avoided" value={fmtTokens(m.ai.tokens_avoided)} tone="text-emerald-600" hint={`${Math.round(m.ai.savings_rate * 100)}% of what would have been used`} />
            <Kpi icon={<Database className="h-4 w-4" />} label="Answers from memory" value={n(m.memory.hits)} tone="text-violet-600" hint={`${n(m.memory.stored)} remembered`} />
          </div>
          {!!fb.data?.total && (
            <Card className="p-4" aria-label="Answer quality">
              <div className="flex flex-wrap items-baseline justify-between gap-2 body-6"><span className="font-medium">{Math.round((fb.data.helpful_rate ?? 0) * 100)}% of rated answers were helpful</span><span className="caption-5 text-muted">{fb.data.total} ratings{fb.data.from_memory.total ? ` · answers from memory: ${Math.round((fb.data.from_memory.helpful_rate ?? 0) * 100)}% helpful (${fb.data.from_memory.total})` : ""}</span></div>
              <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-red-100"><div className="bg-emerald-500" style={{ width: `${(fb.data.helpful_rate ?? 0) * 100}%` }} /></div>
            </Card>)}
          {cal.data && cal.data.status !== "empty" && (
            <Card className="p-4" aria-label="Confidence check">
              <div className="flex flex-wrap items-baseline justify-between gap-2 body-6"><span className="font-medium">Can the confidence score be trusted?</span><span className="caption-5 text-muted">{cal.data.reviewed} reviewed investigations</span></div>
              <p className="mt-1 caption-5 text-muted">{cal.data.message}</p>
              <table className="mt-3 w-full caption-5" aria-label="Confidence against outcome">
                <thead><tr className="text-left text-muted"><th className="py-1 font-normal">Score band</th><th className="font-normal">Investigations</th><th className="font-normal">Average score</th><th className="font-normal">Actually confirmed</th></tr></thead>
                <tbody>{cal.data.bands.filter((b) => b.n > 0).map((b) => (
                  <tr key={b.from} className="border-t border-line"><td className="py-1">{Math.round(b.from * 100)}–{Math.round(b.to * 100)}%</td><td>{b.n}</td><td>{Math.round((b.mean_confidence ?? 0) * 100)}%</td><td className="font-medium">{Math.round((b.confirmed_rate ?? 0) * 100)}%</td></tr>))}</tbody>
              </table>
              {cal.data.brier !== undefined && <p className="mt-2 caption-5 text-muted">Calibration error {Math.round((cal.data.ece ?? 0) * 100)} points · Brier score {cal.data.brier} · {cal.data.bias}</p>}
            </Card>)}
          {wouldHave > 0 && (
            <Card className="p-4" aria-label="Savings">
              <div className="mb-2 flex items-baseline justify-between body-6"><span className="font-medium">Without routing, memory and condensing, this would have been {fmtTokens(wouldHave)} tokens</span><span className="text-emerald-700">{Math.round(m.ai.savings_rate * 100)}% saved</span></div>
              <div className="flex h-3 overflow-hidden rounded-full bg-slate-100"><div className="bg-brand" style={{ width: `${(m.ai.tokens / wouldHave) * 100}%` }} title="used" /><div className="bg-emerald-400" style={{ width: `${(m.ai.tokens_avoided / wouldHave) * 100}%` }} title="avoided" /></div>
              <div className="mt-2 flex gap-4 caption-5 text-muted"><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-brand" />used {fmtTokens(m.ai.tokens)}</span><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-emerald-400" />avoided {fmtTokens(m.ai.tokens_avoided)}</span></div>
            </Card>)}
          <div className="grid gap-4 lg:grid-cols-5">
            <Card className="lg:col-span-3"><CardTitle>Tokens per day</CardTitle>
              {!m.ai.daily.length ? <Empty>No model calls in this period.</Empty> : (
                <div className="h-56"><ResponsiveContainer width="100%" height="100%"><AreaChart data={dailyTokenSeries(m.ai.daily)}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} /><XAxis dataKey="date" fontSize={11} tickLine={false} /><YAxis fontSize={11} tickFormatter={fmtTokens} tickLine={false} axisLine={false} width={44} />
                  <Tooltip formatter={(v) => [fmtTokens(Number(v)), "tokens"]} /><Area type="monotone" dataKey="tokens" stroke="#4f46e5" fill="#c7d2fe" /></AreaChart></ResponsiveContainer></div>)}</Card>
            <Card className="lg:col-span-2"><CardTitle>Which models did the work</CardTitle>
              {!models.length ? <Empty>No model has been used yet.</Empty> : <ul className="space-y-3 body-6">{models.map((x) => (
                <li key={x.name}><div className="mb-1 flex justify-between gap-2"><span className="truncate font-medium" title={x.name}>{x.name}</span><span className="shrink-0 caption-5 text-muted">{fmtTokens(x.input_tokens + x.output_tokens)}{x.cost > 0 ? ` · ${fmtCost(x.cost)}` : ""}</span></div>
                  <div className="h-1.5 overflow-hidden rounded-md bg-slate-100"><div className="h-full bg-brand" style={{ width: `${Math.max(3, ((x.input_tokens + x.output_tokens) / top) * 100)}%` }} /></div></li>))}</ul>}
              {models.length > 1 && <p className="mt-3 caption-5 text-muted">Cheaper models take simple tasks; stronger ones are used when a task is hard.</p>}</Card>
          </div>
        </section>

        <AgentSummary detailed />
        {user?.role === "admin" && <ServerLoad sys={sys.data} loading={sys.isLoading} />}
        {user?.role === "admin" && health.data && <Housekeeping h={health.data} />}

        <section aria-label="Work done" className="space-y-3">
          <h2 className="body-4">Work done</h2>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Kpi icon={<Activity className="h-4 w-4" />} label="Investigations" value={n(m.work.investigations)} hint={`${m.work.completed} completed · ${m.work.confirmed} confirmed`} />
            <Kpi icon={<Gauge className="h-4 w-4" />} label="Average time" value={m.work.avg_minutes != null ? `${m.work.avg_minutes} min` : "—"} hint="to finish an investigation" />
            <Kpi icon={<Sparkles className="h-4 w-4" />} label="Wiki edits" value={n(m.work.proposals_applied)} hint={`${m.work.proposals_pending} waiting for review`} />
            <Kpi icon={<Activity className="h-4 w-4" />} label="Docs possibly out of date" value={n(m.work.drift_open)} tone={m.work.drift_open ? "text-amber-600" : "text-brand"} hint="open drift alerts" />
          </div>
        </section>

        <section aria-label="Knowledge base" className="space-y-3">
          <h2 className="body-4">What is indexed</h2>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Kpi icon={<Database className="h-4 w-4" />} label="Repositories" value={n(m.content.repositories)} hint={m.content.indexing_errors ? <Badge tone="red">{m.content.indexing_errors} with errors</Badge> : "all healthy"} />
            <Kpi icon={<Database className="h-4 w-4" />} label="Wiki pages" value={n(m.content.pages)} hint={`${m.content.doc_collections} collections`} />
            <Kpi icon={<Database className="h-4 w-4" />} label="Searchable chunks" value={n(m.content.chunks)} />
            <Kpi icon={<Network className="h-4 w-4" />} label="Graph" value={`${n(m.content.graph_nodes)} nodes`} hint={`${n(m.content.graph_edges)} connections`} />
          </div>
        </section>

        <section aria-label="Team" className="space-y-3">
          <h2 className="body-4">Team</h2>
          <div className="grid grid-cols-3 gap-4"><Kpi icon={<Users className="h-4 w-4" />} label="People" value={n(m.team.users)} /><Kpi icon={<Users className="h-4 w-4" />} label="Active in period" value={n(m.team.active_users_period)} /><Kpi icon={<Users className="h-4 w-4" />} label="Signed in now" value={n(m.team.active_sessions)} hint="active sessions" /></div>
        </section>
      </div>)}
    </div>
  );
}

const JOB_NAME: Record<string, string> = {
  "daily-reindex": "Daily reindex", retention: "Old record cleanup", "source-sync": "Connected sources", "investigation-reaper": "Stuck investigations",
  "system-sampler": "Server readings", "checkout-cleanup": "Unused clones", "agent-watch": "Nightly watch", "merge-check": "Merged pull requests",
};

/** Whether RepoLens is doing its own housekeeping: its background loops, its indexes and the saved-question checks. */
function Housekeeping({ h }: { h: SysHealth }) {
  return (
    <section aria-label="RepoLens health" className="space-y-3">
      <div className="flex items-center gap-2"><h2 className="body-4">RepoLens health</h2>{h.ok ? <Badge tone="green">all running</Badge> : <Badge tone="red">needs attention</Badge>}<span className="caption-5 text-muted">{h.version}</span></div>
      {h.problems.length > 0 && <ul role="alert" className="list-disc rounded-lg bg-amber-50 p-3 pl-8 body-6 text-amber-800">{h.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="p-4 lg:col-span-2"><CardTitle>Background jobs</CardTitle>
          <ul className="divide-y divide-line body-6">{h.jobs.map((j) => (
            <li key={j.name} className="flex flex-wrap items-center justify-between gap-2 py-2"><span>{JOB_NAME[j.name] ?? j.name}</span>
              <span className="flex items-center gap-2 caption-5 text-muted">{j.state === "failing" && j.last_error ? <span className="truncate text-red-700" title={j.last_error}>{j.last_error}</span> : j.last_ok ? `last ran ${timeAgo(new Date(j.last_ok * 1000).toISOString())}` : "has not run yet"}
                <Badge tone={j.state === "ok" ? "green" : j.state === "waiting" ? "gray" : "red"}>{j.state}</Badge></span></li>))}</ul></Card>
        <Card className="p-4"><CardTitle>Indexes and quality</CardTitle>
          <div className="body-6">{Object.entries(h.repositories).map(([s, n]) => <div key={s} className="flex justify-between py-0.5"><span className="capitalize">{s}</span><span className={s === "error" && n ? "font-medium text-red-700" : ""}>{n}</span></div>)}</div>
          <p className="mt-3 caption-5 text-muted">{h.quality ? `Saved questions: ${h.quality.passed} of ${h.quality.total} passed ${timeAgo(h.quality.at)}${h.quality.trigger === "reindex" ? " (checked by itself after indexing)" : ""}.` : "No saved questions have been run yet."}</p></Card>
      </div>
    </section>
  );
}

/** Live CPU, memory, network and request rate of the server RepoLens runs on. */
function ServerLoad({ sys, loading }: { sys?: SysMetrics; loading: boolean }) {
  if (loading) return null;
  if (!sys?.current) return null;
  const c = sys.current;
  const h = sys.history;
  const memPct = c.mem_used != null && c.mem_total ? (c.mem_used / c.mem_total) * 100 : null;
  const cpu = c.host_cpu;
  return (
    <section aria-label="Server load" className="space-y-3">
      <div className="flex items-center gap-2"><h2 className="body-4">Server load</h2><span className="flex items-center gap-1 caption-5 text-muted"><i className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />live · every {sys.interval_s}s · up {fmtDuration(sys.uptime_s)}</span></div>
      {!sys.available ? <Card><p className="body-6 text-muted">This server does not expose CPU and memory readings (they are read from /proc, so Linux and containers are supported).</p></Card> : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <Card className="p-4"><div className="flex items-center gap-2 caption-5 text-muted"><Cpu className="h-4 w-4 text-brand" />CPU</div>
            <div className="mt-1 flex items-baseline gap-2"><span className="heading-5">{cpu != null ? `${Math.round(cpu)}%` : "—"}</span><span className="caption-5 text-muted">of {sys.cores} cores · RepoLens {c.process_cpu != null ? `${Math.round(c.process_cpu)}%` : "—"} of one core</span></div>
            <Meter value={cpu} label="CPU used" /><Spark data={h.map((p) => ({ v: p.host_cpu }))} max={100} format={(v) => `${v}%`} />
            {sys.load_average && <div className="caption-5 text-muted">load average {sys.load_average.join(" · ")}</div>}</Card>
          <Card className="p-4"><div className="flex items-center gap-2 caption-5 text-muted"><Database className="h-4 w-4 text-violet-600" />Memory</div>
            <div className="mt-1 flex items-baseline gap-2"><span className="heading-5">{memPct != null ? `${Math.round(memPct)}%` : "—"}</span><span className="caption-5 text-muted">{fmtBytes(c.mem_used)} of {fmtBytes(c.mem_total)} · RepoLens {fmtBytes(c.process_rss)}</span></div>
            <Meter value={memPct} label="Memory used" warn={80} bad={92} /><Spark data={h.map((p) => ({ v: p.mem_used != null && p.mem_total ? (p.mem_used / p.mem_total) * 100 : null }))} max={100} color="#7c3aed" format={(v) => `${Math.round(v)}%`} /></Card>
          <Card className="p-4"><div className="flex items-center gap-2 caption-5 text-muted"><Network className="h-4 w-4 text-sky-600" />Network</div>
            <div className="mt-1 body-6"><span className="heading-6">↓ {fmtRate(c.rx_bps)}</span> <span className="ml-2 heading-6">↑ {fmtRate(c.tx_bps)}</span></div>
            <div className="caption-5 text-muted">all interfaces on the server</div><Spark data={h.map((p) => ({ v: (p.rx_bps ?? 0) + (p.tx_bps ?? 0) }))} color="#0284c7" format={fmtRate} /></Card>
          <Card className="p-4"><div className="flex items-center gap-2 caption-5 text-muted"><Activity className="h-4 w-4 text-emerald-600" />API traffic</div>
            <div className="mt-1 flex items-baseline gap-2"><span className="heading-5">{c.rps}</span><span className="caption-5 text-muted">requests / s · p95 {c.p95_ms != null ? `${c.p95_ms} ms` : "—"}{c.error_rate > 0 ? ` · ${Math.round(c.error_rate * 100)}% errors` : ""}</span></div>
            <Spark data={h.map((p) => ({ v: p.rps }))} color="#059669" format={(v) => `${v}/s`} /><div className="caption-5 text-muted">{sys.threads != null ? `${sys.threads} threads` : ""}</div></Card>
        </div>)}
    </section>
  );
}
