import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export interface TabItem<K extends string> {
  key: K;
  label: ReactNode;
  icon?: React.ElementType;
}

/** One part of a page at a time. */
export default function Tabs<K extends string>({ label, items, value, onChange }: { label: string; items: TabItem<K>[]; value: K; onChange: (key: K) => void }) {
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-line">
      {items.map(({ key, label: text, icon: Icon }) => (
        <button key={key} type="button" role="tab" aria-selected={value === key} onClick={() => onChange(key)}
          className={cn("-mb-px flex shrink-0 items-center gap-2 border-b-2 px-4 py-3 body-6", value === key ? "border-brand font-medium text-brand" : "border-transparent text-muted hover:text-ink")}>
          {Icon && <Icon className="h-4 w-4" aria-hidden />}{text}
        </button>))}
    </div>
  );
}
