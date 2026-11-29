"use client";

import { useEffect, useRef, useState } from "react";
import type { GitHubSource, PullReview } from "./github-types";

export type DraftPrCandidate = Pick<GitHubSource, "base" | "sha" | "path" | "repository"> & {
  report: string;
  test: string;
  patch: string;
};

class GitHubRequestError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function requestGitHub<T>(body: object): Promise<T> {
  const response = await fetch("/api/github", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new GitHubRequestError(result.error || "GitHub is unavailable.", response.status);
  return result as T;
}

export function GitHubDraftPr({ candidate, source, onSource, busy }: {
  candidate: DraftPrCandidate | null;
  source: GitHubSource | null;
  onSource: (source: GitHubSource | null) => void;
  busy: boolean;
}) {
  const [account, setAccount] = useState<{ login: string; repository: string }>();
  const [base, setBase] = useState("");
  const [path, setPath] = useState("");
  const [issue, setIssue] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [url, setUrl] = useState("");
  const [review, setReview] = useState<{ details: PullReview; candidate: DraftPrCandidate; issue: string }>();
  const currentReview = review?.candidate === candidate ? review : undefined;
  const dialog = useRef<HTMLDialogElement>(null);
  const reviewTrigger = useRef<HTMLButtonElement>(null);
  const success = useRef<HTMLAnchorElement>(null);
  const actionInProgress = useRef(false);

  useEffect(() => {
    if (!currentReview) dialog.current?.close();
  }, [currentReview]);

  async function perform(action: () => Promise<void>) {
    if (actionInProgress.current || busy) return;
    actionInProgress.current = true;
    setPending(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      if (failure instanceof GitHubRequestError && failure.status === 401) setAccount(undefined);
      setError(failure instanceof Error ? failure.message : "GitHub is unavailable.");
    } finally {
      actionInProgress.current = false;
      setPending(false);
    }
  }

  return (
    <div className="github-draft flow compact">
      <div className="flow compact">
        {!account && <div className="actions">
          <a className="button" href="/api/github/auth?start=1" target="_blank" rel="noopener noreferrer">Sign in with GitHub (new tab)</a>
          <button type="button" disabled={busy || pending} onClick={() => void perform(async () => {
            const status = await requestGitHub<{ login: string; repository: string; base: string }>({ action: "status" });
            setAccount(status);
            setBase((value) => value || status.base);
          })}>Check GitHub access</button>
        </div>}
        {account && (
          <>
            <p>Signed in as <strong>{account.login}</strong> for <strong>{account.repository}</strong>.</p>
            <div className="field">
              <label htmlFor="github-base">Base branch</label>
              <input id="github-base" value={base} onChange={(event) => setBase(event.target.value)} disabled={busy || pending} />
              <label htmlFor="github-file">File path</label>
              <input id="github-file" placeholder="src/checkout.ts" value={path} onChange={(event) => setPath(event.target.value)} disabled={busy || pending} />
              <label htmlFor="github-issue">GitHub issue URL (optional)</label>
              <input id="github-issue" type="url" value={issue} onChange={(event) => setIssue(event.target.value)} disabled={pending} />
            </div>
            <div className="actions">
              <button type="button" disabled={busy || pending || !base.trim() || !path.trim()} onClick={() => void perform(async () => {
                const fetched = await requestGitHub<GitHubSource>({ action: "fetch", base: base.trim(), path: path.trim() });
                setUrl("");
                onSource(fetched);
              })}>Fetch GitHub file</button>
              {source && <button type="button" disabled={busy || pending} onClick={() => onSource(null)}>Clear fetched file</button>}
            </div>
          </>
        )}
        {source && <p role="status">Using <code>{source.path}</code> from <strong>{source.repository}</strong> on <code>{source.base}</code> at <code>{source.sha.slice(0, 8)}</code>. Choose Suggest a fix to review it before sending.</p>}
        {account && candidate && source?.base === base.trim() && source.path === path.trim() && !url && (
          <button type="button" ref={reviewTrigger} disabled={pending || busy} onClick={() => void perform(async () => {
            const details = await requestGitHub<PullReview>({ ...candidate, issue, action: "review" });
            setReview({ details, candidate, issue });
            requestAnimationFrame(() => dialog.current?.showModal());
          })}>Review draft PR</button>
        )}
        {pending && <p role="status">Working with GitHub…</p>}
        {error && !currentReview && <p role="alert">{error}</p>}
        {url && <a ref={success} href={url} target="_blank" rel="noopener noreferrer">View draft pull request on GitHub</a>}
      </div>
      <dialog className="cloud-review github-pr-dialog" ref={dialog} aria-labelledby="github-pr-heading"
        onCancel={(event) => { if (actionInProgress.current) event.preventDefault(); }}
        onClose={() => { setReview(undefined); setError(""); (success.current ?? reviewTrigger.current)?.focus(); }}>
        <div className="panel-header"><h3 id="github-pr-heading">Review draft pull request</h3></div>
        {currentReview && (
          <>
            <div className="panel-body flow github-pr-content" tabIndex={0}>
              <p><strong>{currentReview.details.repository}</strong> · base <code>{currentReview.details.base}</code></p>
              <p>Base commit <code>{currentReview.details.sha}</code></p>
              <p><strong>{currentReview.details.title}</strong></p>
              <h4 id="github-pr-description">PR description</h4>
              <pre className="source-preview" tabIndex={0} aria-labelledby="github-pr-description">{currentReview.details.description}</pre>
              <h4 id="github-pr-diff">Exact patch</h4>
              <pre className="source-preview" tabIndex={0} aria-labelledby="github-pr-diff">{currentReview.details.diff}</pre>
              {error && <p role="alert">{error}</p>}
            </div>
            <div className="actions review-footer">
              <button type="button" autoFocus disabled={pending} onClick={() => dialog.current?.close()}>Cancel</button>
              <button type="button" className="primary" disabled={pending} onClick={() => void perform(async () => {
                const result = await requestGitHub<{ url: string }>({
                  ...currentReview.candidate, issue: currentReview.issue, proof: currentReview.details.proof, action: "open",
                });
                setUrl(result.url);
                dialog.current?.close();
              })}>{pending ? "Opening draft PR…" : "Open draft PR"}</button>
            </div>
          </>
        )}
      </dialog>
    </div>
  );
}
