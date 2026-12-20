#!/usr/bin/env node
// Builds the Vercel deployment for the hybrid architecture (Vercel static frontend + FastAPI on AWS ECS Fargate).
// Output: .vercel/output (Build Output API v3). No dependencies; the React build in dashboard/web is committed.
//
//   API_ORIGIN   required. HTTPS origin of the ECS load balancer, e.g. https://api.example.com (no path, no credentials).
//   LOGO_CDN_HOST optional. Logo CDN host to allow in img-src, mirroring the backend's brand-registry CSP widening.
//
// Fails closed: with a missing or unsafe API_ORIGIN the build fails and Vercel keeps serving the previous deployment.
import { cpSync, mkdirSync, rmSync, writeFileSync, existsSync } from "node:fs"
import { dirname, resolve } from "node:path"
import { fileURLToPath } from "node:url"

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..")
const web = resolve(root, "dashboard/web")
const out = resolve(root, ".vercel/output")

export function parseOrigin(raw) {
  if (!raw) throw new Error("API_ORIGIN is not set (expected the HTTPS origin of the ECS load balancer)")
  let u
  try { u = new URL(raw) } catch { throw new Error("API_ORIGIN is not a valid URL") }
  if (u.protocol !== "https:") throw new Error("API_ORIGIN must use https")
  if (u.username || u.password) throw new Error("API_ORIGIN must not contain credentials")
  if (u.pathname !== "/" || u.search || u.hash) throw new Error("API_ORIGIN must be an origin only (no path, query or fragment)")
  if (/\.vercel\.app$/.test(u.hostname) && process.env.ALLOW_VERCEL_API_ORIGIN !== "1")
    throw new Error("API_ORIGIN points at a vercel.app host; set ALLOW_VERCEL_API_ORIGIN=1 only for rewrite smoke tests")
  return u.origin
}

export function csp(logoHost) {
  const logo = logoHost && /^[a-z0-9.-]+$/i.test(logoHost) ? ` https://${logoHost}` : ""
  return "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
    + `img-src 'self' data: https://static.tvmaze.com https://i.ytimg.com${logo}; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'`
}

export function buildConfig(origin, logoHost) {
  const apiPaths = "api/.*|healthz|docs|redoc|openapi\\.json|snapshot"
  return {
    version: 3,
    routes: [
      // 1. Everything the backend owns is proxied to ECS unchanged (method, body, headers, query), so /api/v1/* keeps its contract.
      { src: `^/(${apiPaths})$`, dest: `${origin}/$1` },
      // 2. Static hardening headers (the backend sets its own on proxied responses).
      { src: `^/(?!(?:${apiPaths})$).*`, headers: {
          "X-Content-Type-Options": "nosniff",
          "Referrer-Policy": "strict-origin-when-cross-origin",
          "X-Frame-Options": "SAMEORIGIN",
          "Strict-Transport-Security": "max-age=63072000; includeSubDomains" }, continue: true },
      { src: "^/(?:dashboard)?$", headers: { "Content-Security-Policy": csp(logoHost), "Cache-Control": "no-cache" }, continue: true },
      { src: "^/assets/react/chunks/.*", headers: { "Cache-Control": "public, max-age=31536000, immutable" }, continue: true },
      // 3. Pages: the React shell by default, the original dashboard at ?legacy=1 (also hosts un-migrated views in the shell).
      { src: "^/(?:dashboard)?$", has: [{ type: "query", key: "legacy" }], dest: "/legacy.html" },
      { src: "^/dashboard$", dest: "/index.html" },
      { handle: "filesystem" },
    ],
    // Daily safety-net ingestion. Vercel sends `Authorization: Bearer $CRON_SECRET`; the proxied request reaches ECS with it.
    crons: [{ path: "/api/v1/ingestion/cron", schedule: "0 5 * * *" }],
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const origin = parseOrigin(process.env.API_ORIGIN)
  if (!existsSync(resolve(web, "react/app.html"))) throw new Error("dashboard/web/react is missing; run `pnpm build` in frontend/ and commit it")
  rmSync(out, { recursive: true, force: true })
  mkdirSync(resolve(out, "static"), { recursive: true })
  cpSync(web, resolve(out, "static/assets"), { recursive: true })
  cpSync(resolve(web, "react/app.html"), resolve(out, "static/index.html"))
  cpSync(resolve(web, "index.html"), resolve(out, "static/legacy.html"))
  writeFileSync(resolve(out, "config.json"), JSON.stringify(buildConfig(origin, process.env.LOGO_CDN_HOST), null, 2))
  console.log(`Vercel output written to .vercel/output; /api/*, /healthz and /docs proxy to ${origin}`)
}
