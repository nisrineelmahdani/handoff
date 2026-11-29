import { NextRequest } from "next/server";
import { validFixPath } from "../../suggested-fix";
import type { PullReview } from "../../github-types";
import { validateFilePatch } from "./patch";
import { authorize, config, digest, github, GitHubError, installationToken, seal, sessionName, unseal } from "./service";

const noCache = { "Cache-Control": "no-store" };
const oid = /^[a-f0-9]{40}$/;
type Commit = { sha: string; tree: { sha: string }; parents: { sha: string }[]; message: string };
type Proof = { purpose: "review"; user: number; repositoryId: number; hash: string; expires: number };
type TreeEntry = { path: string; type: string; mode: string; sha: string };
type Access = Awaited<ReturnType<typeof authorize>>;
type Ref = { object: { sha: string } };

function field(body: Record<string, unknown>, name: string, max: number) {
  const value = body[name];
  if (typeof value !== "string" || value.length > max) throw new GitHubError(`Invalid ${name}.`);
  return value;
}

function target(body: Record<string, unknown>) {
  const base = field(body, "base", 200);
  const path = field(body, "path", 240);
  if (!/^[\w./-]+$/.test(base) || base.startsWith("-") || base.includes("..") ||
      base.split("/").some((part) => !part || part.startsWith(".") || part.endsWith(".") || part.endsWith(".lock")) ||
      base.startsWith("handoff/") || !path || !validFixPath(path) || path !== path.trim()) {
    throw new GitHubError("Enter a base branch and a repository-relative file path.");
  }
  return { base, path };
}

const encodeRef = (ref: string) => ref.split("/").map(encodeURIComponent).join("/");
const branchRef = (repo: string, branch: string) => `${repo}/git/ref/heads/${encodeRef(branch)}`;
const baseRef = (token: string, repo: string, branch: string) => github<Ref>(token, branchRef(repo, branch));

async function requireCurrent(token: string, repo: string, base: string, sha: string) {
  if ((await baseRef(token, repo, base)).object.sha !== sha) {
    throw new GitHubError("The base branch moved. Fetch the file again and regenerate the patch.", 409);
  }
}

async function findFile(token: string, repo: string, sha: string, path: string) {
  const commit = await github<Commit>(token, `${repo}/git/commits/${sha}`);
  const parts = path.split("/");
  let treeSha = commit.tree.sha;
  for (const [index, part] of parts.entries()) {
    const { tree } = await github<{ tree: TreeEntry[] }>(token, `${repo}/git/trees/${treeSha}`);
    const entry = tree.find((item) => item.path === part);
    if (index === parts.length - 1) {
      if (entry?.type === "blob" && ["100644", "100755"].includes(entry.mode)) return { commit, entry };
      break;
    }
    if (entry?.type !== "tree") break;
    treeSha = entry.sha;
  }
  throw new GitHubError("Choose an existing regular file on the selected branch.", 404);
}

async function readFile(token: string, repo: string, sha: string, path: string) {
  const { commit, entry } = await findFile(token, repo, sha, path);
  const blob = await github<{ content: string; encoding: string; size: number }>(token, `${repo}/git/blobs/${entry.sha}`);
  if (blob.size > 24000 || blob.encoding !== "base64") throw new GitHubError("Choose a UTF-8 text file up to 24 KB.");
  const bytes = Buffer.from(blob.content, "base64");
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
  } catch {
    throw new GitHubError("Choose a UTF-8 text file up to 24 KB.");
  }
  if (!text.trim() || text.includes("\0") || text.replace(/\r\n/g, "").includes("\r") ||
      (text.includes("\r\n") && text.replace(/\r\n/g, "").includes("\n"))) {
    throw new GitHubError("Choose a nonempty text file with consistent line endings.");
  }
  return { commit, entry, text };
}

function issueLink(value: string) {
  if (!value.trim()) return "";
  let url: URL;
  try { url = new URL(value.trim()); } catch { throw new GitHubError("Enter a GitHub issue URL."); }
  const cleanPath = url.pathname.replace(/\/$/, "");
  const [, owner, repo, kind, number, extra] = cleanPath.split("/");
  if (url.origin !== "https://github.com" || url.username || url.password || kind !== "issues" ||
      extra !== undefined || !/^[1-9]\d*$/.test(number ?? "") || !/^[\w.-]+\/[\w.-]+$/.test(`${owner}/${repo}`)) {
    throw new GitHubError("Enter a GitHub issue URL.");
  }
  return `https://github.com/${owner}/${repo}/issues/${number}`;
}

async function prepare(access: Access, token: string, body: Record<string, unknown>, checkFresh: boolean) {
  const { base, path } = target(body);
  const sha = field(body, "sha", 40);
  if (!oid.test(sha)) throw new GitHubError("Fetch the file before reviewing a draft PR.");
  if (checkFresh) await requireCurrent(token, access.repo, base, sha);
  const report = field(body, "report", 40000).trim();
  const test = field(body, "test", 8000).trim();
  const issue = issueLink(field(body, "issue", 300));
  if (field(body, "repository", 240) !== access.repository.full_name) {
    throw new GitHubError("The installed repository changed. Fetch the file again.", 409);
  }
  if (!report || !test) throw new GitHubError("Include the reviewed report and proposed regression test.");
  const file = await readFile(token, access.repo, sha, path);
  let result: ReturnType<typeof validateFilePatch>;
  try { result = validateFilePatch(path, file.text, field(body, "patch", 160000)); }
  catch (error) { throw new GitHubError(error instanceof Error ? error.message : "The patch does not apply."); }
  const title = `Suggested fix for ${path}`.slice(0, 120);
  const description = `## Redacted issue report\n\n${report}\n\n## Proposed regression test\n\n${test}\n\nTest status: proposed, not run.${issue ? `\n\nRelated issue: ${issue}` : ""}\n`;
  const details = { repository: access.repository.full_name, base, sha, path, title, description, diff: result.diff };
  return { details, content: result.content, file };
}

type Pull = { html_url: string; draft: boolean; body: string | null; base: { ref: string } };
async function openPull(access: Access, token: string, input: Record<string, unknown>) {
  const { repo, user, repository } = access;
  const { details, content, file } = await prepare(access, token, input, false);
  const hash = digest(JSON.stringify(details));
  const proof = unseal<Proof>(field(input, "proof", 2000));
  if (proof?.purpose !== "review" || proof.user !== user.id || proof.repositoryId !== repository.id ||
      proof.expires <= Date.now() || proof.hash !== hash) throw new GitHubError("Review the exact pull request again before opening it.", 409);

  const operation = digest(JSON.stringify([repository.id, details.base, details.sha, details.path, details.diff]));
  const branch = `handoff/fix-${operation.slice(0, 32)}`;
  const marker = `Handoff patch ${operation}`;
  const query = new URLSearchParams({ state: "all", head: `${repository.full_name.split("/")[0]}:${branch}`, base: details.base });
  const existing = async () => {
    const pulls = await github<Pull[]>(token, `${repo}/pulls?${query}`);
    if (!pulls.length) return;
    if (pulls[0].body !== details.description) {
      throw new GitHubError("A pull request already exists for this patch with a different description.", 409);
    }
    return pulls[0].html_url;
  };
  const alreadyOpened = await existing();
  if (alreadyOpened) return alreadyOpened;
  await requireCurrent(token, repo, details.base, details.sha);

  const getBranch = async () => {
    try { return await github<Ref>(token, branchRef(repo, branch)); }
    catch (error) { if (!(error instanceof GitHubError && error.status === 404)) throw error; }
  };
  if (!await getBranch()) {
    const blob = await github<{ sha: string }>(token, `${repo}/git/blobs`, "POST", {
      content: Buffer.from(content).toString("base64"), encoding: "base64",
    });
    const tree = await github<{ sha: string }>(token, `${repo}/git/trees`, "POST", {
      base_tree: file.commit.tree.sha, tree: [{ path: details.path, mode: file.entry.mode, type: "blob", sha: blob.sha }],
    });
    const commit = await github<{ sha: string }>(token, `${repo}/git/commits`, "POST", {
      message: `${details.title}\n\n${marker}`, parents: [details.sha], tree: tree.sha,
    });
    await requireCurrent(token, repo, details.base, details.sha);
    try {
      await github<Ref>(token, `${repo}/git/refs`, "POST", { ref: `refs/heads/${branch}`, sha: commit.sha });
    } catch (error) {
      if (!(error instanceof GitHubError && [409, 422].includes(error.status)) || !await getBranch()) throw error;
    }
  }
  const head = await getBranch();
  if (!head) throw new GitHubError("GitHub did not publish the branch. Retry this review.", 409);
  const headFile = await readFile(token, repo, head.object.sha, details.path);
  const comparison = await github<{ files?: { filename: string; status: string }[] }>(
    token, `${repo}/compare/${details.sha}...${head.object.sha}`,
  );
  if (headFile.commit.parents.length !== 1 || headFile.commit.parents[0].sha !== details.sha ||
      !headFile.commit.message.endsWith(`\n\n${marker}`) || headFile.text !== content ||
      headFile.entry.mode !== file.entry.mode || comparison.files?.length !== 1 ||
      comparison.files[0].filename !== details.path || comparison.files[0].status !== "modified") {
    throw new GitHubError("The existing draft branch differs from this reviewed patch.", 409);
  }
  if ((await getBranch())?.object.sha !== head.object.sha) {
    throw new GitHubError("The draft branch moved. Review the patch again.", 409);
  }
  await requireCurrent(token, repo, details.base, details.sha);
  try {
    const pull = await github<Pull>(token, `${repo}/pulls`, "POST", {
      title: details.title, head: branch, base: details.base, body: details.description, draft: true,
    });
    return pull.html_url;
  } catch (error) {
    const recovered = await existing();
    if (recovered) return recovered;
    throw error;
  }
}

export async function POST(request: NextRequest) {
  try {
    if (request.headers.get("origin") !== config().origin) throw new GitHubError("Open Handoff at its configured origin.", 403);
    if (Number(request.headers.get("content-length")) > 240000) throw new GitHubError("The review is too large.", 413);
    const raw = await request.text();
    if (raw.length > 240000) throw new GitHubError("The review is too large.", 413);
    let body: Record<string, unknown>;
    try { body = JSON.parse(raw); } catch { throw new GitHubError("Invalid GitHub request."); }
    if (!body || typeof body !== "object") throw new GitHubError("Invalid GitHub request.");
    const access = await authorize(request.cookies.get(sessionName)?.value);
    const { repo, repository, user } = access;
    if (body.action === "status") return Response.json({
      login: user.login, repository: repository.full_name, base: repository.default_branch,
    }, { headers: noCache });

    if (body.action !== "fetch" && body.action !== "review" && body.action !== "open") {
      throw new GitHubError("Invalid GitHub action.");
    }
    const token = await installationToken(access.settings, repository.id);
    if (body.action === "fetch") {
      const { base, path } = target(body);
      const { object } = await baseRef(token, repo, base);
      const file = await readFile(token, repo, object.sha, path);
      return Response.json({ repository: repository.full_name, base, sha: object.sha, path, excerpt: file.text }, { headers: noCache });
    }
    if (body.action === "review") {
      const { details } = await prepare(access, token, body, true);
      const proof = seal({ purpose: "review", user: user.id, repositoryId: repository.id,
        hash: digest(JSON.stringify(details)), expires: Date.now() + 30 * 60 * 1000 });
      return Response.json({ ...details, proof } satisfies PullReview, { headers: noCache });
    }
    return Response.json({ url: await openPull(access, token, body) }, { headers: noCache });
  } catch (error) {
    const known = error instanceof GitHubError;
    return Response.json({ error: known ? error.message : "GitHub is unavailable. Try again." }, {
      status: known ? error.status : 502, headers: noCache,
    });
  }
}
