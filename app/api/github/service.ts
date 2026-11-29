import { createCipheriv, createDecipheriv, createHash, createSign, randomBytes } from "node:crypto";

export class GitHubError extends Error {
  constructor(message: string, public status = 400) { super(message); }
}

export function config() {
  const { HANDOFF_GITHUB_ORIGIN: origin, GITHUB_APP_ID: appId, GITHUB_INSTALLATION_ID: installation,
    GITHUB_REPOSITORY: repository, GITHUB_APP_PRIVATE_KEY: privateKey, GITHUB_APP_CLIENT_ID: clientId,
    GITHUB_APP_CLIENT_SECRET: clientSecret, GITHUB_SESSION_SECRET: secret } = process.env;
  if (!origin || !appId || !installation || !repository || !privateKey || !clientId || !clientSecret ||
      !secret || !/^[a-f0-9]{64}$/i.test(secret) || !/^\d+$/.test(installation) ||
      !/^[\w.-]+\/[\w.-]+$/.test(repository)) {
    throw new GitHubError("GitHub draft PRs are not configured for this deployment.", 503);
  }
  return { origin, appId, installation, repository, privateKey: privateKey.replace(/\\n/g, "\n"), clientId, clientSecret, secret };
}

export function digest(value: string) {
  return createHash("sha256").update(value).digest("hex");
}

export function seal(value: object) {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", Buffer.from(config().secret, "hex"), iv);
  const encrypted = Buffer.concat([cipher.update(JSON.stringify(value)), cipher.final()]);
  return Buffer.concat([iv, cipher.getAuthTag(), encrypted]).toString("base64url");
}

export function unseal<T>(text?: string): T | undefined {
  if (!text) return;
  try {
    const data = Buffer.from(text, "base64url");
    const decipher = createDecipheriv("aes-256-gcm", Buffer.from(config().secret, "hex"), data.subarray(0, 12));
    decipher.setAuthTag(data.subarray(12, 28));
    return JSON.parse(Buffer.concat([decipher.update(data.subarray(28)), decipher.final()]).toString()) as T;
  } catch {
    return;
  }
}

export const sessionName = "handoff_github";
export type Session = { purpose: "session"; token: string; user: number; expires: number };
export type GitHubUser = { id: number; login: string };
export const apiVersion = "2022-11-28";

export async function github<T>(token: string, path: string, method = "GET", body?: object): Promise<T> {
  const response = await fetch(`https://api.github.com${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": apiVersion, "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new GitHubError(`GitHub returned HTTP ${response.status}.`, response.status);
  return response.json() as Promise<T>;
}

export async function authorize(sessionCookie?: string) {
  const settings = config();
  const session = unseal<Session>(sessionCookie);
  if (session?.purpose !== "session" || session.expires <= Date.now()) {
    throw new GitHubError("Sign in with GitHub to access the installed repository.", 401);
  }
  const user = await github<GitHubUser>(session.token, "/user");
  if (user.id !== session.user) throw new GitHubError("Sign in with GitHub again.", 401);
  const repo = `/repos/${settings.repository}`;
  const repository = await github<{ id: number; full_name: string; default_branch: string }>(session.token, repo);
  if (repository.full_name.toLowerCase() !== settings.repository.toLowerCase()) {
    throw new GitHubError("The configured repository has changed.", 403);
  }
  const { repositories } = await github<{ repositories: { id: number; permissions?: { push?: boolean } }[] }>(
    session.token, `/user/installations/${settings.installation}/repositories?per_page=100`,
  );
  if (!repositories.some((item) => item.id === repository.id && item.permissions?.push)) {
    throw new GitHubError("Your GitHub account needs write access to the installed repository.", 403);
  }
  return { settings, user, repo, repository };
}

export async function installationToken(settings: ReturnType<typeof config>, repositoryId: number) {
  const encode = (v: object) => Buffer.from(JSON.stringify(v)).toString("base64url");
  const now = Math.floor(Date.now() / 1000);
  const payload = `${encode({ alg: "RS256", typ: "JWT" })}.${encode({ iat: now - 60, exp: now + 540, iss: settings.appId })}`;
  const jwt = `${payload}.${createSign("RSA-SHA256").update(payload).sign(settings.privateKey, "base64url")}`;
  const { token } = await github<{ token: string }>(jwt, `/app/installations/${settings.installation}/access_tokens`, "POST", {
    repository_ids: [repositoryId], permissions: { contents: "write", pull_requests: "write" },
  });
  return token;
}
