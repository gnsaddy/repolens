import { Check, Copy } from "@phosphor-icons/react";
import { useState } from "react";
import { Link } from "react-router-dom";
import PublicLayout, { Points, REPO_URL, Section } from "@/components/PublicLayout";
import { ISSUES_URL } from "@/components/ReportIssue";
import { APP_VERSION } from "@/lib/version";

const COMPOSE_URL = "https://raw.githubusercontent.com/gnsaddy/repolens/main/docker-compose.release.yml";
const link = "text-l-link hover:underline";

/** A command to copy. The button says what happened, and the text stays selectable if the browser refuses to copy. */
function Command({ label, text }: { label: string; text: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setState("done"); } catch { setState("failed"); }
    setTimeout(() => setState("idle"), 2500);
  };
  return (
    <div className="overflow-hidden rounded-2xl border border-l-line bg-l-card">
      <div className="flex items-center justify-between gap-3 border-b border-l-line bg-l-sunk px-4 py-2">
        <span className="caption-4 text-l-muted">{label}</span>
        <button type="button" onClick={copy} aria-label={`Copy: ${label}`}
          className="button-xsm inline-flex items-center gap-2 rounded-lg px-2 py-1 text-l-link transition-colors duration-300 ease-land hover:bg-l-card active:scale-[0.98]">
          {state === "done" ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}{state === "done" ? "Copied" : state === "failed" ? "Select and copy" : "Copy"}
        </button>
      </div>
      <pre className="overflow-x-auto px-4 py-3 font-mono caption-1 text-l-text"><code>{text}</code></pre>
    </div>
  );
}

function Step({ n, title, children }: { n: number; title: string; children?: React.ReactNode }) {
  return (
    <li className="flex gap-4">
      <span className="title-4 grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-l-line bg-l-sunk text-l-text" aria-hidden>{n}</span>
      <div className="min-w-0 flex-1 space-y-3"><p className="title-3 text-l-text">{title}</p>{children}</div>
    </li>
  );
}

export default function Install() {
  return (
    <PublicLayout title="Install RepoLens AI" intro="There is no hosted version and no account with us. RepoLens runs on your own computer or server, so your code stays there. Pick the way that fits, and you can be signed in within a few minutes.">
      <Section id="before" title="Before you start">
        <Points items={[
          <>Nothing is installed for you in the cloud. The steps below run the whole app on a machine you control.</>,
          <>You do not need an AI model, an account or a key to begin. Search, the graph and git history work without one. Add a model later under Settings for written answers.</>,
          <>This page is for {APP_VERSION}. Docker is the shortest way; the other two are for developers and for teams.</>,
        ]} />
      </Section>

      <Section id="docker" title="Option 1: Docker, the shortest way">
        <p>You need Docker Desktop, or Docker Engine with Compose. No clone and no build.</p>
        <ol className="space-y-6">
          <Step n={1} title="Download the compose file">
            <Command label="macOS and Linux" text={`curl -O ${COMPOSE_URL}`} />
            <Command label="Windows PowerShell" text={`curl.exe -O ${COMPOSE_URL}`} />
          </Step>
          <Step n={2} title="Start it">
            <Command label="Any system" text="docker compose -f docker-compose.release.yml up -d" />
          </Step>
          <Step n={3} title="Open it and create a workspace">
            <p>Go to <b>http://localhost:8080</b>. The first person to sign up becomes the admin.</p>
          </Step>
        </ol>
        <p>To stop it, run the command below. Your data is kept. Add <code className="font-mono">-v</code> only if you want it deleted too.</p>
        <Command label="Stop with Docker" text="docker compose -f docker-compose.release.yml down" />
        <p>To pick another release, set <code className="font-mono">REPOLENS_VERSION</code>, for example to 0.2.6, before the start command.</p>
      </Section>

      <Section id="clone" title="Option 2: From a clone, without Docker">
        <p>You need Python 3.11 or newer, Node 20 or newer, git and curl. On Windows, run this inside WSL. It uses SQLite, so it suits one person trying it out.</p>
        <ol className="space-y-6">
          <Step n={1} title="Get the code and start it">
            <Command label="macOS, Linux and WSL" text={`git clone ${REPO_URL}.git\ncd repolens\n./run-local.sh`} />
            <p>The first run installs what it needs, then starts the API and the web app.</p>
          </Step>
          <Step n={2} title="Open it">
            <p>Go to <b>http://127.0.0.1:5173</b> and create a workspace.</p>
          </Step>
        </ol>
        <Command label="Stop the local run" text="./run-local.sh stop" />
      </Section>

      <Section id="server" title="Option 3: Kubernetes or a shared server">
        <p>For a team, run it on a server with PostgreSQL. The repository has Kubernetes files in <code className="font-mono">deploy/k8s</code>. Set your host name, then run these. The first command creates the passwords and keys, and changes nothing that is already set.</p>
        <Command label="From a clone" text={"deploy/k8s/create-secret.sh\nkubectl apply -k deploy/k8s"} />
        <p>These files have not yet been tried on a real cluster for this release, so expect to adjust them. The <a className={link} href={`${REPO_URL}/blob/main/docs/operations.md`} target="_blank" rel="noopener noreferrer">operations guide</a> covers HTTPS, backups, upgrades and Argo CD.</p>
      </Section>

      <Section id="after" title="Once it is running">
        <Points items={[
          <><b>Add a repository</b> from Repositories, by its Git address or from a folder. With Docker, put local repositories in <code className="font-mono">./data/local-repos</code> next to the compose file; they appear inside the app at <code className="font-mono">/mnt/repos</code>.</>,
          <><b>Connect a model</b> under Settings if you want written answers. A model running on your own machine, such as Ollama or LM Studio, works too.</>,
          <><b>Connect GitHub</b> under Settings to sync pull requests and let the agent review them.</>,
          <>Read the <a className={link} href={`${REPO_URL}/blob/main/docs/guide/README.md`} target="_blank" rel="noopener noreferrer">user guide</a>, which has one page for each feature.</>,
        ]} />
      </Section>

      <Section id="shared" title="Before you share it with a team">
        <Points items={[
          <>Out of the box it runs in production mode with nothing to configure: Docker makes the sign in secret and the encryption key on first start and keeps them in the <code className="font-mono">secrets</code> volume, so back that volume up. To choose your own, set the secrets listed in <a className={link} href={`${REPO_URL}/blob/main/.env.example`} target="_blank" rel="noopener noreferrer">.env.example</a>.</>,
          <>Put HTTPS in front of it. The operations guide shows how with your own certificate, cert-manager or Caddy.</>,
          <>Read what can leave your server on the <Link className={link} to="/security#data">Security page</Link>.</>,
        ]} />
      </Section>

      <Section id="help" title="Stuck?">
        <p>Tell us what you ran and what you saw. <a className={link} href={`${ISSUES_URL}/new/choose`} target="_blank" rel="noopener noreferrer">Open an issue</a>, and leave out private code and secrets because issues are public.</p>
      </Section>
    </PublicLayout>
  );
}
