import { appendFileSync, writeFileSync } from "node:fs";
import { compare, hash } from "./compare.mjs";
import { webhookPath, webhookTest } from "./webhook-contract.mjs";

// Only run reviewed demo code. Node permissions alone are not a security boundary.
export const baselineDigest = "113122cbb7bb01119b49ec44d2493a737fcf90f7ee090614654ea0d3aa6dacef";
export const reviewedDigest = "bc2bd8be81c52ffa7e2f2a1b495574086a33fca22b33a00badfc68829dbcd05b";

export function matchesRevision(pr, target) {
  return pr.state === "open" && pr.number === target.number &&
    pr.base.repo.id === target.repository && pr.head.repo?.id === target.repository &&
    pr.base.ref === "demo/duplicate-webhook" && pr.base.sha === target.base &&
    pr.head.sha === target.head;
}

export function verify(original, candidate, test) {
  if (hash(original) !== baselineDigest ||
      ![baselineDigest, reviewedDigest].includes(hash(candidate))) {
    return { status: "inconclusive", reason: "Unsupported demo source" };
  }
  return compare(original, candidate, test);
}

async function main() {
  const env = process.env;
  const target = { repository: Number(env.GITHUB_REPOSITORY_ID), number: Number(env.PR),
    base: env.BASE, head: env.HEAD_SHA };
  const evidence = { version: 1, ...target, workflowSha: env.GITHUB_SHA,
    run: env.GITHUB_RUN_ID, attempt: env.GITHUB_RUN_ATTEMPT, testPath: webhookTest.path };
  async function api(path) {
    const response = await fetch("https://api.github.com/repos/" + env.GITHUB_REPOSITORY + path, {
      headers: { Authorization: "Bearer " + env.GH_TOKEN }, redirect: "error",
      signal: AbortSignal.timeout(15000),
    });
    if (!response.ok) throw Error("GitHub HTTP " + response.status);
    return response.json();
  }
  async function file(path, sha) {
    const entry = await api("/contents/" + path + "?ref=" + sha);
    if (entry.type !== "file" || entry.encoding !== "base64" || entry.size > 24000) throw Error("Invalid file");
    return Buffer.from(entry.content, "base64");
  }
  const current = async () => matchesRevision(await api("/pulls/" + target.number), target);
  let result = { status: "inconclusive" };
  try {
    if (!Number.isSafeInteger(target.number) || target.number < 1 ||
        ![target.base, target.head].every(id => /^[a-f0-9]{40}$/.test(id))) throw Error("Invalid revision");
    if (!(await current())) {
      result = { status: "outdated" };
    } else {
      const [original, candidate, test] = await Promise.all([
        file(webhookPath, target.base), file(webhookPath, target.head), file(webhookTest.path, target.head),
      ]);
      const comparison = verify(original, candidate, test);
      result = await current() ? comparison : { status: "outdated" };
    }
  } catch {
    console.error("Could not validate the PR and its files.");
  }
  const body = JSON.stringify({ ...evidence, ...result }, null, 2);
  writeFileSync("verify-fix-evidence.json", body);
  appendFileSync(env.GITHUB_STEP_SUMMARY, "## Verify Fix · " + result.status + "\n\n    " +
    body.replaceAll("\n", "\n    ") + "\n");
  if (result.status !== "verified") process.exitCode = 1;
}

if (import.meta.main) await main();
