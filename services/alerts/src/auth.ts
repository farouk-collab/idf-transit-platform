/**
 * Authentification des voyageurs.
 * - OAuth2 « authorization code » avec GitHub : le service n'a jamais le mot de passe de l'utilisateur ;
 * - le paramètre `state` est un JWT court signé (protection CSRF) ;
 * - le service émet ensuite son propre JWT ; il accepte aussi les JWT de l'API (même secret).
 */
import jwt from "jsonwebtoken";

export interface Claims {
  sub: string;
  name?: string;
  provider: "github" | "api" | "dev";
  role?: string;
}

export function issueToken(claims: Claims, secret: string, ttlSeconds = 3600): string {
  return jwt.sign(claims, secret, { algorithm: "HS256", expiresIn: ttlSeconds });
}

export function verifyToken(token: string, secret: string): Claims {
  const payload = jwt.verify(token, secret, { algorithms: ["HS256"] }) as jwt.JwtPayload;
  // Jeton de l'API Python (FastAPI) : { sub, role } sans « provider ».
  return {
    sub: String(payload.sub), name: payload.name ?? String(payload.sub),
    provider: (payload.provider as Claims["provider"]) ?? "api", role: payload.role,
  };
}

export function oauthState(secret: string): string {
  return jwt.sign({ purpose: "oauth-state" }, secret, { algorithm: "HS256", expiresIn: 600 });
}

export function checkOauthState(state: string, secret: string): boolean {
  try {
    return (jwt.verify(state, secret, { algorithms: ["HS256"] }) as jwt.JwtPayload).purpose === "oauth-state";
  } catch {
    return false;
  }
}

export function githubAuthorizeUrl(clientId: string, redirectUri: string, state: string): string {
  const p = new URLSearchParams({ client_id: clientId, redirect_uri: redirectUri, scope: "read:user", state });
  return `https://github.com/login/oauth/authorize?${p.toString()}`;
}

export async function githubExchange(code: string, clientId: string, clientSecret: string,
                                     fetchImpl: typeof fetch = fetch): Promise<{ id: string; login: string }> {
  const tokenRes = await fetchImpl("https://github.com/login/oauth/access_token", {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({ client_id: clientId, client_secret: clientSecret, code }),
  });
  const token = (await tokenRes.json()) as { access_token?: string; error?: string };
  if (!token.access_token) throw new Error(`échange OAuth refusé : ${token.error ?? "inconnu"}`);
  const userRes = await fetchImpl("https://api.github.com/user", {
    headers: { Authorization: `Bearer ${token.access_token}`, Accept: "application/vnd.github+json" },
  });
  const user = (await userRes.json()) as { id: number; login: string };
  return { id: `github:${user.id}`, login: user.login };
}
