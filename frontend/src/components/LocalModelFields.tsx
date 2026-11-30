import { selectCls } from "@/components/ConnectionCard";
import { Input, Label } from "@/components/ui";

/** The choice in the provider list for a model on your own hardware. On the server it is an OpenAI compatible one. */
export const LOCAL = "local";
export const LOCAL_LABEL = "Local model (Ollama, LM Studio)";
export const apiProvider = (choice: string) => (choice === LOCAL ? "openai" : choice);

const SERVERS = [
  ["ollama", "Ollama", "http://localhost:11434/v1"],
  ["lmstudio", "LM Studio", "http://localhost:1234/v1"],
  ["other", "Other (vLLM, llama.cpp and the like)", ""],
] as const;
export const DEFAULT_LOCAL_URL: string = SERVERS[0][2];

export const LOCAL_KEY_HELP = "Leave empty unless your server asks for a key. A key saved for another service is never sent to it.";

/** Which local server, and its address as the RepoLens server reaches it. */
export function LocalServerPicker({ url, onUrl }: { url: string; onUrl: (v: string) => void }) {
  const server = SERVERS.find(([, , u]) => u && u === url)?.[0] ?? "other";
  return (
    <>
      <label className="block"><Label>Model server</Label>
        <select className={selectCls} value={server} onChange={(e) => onUrl(SERVERS.find(([id]) => id === e.target.value)?.[2] ?? "")}>
          {SERVERS.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select></label>
      <label className="block"><Label>Server address</Label><Input aria-label="Server address" value={url} onChange={(e) => onUrl(e.target.value)} placeholder="http://localhost:8000/v1" /></label>
    </>
  );
}

export default function LocalModelFields({ url, onUrl }: { url: string; onUrl: (v: string) => void }) {
  return (
    <div className="space-y-3">
      <LocalServerPicker url={url} onUrl={onUrl} />
      <p className="rounded-lg bg-slate-50 p-3 caption-5 text-muted">
        Start the server and download a model there first (for example <code>ollama pull gemma3</code>). The address is the one the RepoLens server uses: if RepoLens runs in Docker, use <code>host.docker.internal</code> in place of <code>localhost</code>. In production, whoever runs RepoLens must also allow the address in <code>REPOLENS_LOCAL_MODEL_HOSTS</code>. Small models can give weaker investigations and reviews than large hosted ones.
      </p>
    </div>
  );
}
