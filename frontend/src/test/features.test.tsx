import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FeedbackProvider } from "@/components/feedback";
import { AuthProvider } from "@/lib/auth";
import type { FeatureDraft, FeatureDraftView } from "@/lib/api";
import FeaturesPage from "@/pages/Features";

const json = (b: unknown, status = 200) => Promise.resolve(new Response(b === null ? null : JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } }));
beforeEach(() => localStorage.setItem("repolens.token", "tok"));
afterEach(() => vi.restoreAllMocks());

const me = (role = "member") => ({ id: "1", email: "sam@acme.io", name: "Sam", role, org_id: "o", auth_source: "password" });
const repos = [{ id: "a", name: "shop", source: "git", status: "ready" }, { id: "h", name: "handbook", source: "docs", status: "ready" }, { id: "n", name: "new-repo", source: "git", status: "indexing" }, { id: "b", name: "billing", source: "git", status: "ready" }];
const tokens = { calls: 1, input_tokens: 2000, output_tokens: 300, cost: 0.0105 };
const short: FeatureDraft = { id: "d1", title: "Add a discount", status: "drafted", repo: "shop", repo_id: "a", created_at: new Date().toISOString(), ok: true, tokens, shared: false, mine: true, author_name: "sam" };
const full: FeatureDraftView = {
  ...short, request: "Add a discount", spec: "Add an optional percentage.", base_sha: "abcdef123456", model: "claude-sonnet-5-5", error: "",
  impact: [{ file: "app/pricing.py", dependants: 2, repos: ["billing"], hidden: 1, examples: ["billing: invoices.py:total"] }],
  diff: "+def compute_total(items, discount=0):", new_files: [{ path: "tests/test_discount.py", content: "x", test: true }],
  related: [], related_hidden: 0, context: { facts: [], files: [], hidden: 0 },
  review: { ok: false, errors: 1, warnings: 1, note: "Read, not run: nothing was executed, so behaviour is not proved.",
    findings: [{ level: "error", file: "app/bad.py", message: "Would not parse: line 1" }, { level: "warn", file: "", message: "The draft adds no tests." }] },
  pr_title: "Add a discount", pr_body: "Adds an optional percentage.", note: "A draft is text only. Nothing was applied, branched or pushed. Copy it where you want it and test it.",
};

function open(opts: { role?: string; drafts?: FeatureDraft[]; fail?: string; reuse?: boolean; theirs?: boolean; extra?: number; draft?: Partial<FeatureDraftView>; at?: string } = {}) {
  const calls: { url: string; method: string; body?: Record<string, unknown> }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const url = String(input), method = init?.method ?? "GET";
    if (method !== "GET") calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (url.endsWith("/auth/me")) return json(me(opts.role));
    if (url.endsWith("/repositories")) return json([...repos, ...Array.from({ length: opts.extra ?? 0 }, (_, i) => ({ id: `x${i}`, name: `extra-${i}`, source: "git", status: "ready" }))]);
    if (url.endsWith("/features") && method === "POST") return opts.fail ? json({ detail: opts.fail }, 409) : json({ ...full, reused: opts.reuse && !JSON.parse(String(init?.body)).fresh }, 201);
    if (url.endsWith("/features")) return json({ drafts: opts.drafts ?? [opts.theirs ? { ...short, mine: false, shared: true, author_name: "ann" } : short] });
    if (url.includes("/features/d1") && method === "DELETE") return json(null, 204);
    if (url.includes("/features/d1") && method === "PATCH") return json({ ...full, shared: JSON.parse(String(init?.body)).shared });
    if (/\/features\/d\d+$/.test(url)) return json(opts.draft ? { ...full, ...opts.draft } : opts.theirs ? { ...full, mine: false, shared: true, author_name: "ann" } : full);
    return json({});
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><FeedbackProvider><MemoryRouter initialEntries={[opts.at ?? "/features"]}><FeaturesPage /></MemoryRouter></FeedbackProvider></AuthProvider></QueryClientProvider>);
  return calls;
}

const DRAFTS = "/features?tab=drafts";
const part = async (name: RegExp | string) => userEvent.click(await screen.findByRole("tab", { name }));

describe("Build a feature", () => {
  it("offers only indexed code repositories, and sends the request for a draft", async () => {
    const calls = open();
    const select = await screen.findByLabelText("Repository");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(2));
    expect(within(select).getByRole("option", { name: "shop" })).toBeInTheDocument();
    expect(within(select).queryByRole("option", { name: "handbook" })).toBeNull();
    expect(within(select).queryByRole("option", { name: "new-repo" })).toBeNull();
    const go = screen.getByRole("button", { name: /Draft the feature/ });
    expect(go).toBeDisabled();
    await userEvent.type(screen.getByLabelText("What should it do?"), "Add a discount to the order total");
    await userEvent.click(go);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/features") && c.body?.repo_id === "a" && c.body?.request === "Add a discount to the order total")).toBe(true));
    expect(await screen.findByLabelText("Tokens used")).toHaveTextContent("2.0k in, 300 out, 1 call, about $0.0105");
  });

  it("shows the impact, the review with its limits, the change and the pull request text", async () => {
    open({ at: DRAFTS });
    await userEvent.click(await screen.findByRole("button", { name: /^Add a discount/ }));
    await part("What it affects");
    const impact = await screen.findByLabelText("Impact");
    expect(impact).toHaveTextContent("app/pricing.py is used by 2 places in billing and 1 you cannot access");
    await part(/^Checks/);
    const review = screen.getByLabelText("Review");
    expect(review).toHaveTextContent("1 error");
    expect(review).toHaveTextContent("Would not parse: line 1");
    expect(review).toHaveTextContent("Read, not run");
    await part("Code change");
    expect(screen.getByLabelText("Change")).toHaveTextContent("+def compute_total(items, discount=0):");
    expect(screen.getByLabelText("Change")).toHaveTextContent("tests/test_discount.py (test)");
    await part("Pull request text");
    expect(screen.getByLabelText("Pull request text")).toHaveTextContent("Adds an optional percentage.");
    expect(screen.getByLabelText("Draft summary")).toHaveTextContent("Nothing was applied, branched or pushed");
  });

  it("says when an earlier draft was reused at no cost, and can ask the model again", async () => {
    const calls = open({ reuse: true });
    await userEvent.type(await screen.findByLabelText("What should it do?"), "Add a discount to the order total");
    await userEvent.click(screen.getByRole("button", { name: /Draft the feature/ }));
    expect(await screen.findByText(/no tokens were used/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Draft again anyway" }));
    await waitFor(() => expect(calls.filter((c) => c.url.endsWith("/features")).map((c) => c.body?.fresh)).toEqual([false, true]));
  });

  it("says why a draft could not be made", async () => {
    open({ fail: "Build a feature needs a language model. Add a provider and key under Settings first." });
    await userEvent.type(await screen.findByLabelText("What should it do?"), "Add a discount to the order total");
    await userEvent.click(screen.getByRole("button", { name: /Draft the feature/ }));
    expect(await screen.findByText(/needs a language model/)).toBeInTheDocument();
  });

  it("deletes a draft after asking", async () => {
    const calls = open({ at: DRAFTS });
    await userEvent.click(await screen.findByRole("button", { name: /^Add a discount/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete draft" }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url.endsWith("/features/d1"))).toBe(true));
  });

  it("shares a draft with the workspace and makes it private again", async () => {
    const calls = open({ at: DRAFTS });
    await userEvent.click(await screen.findByRole("button", { name: /^Add a discount/ }));
    expect(await screen.findByText("private to you")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Share with workspace/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && c.url.endsWith("/features/d1") && c.body?.shared === true)).toBe(true));
    expect(await screen.findByText("shared by you")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Make private/ }));
    await waitFor(() => expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body?.shared)).toEqual([true, false]));
  });

  it("deletes a draft from the list too, after asking", async () => {
    const calls = open({ at: DRAFTS });
    await userEvent.click(await screen.findByRole("button", { name: "Delete Add a discount" }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url.endsWith("/features/d1"))).toBe(true));
  });

  it("shows who shared a draft and offers the reader no share or delete", async () => {
    open({ theirs: true, at: DRAFTS });
    const item = await screen.findByRole("button", { name: /^Add a discount/ });
    expect(item).toHaveTextContent("ann");
    expect(item).toHaveTextContent("shared");
    expect(screen.queryByRole("button", { name: /^Delete / })).toBeNull();
    await userEvent.click(item);
    await screen.findByLabelText("Plan");
    expect(screen.getByText("shared by ann")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Share with workspace|Make private/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete draft" })).toBeNull();
  });

  it("lets a viewer read drafts but not make or delete them", async () => {
    open({ role: "viewer", theirs: true, at: DRAFTS });
    await userEvent.click(await screen.findByRole("button", { name: /^Add a discount/ }));
    await screen.findByLabelText("Plan");
    expect(screen.queryByRole("button", { name: /Draft the feature/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete draft" })).toBeNull();
  });
  it("offers the other indexed repositories to show read only, never the chosen one, and sends the ticked ones", async () => {
    const calls = open();
    const group = await screen.findByRole("group", { name: "Other repositories" });
    expect(within(group).getByLabelText("billing")).not.toBeChecked();
    expect(within(group).queryByLabelText("shop")).toBeNull();
    expect(group).toHaveTextContent("never change them");
    const summary = within(group).getByLabelText("Choose other repositories");
    expect(summary).toHaveTextContent("None");
    await userEvent.click(summary);
    await userEvent.click(within(group).getByLabelText("billing"));
    expect(summary).toHaveTextContent("billing");
    expect(summary).toHaveTextContent("1 of 4 max");
    await userEvent.type(screen.getByLabelText("What should it do?"), "Add a discount to the order total");
    await userEvent.click(screen.getByRole("button", { name: /Draft the feature/ }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/features") && JSON.stringify(c.body?.related_repo_ids) === '["b"]')).toBe(true));
    await screen.findByLabelText("Plan");  // sending shows the draft; the form is as it was when you go back
    await part("New feature");
    await userEvent.selectOptions(screen.getByLabelText("Repository"), "b");  // billing is now the main one: it leaves the list
    const again = await screen.findByRole("group", { name: "Other repositories" });
    expect(within(again).queryByLabelText("billing")).toBeNull();
    expect(within(again).getByLabelText("shop")).not.toBeChecked();
  });

  it("allows at most four other repositories", async () => {
    open({ extra: 4 });
    const group = await screen.findByRole("group", { name: "Other repositories" });
    for (const name of ["billing", "extra-0", "extra-1", "extra-2"]) await userEvent.click(within(group).getByLabelText(name));
    expect(within(group).getByLabelText("extra-3")).toBeDisabled();
    expect(within(group).getByLabelText("extra-2")).toBeEnabled();
  });

  it("shows what the model knew about other repositories, and counts what it cannot show", async () => {
    open({
      at: DRAFTS,
      draft: {
        related: [{ id: "b", name: "billing" }], related_hidden: 1,
        context: {
          facts: [{ direction: "used_by", path: "app/pricing.py", repo: "billing", repo_id: "b", from: "billing/invoice.py:total", to: "app/pricing.py:compute_total", kind: "import", trust: "fact", evidence: "total calls compute_total, imported with `from pricing import compute_total`" },
            { direction: "uses", path: "app/pricing.py", repo: "tax-lib", repo_id: "t", from: "app/pricing.py:tax", to: "tax/core.py:rate", kind: "import", trust: "fact", evidence: "" }],
          files: [{ repo: "billing", repo_id: "b", path: "billing/invoice.py", why: "linked to app/pricing.py" }], hidden: 2,
        },
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: /^Add a discount/ }));
    await part("What it affects");
    const card = await screen.findByLabelText("Context");
    expect(card).toHaveTextContent("Code shown read only from: billing.");
    expect(card).toHaveTextContent("1 more repository was used that you cannot access.");
    expect(card).toHaveTextContent("billing: billing/invoice.py linked to app/pricing.py");
    expect(card).toHaveTextContent("app/pricing.py is used by billing");
    expect(card).toHaveTextContent("app/pricing.py depends on tax-lib");
    expect(card).toHaveTextContent("total calls compute_total, imported with `from pricing import compute_total`");
    expect(card).toHaveTextContent("2 more links involve repositories you cannot access; they are not described.");
  });

  it("says so when no other repository was involved", async () => {
    open({ at: DRAFTS });
    await userEvent.click(await screen.findByRole("button", { name: /^Add a discount/ }));
    await part("What it affects");
    expect(await screen.findByLabelText("Context")).toHaveTextContent("The model saw only this repository's code");
  });

  it("starts with one question and says what comes back, with no old drafts in the way", async () => {
    open();
    expect(await screen.findByText("What do you want to build?")).toBeInTheDocument();
    expect(screen.getByLabelText("What you get")).toHaveTextContent("Pull request text");
    expect(screen.queryByLabelText("Drafts")).toBeNull();
  });

  it("says first whether the draft needs work, and shows one part at a time", async () => {
    open({ at: DRAFTS });
    const summary = await screen.findByLabelText("Draft summary");
    expect(summary).toHaveTextContent("Needs work: the checks found 1 error.");
    expect(screen.getByLabelText("Plan")).toHaveTextContent("Add an optional percentage.");
    expect(screen.queryByLabelText("Change")).toBeNull();
    await userEvent.click(within(summary).getByRole("button", { name: "See what is wrong" }));
    expect(screen.getByLabelText("Review")).toHaveTextContent("Would not parse: line 1");
    expect(screen.queryByLabelText("Plan")).toBeNull();
  });

  it("does not call a draft proven when the checks found no error", async () => {
    open({ at: DRAFTS, draft: { review: { ...full.review, ok: true, errors: 0 } } });
    expect(await screen.findByLabelText("Draft summary")).toHaveTextContent("No errors found by reading it. It has not been run.");
  });

  const broken: Partial<FeatureDraftView> = { status: "failed", ok: null, error: "The AI model is busy (503).", request: "Add a discount\nwith validation", related: [{ id: "b", name: "billing" }] };

  it("shows what a failed draft asked for and tries it again with the same settings", async () => {
    const calls = open({ at: DRAFTS, drafts: [{ ...short, status: "failed", ok: null }], draft: broken });
    await part("Failed (1)");  // the newest failure is already open
    expect(await screen.findByLabelText("What you asked for")).toHaveTextContent("with validation");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ repo_id: "a", request: "Add a discount\nwith validation", fresh: true, related_repo_ids: ["b"] }));
  });

  it("says why when trying again fails too", async () => {
    open({ at: DRAFTS, drafts: [{ ...short, status: "failed", ok: null }], draft: broken, fail: "The model quota is used up." });
    await part("Failed (1)");  // the newest failure is already open
    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/quota is used up/)).toBeInTheDocument();
  });

  it("lets a viewer read what failed but not try it again", async () => {
    open({ role: "viewer", at: DRAFTS, drafts: [{ ...short, status: "failed", ok: null, mine: false, shared: true }], draft: { ...broken, mine: false, shared: true } });
    await part("Failed (1)");  // the newest failure is already open
    await screen.findByLabelText("What you asked for");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("keeps failed drafts on their own tab, and says when one was made later after all", async () => {
    const before = new Date(Date.now() - 3_600_000).toISOString();
    open({ at: DRAFTS, drafts: [short, { ...short, id: "d9", title: "Broken try", status: "failed", ok: null }, { ...short, id: "d8", status: "failed", ok: null, created_at: before }] });
    const list = await screen.findByLabelText("Drafts");
    expect(screen.getByRole("tab", { name: "Drafts (1)" })).toBeInTheDocument();
    expect(list).not.toHaveTextContent("Broken try");
    await part("Failed (2)");
    const broken = await screen.findByLabelText("Failed drafts");
    expect(broken).toHaveTextContent("Broken try");
    expect(within(broken).getAllByText("a later draft with this title was made")).toHaveLength(1);
  });

  it("has no Failed tab when nothing failed", async () => {
    open({ at: DRAFTS });
    await screen.findByLabelText("Drafts");
    expect(screen.queryByRole("tab", { name: /Failed/ })).toBeNull();
  });
});
