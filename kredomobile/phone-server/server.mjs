/** Serves the built Kredo app (frontend/dist) and passes /v1 to the backend, over https, so a phone on the same
 *  Wi-Fi can use it. For testing only. Run: node server.mjs */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = process.env.KREDO_ROOT || path.resolve(here, "../..");
const dist = path.join(root, "frontend", "dist");
const PORT = Number(process.env.PHONE_PORT || 8443), API = Number(process.env.API_PORT || 5050);
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png",
  ".jpg": "image/jpeg", ".webp": "image/webp", ".ico": "image/x-icon", ".woff2": "font/woff2", ".json": "application/json" };

const ips = Object.values(os.networkInterfaces()).flat()
  .filter((a) => a.family === "IPv4" && /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(a.address)).map((a) => a.address);
if (!fs.existsSync(path.join(dist, "index.html"))) { console.error("Build the app first: cd frontend && npx vite build"); process.exit(1); }
const venv = path.join(root, "backend", "venv");
const python = [path.join(venv, "Scripts", "python.exe"), path.join(venv, "bin", "python")].find((p) => fs.existsSync(p));
execFileSync(python, [path.join(here, "make_cert.py"), ...ips], { stdio: "inherit" });

const file = (url) => {
  let p;
  try { p = path.join(dist, decodeURIComponent(url.split("?")[0])); } catch { return null; }
  return p.startsWith(dist + path.sep) && fs.existsSync(p) && fs.statSync(p).isFile() ? p : null;
};

https.createServer({ key: fs.readFileSync(path.join(here, "certs/server.key")), cert: fs.readFileSync(path.join(here, "certs/server.pem")) }, (req, res) => {
  if (req.url.startsWith("/v1/")) {
    const up = http.request({ host: "127.0.0.1", port: API, path: req.url, method: req.method, headers: req.headers }, (r) => {
      res.writeHead(r.statusCode, r.headers); r.pipe(res);
    });
    up.on("error", () => { if (!res.headersSent) res.writeHead(502, { "Content-Type": "application/json" }); res.end('{"message":"Kredo is not running."}'); });
    req.pipe(up);
    return;
  }
  if (req.method !== "GET" && req.method !== "HEAD") { res.writeHead(405); res.end(); return; }
  const found = file(req.url), f = found || path.join(dist, "index.html");
  res.writeHead(200, { "Content-Type": TYPES[path.extname(f)] || "application/octet-stream",
    "Cache-Control": found?.includes(`${path.sep}assets${path.sep}`) ? "public, max-age=31536000, immutable" : "no-cache" });
  if (req.method === "HEAD") res.end(); else fs.createReadStream(f).pipe(res);
}).listen(PORT, "0.0.0.0", () => ips.forEach((ip) => console.log(`Kredo for phones: https://${ip}:${PORT}`)));
