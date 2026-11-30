import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FeedbackProvider } from "@/components/feedback";
import SearchModelCard from "@/components/SearchModelCard";

const json = (b: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } }));
const server = { current: { provider: "hash", model: "local-hash-v1", dim: 256, source: "server", base_url: "" }, default: { model: "local-hash-v1", dim: 256 }, why_not: "", job: null };
const chosen = { ...server, current: { provider: "openai", model: "nomic-embed-text", dim: 768, source: "settings", base_url: "http://localhost:11434/v1" } };
const side = (model: string, top1: number) => ({ model, top1, top3: 0.5, top5: 0.75, mrr: 0.5, seconds: 12 });
const run = { id: "c1", status: "completed", cases: 4, error: null, started_at: "2026-11-30T00:00:00Z", finished_at: "2026-11-30T00:01:00Z",
  result: { cases: 4, current: side("local-hash-v1", 0.25), candidate: side("nomic-embed-text", 0.5), better: 2, worse: 1, same: 1, verdict: "nomic-embed-text did better on 2 of 4 bug fixes and worse on 1.", rows: [{ commit: "abc12345", report: "fix paging", current_rank: null, candidate_rank: 2 }], caveats: ["4 bug fix(es) is a small sample."] } };

afterEach(() => vi.restoreAllMocks());

function setup(state: unknown = server, over: { test?: unknown; list?: unknown } = {}) {
  const calls: { url: string; method: string; body?: Record<string, unknown> }[] = [];
  let compared = false;
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const u = String(input);
    const method = init?.method ?? "GET";
    calls.push({ url: u, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (u.endsWith("/settings/search-model/list")) return json(over.list ?? { ok: true, models: ["nomic-embed-text", "gemma3:4b"] });
    if (u.endsWith("/settings/search-model/test")) return json(over.test ?? { ok: true, dim: 768, ms: 90 });
    if (u.endsWith("/settings/search-model/switch")) return json({ ...server, job: { status: "running", target: "nomic-embed-text", done: 10, total: 4017 } }, 202);
    if (u.endsWith("/settings/search-model/reset")) return json(server, 202);
    if (u.endsWith("/settings/search-model")) return json(state);
    if (u.endsWith("/repositories")) return json([{ id: "r1", name: "shop", source: "git", status: "ready" }, { id: "d1", name: "handbook", source: "docs", status: "ready" }]);
    if (u.endsWith("/repositories/r1/measure/compare")) {
      if (method === "POST") { compared = true; return json(run, 202); }
      return json({ items: compared ? [run] : [], can_run: true });
    }
    return json({}, 404);
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><FeedbackProvider><MemoryRouter><SearchModelCard /></MemoryRouter></FeedbackProvider></QueryClientProvider>);
  return calls;
}

async function testAModel() {
  await userEvent.click(await screen.findByRole("button", { name: "Try a local search model" }));
  const d = within(screen.getByRole("dialog"));
  expect(d.getByLabelText("Server address")).toHaveValue("http://localhost:11434/v1");
  await userEvent.click(d.getByRole("button", { name: "List models" }));
  await userEvent.click(await d.findByRole("button", { name: "nomic-embed-text" }));
  await userEvent.click(d.getByRole("button", { name: "Test model" }));
  return d;
}

describe("Local search model", () => {
  it("lists, tests and compares before anything changes, then asks before using the model", async () => {
    const calls = setup();
    expect(await screen.findByText("local-hash-v1")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Return to the server default" })).toBeNull();
    const d = await testAModel();
    expect(await d.findByText("Works: 768 dimensions, two short texts in 90 ms")).toBeInTheDocument();
    expect(await d.findByRole("option", { name: "shop" })).toBeInTheDocument();
    expect(d.queryByRole("option", { name: "handbook" })).toBeNull(); // documents have no bug fixes to test
    await userEvent.click(d.getByRole("button", { name: "Run comparison" }));
    const result = within(await d.findByLabelText("Comparison result"));
    expect(result.getByText("nomic-embed-text did better on 2 of 4 bug fixes and worse on 1.")).toBeInTheDocument();
    expect(result.getByText("in use missed, tried #2")).toBeInTheDocument();
    expect(result.getByText("4 bug fix(es) is a small sample.")).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/switch"))).toBe(false);
    await userEvent.click(d.getByRole("button", { name: "Use this model" }));
    const confirm = within(screen.getByRole("alertdialog"));
    expect(confirm.getByText(/All search data on this server is made again/)).toBeInTheDocument();
    await userEvent.click(confirm.getByRole("button", { name: "Use this model" }));
    await waitFor(() => expect(calls.find((c) => c.url.endsWith("/switch"))?.body).toEqual({ base_url: "http://localhost:11434/v1", model: "nomic-embed-text" }));
    expect(await screen.findByText(/Making search data again with nomic-embed-text: 10 of 4,017/)).toBeInTheDocument();
  });

  it("a model that fails its test cannot be compared or used", async () => {
    setup(server, { test: { ok: false, error: "gemma3:4b did not return usable vectors. Is it an embedding model?" } });
    const d = await testAModel();
    expect(await d.findByText(/Is it an embedding model/)).toBeInTheDocument();
    expect(d.queryByRole("button", { name: "Run comparison" })).toBeNull();
    expect(d.queryByRole("button", { name: "Use this model" })).toBeNull();
  });

  it("shows why an address was refused", async () => {
    setup(server, { list: { ok: false, error: "Only a model server on this machine or your own network can be chosen here." } });
    await userEvent.click(await screen.findByRole("button", { name: "Try a local search model" }));
    const d = within(screen.getByRole("dialog"));
    await userEvent.click(d.getByRole("button", { name: "List models" }));
    expect(await d.findByRole("alert")).toHaveTextContent("your own network");
  });

  it("with a shared server it can be compared but not used, and says why", async () => {
    setup({ ...server, why_not: "This server has more than one workspace." });
    const d = await testAModel();
    expect(await d.findByRole("button", { name: "Run comparison" })).toBeInTheDocument();
    expect(d.queryByRole("button", { name: "Use this model" })).toBeNull();
    expect(d.getByText("This server has more than one workspace.")).toBeInTheDocument();
  });

  it("a chosen model can be returned to the server default after a confirmation", async () => {
    const calls = setup(chosen);
    await userEvent.click(await screen.findByRole("button", { name: "Return to the server default" }));
    expect(calls.some((c) => c.url.endsWith("/reset"))).toBe(false);
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Return to default" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/reset"))).toBe(true));
  });

  it("says that a failed change changed nothing", async () => {
    setup({ ...server, job: { status: "failed", target: "nomic-embed-text", error: "Could not connect to the search model server. Nothing was changed." } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing was changed.");
  });
});
