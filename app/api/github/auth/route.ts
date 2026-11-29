import { createHash, randomBytes } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import { config, github, seal, sessionName, unseal, type GitHubUser } from "../service";

const stateName = "handoff_github_oauth";
type OAuthState = { purpose: "oauth"; state: string; verifier: string; expires: number };

export async function GET(request: NextRequest) {
  try {
    const settings = config();
    if (request.nextUrl.origin !== settings.origin) return new Response("Open Handoff at its configured origin.", { status: 400 });
    const callback = `${settings.origin}/api/github/auth`;
    const cookies = { httpOnly: true, sameSite: "lax", secure: settings.origin.startsWith("https:"), path: "/" } as const;
    if (request.nextUrl.searchParams.has("start")) {
      const state = randomBytes(24).toString("base64url");
      const verifier = randomBytes(32).toString("base64url");
      const url = new URL("https://github.com/login/oauth/authorize");
      url.search = new URLSearchParams({
        client_id: settings.clientId, redirect_uri: callback, state,
        code_challenge: createHash("sha256").update(verifier).digest("base64url"),
        code_challenge_method: "S256",
      }).toString();
      const response = NextResponse.redirect(url);
      response.cookies.set(stateName, seal({ purpose: "oauth", state, verifier, expires: Date.now() + 600000 }), { ...cookies, maxAge: 600 });
      return response;
    }

    const code = request.nextUrl.searchParams.get("code");
    const state = unseal<OAuthState>(request.cookies.get(stateName)?.value);
    if (!code || state?.purpose !== "oauth" || state.expires <= Date.now() ||
        state.state !== request.nextUrl.searchParams.get("state")) {
      return new Response("GitHub sign-in expired or was canceled. Return to Handoff and try again.", { status: 400 });
    }
    const tokenResponse = await fetch("https://github.com/login/oauth/access_token", {
      method: "POST",
      headers: { Accept: "application/json" },
      body: new URLSearchParams({
        client_id: settings.clientId, client_secret: settings.clientSecret,
        code, redirect_uri: callback, code_verifier: state.verifier,
      }),
      redirect: "error", signal: AbortSignal.timeout(15000),
    });
    const { access_token: token, expires_in: lifetime } = await tokenResponse.json();
    if (!tokenResponse.ok || typeof token !== "string") throw new Error();
    const user = await github<GitHubUser>(token, "/user");
    const maxAge = typeof lifetime === "number" ? Math.min(lifetime, 4 * 3600) : 4 * 3600;
    const response = new NextResponse("GitHub sign-in complete. Return to your original Handoff tab and choose Check GitHub access.", {
      headers: { "Cache-Control": "no-store", "Content-Type": "text/plain; charset=utf-8" },
    });
    response.cookies.set(sessionName, seal({ purpose: "session", token, user: user.id, expires: Date.now() + maxAge * 1000 }), { ...cookies, maxAge });
    response.cookies.set(stateName, "", { ...cookies, maxAge: 0 });
    return response;
  } catch {
    return new Response("GitHub sign-in is unavailable. Check the GitHub App configuration and try again.", {
      status: 503, headers: { "Cache-Control": "no-store" },
    });
  }
}
