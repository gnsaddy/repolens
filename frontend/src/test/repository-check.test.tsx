import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "@/lib/auth";
import Repositories from "@/pages/Repositories";

const json = (b: unknown) => Promise.resolve(new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } }));
const base = { id: "r1", name: "orders", source: "git", url: "https://github.com/acme/orders", default_branch: "main", indexed_sha: "a".repeat(40), status: "ready", file_count: 3, chunk_count: 9,
  updated_at: new Date().toISOString(), last_checked_at: new Date(Date.now() - 2 * 3600 * 1000).toISOString(), check_error: null, auto_check_hours: 24 };

function show(repo: object) {
  vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const u = String(input);
    if (u.endsWith("/auth/me")) return json({ id: "1", email: "a@b.io", name: "A", role: "viewer", org_id: "o" });
    if (u.endsWith("/repositories")) return json([repo]);
    if (u.includes("/github/connection")) return json({ connected: false });
    return json([]);
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><MemoryRouter><Repositories /></MemoryRouter></AuthProvider></QueryClientProvider>);
}

beforeEach(() => localStorage.setItem("repolens.token", "tok"));
afterEach(() => vi.restoreAllMocks());

describe("the check for changes on a repository card", () => {
  it("shows that the last check failed, why, and marks the repository in the list", async () => {
    show({ ...base, check_error: "The saved access token for github.com was rejected." });
    expect(await screen.findByText(/The last check for changes failed \(2 h ago\), so this index may be out of date/)).toBeInTheDocument();
    expect(screen.getByText("The saved access token for github.com was rejected.")).toBeInTheDocument();
    expect(screen.getByText("check failed")).toBeInTheDocument();
    expect(screen.queryByText(/Last checked:/)).not.toBeInTheDocument();
  });

  it("shows when it was last checked and the schedule once a check works again", async () => {
    show(base);
    expect(await screen.findByText(/every 24 hours, first 15 minutes after the server starts \(a restart starts that wait again\).*Last checked: 2 h ago\./)).toBeInTheDocument();
    expect(screen.queryByText(/check for changes failed/)).not.toBeInTheDocument();
    expect(screen.queryByText("check failed")).not.toBeInTheDocument();
  });

  it("says when automatic checks are turned off", async () => {
    show({ ...base, auto_check_hours: 0, last_checked_at: null });
    expect(await screen.findByText(/Automatic checks for changes are turned off on this server\. No check is recorded yet\./)).toBeInTheDocument();
  });
});
