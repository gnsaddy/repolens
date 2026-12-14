import type { ReactNode } from "react";
import { ErrorNote } from "@/components/ui";

/** Under something that failed: what was asked, and how to ask it again without typing it. */
export default function TryAgain({ request, error, children }: { request: string; error?: unknown; children?: ReactNode }) {
  return (
    <section aria-label="What you asked for" className="mt-3 space-y-2">
      <h4 className="caption-4 text-muted">What was asked</h4>
      <p className="max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 body-6">{request}</p>
      {children}
      <ErrorNote error={error} />
    </section>
  );
}
