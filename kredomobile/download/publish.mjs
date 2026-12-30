/** Adds the APK just built (apk/kredo-test.apk) to the download page as a new version.
 *  Every version is kept as its own file in apk/releases/, so older download links keep working; the newest is listed first.
 *  Usage (from kredomobile/):  node download/publish.mjs ["what changed"] */
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const BUILT = path.join(ROOT, "apk", "kredo-test.apk"), DIR = path.join(ROOT, "apk", "releases"), LIST = path.join(DIR, "releases.json");
const MANIFEST = path.join(ROOT, "build", "app", "intermediates", "merged_manifest", "release", "outputReleaseAppLinkSettings", "AndroidManifest.xml");
const ANDROID = { 21: "5.0", 22: "5.1", 23: "6.0", 24: "7.0", 25: "7.1", 26: "8.0", 27: "8.1", 28: "9", 29: "10", 30: "11", 31: "12", 32: "12L", 33: "13", 34: "14", 35: "15", 36: "16" };

if (!fs.existsSync(BUILT)) { console.error("No APK at apk/kredo-test.apk. Build one first."); process.exit(1); }
const bytes = fs.readFileSync(BUILT), sha256 = createHash("sha256").update(bytes).digest("hex");
const list = fs.existsSync(LIST) ? JSON.parse(fs.readFileSync(LIST, "utf8")) : { releases: [] };
const same = list.releases.find((r) => r.sha256 === sha256);
if (same) { console.log(`Already published as ${same.file}.`); process.exit(0); }

const [, version = "1.0.0", build = "1"] = fs.readFileSync(path.join(ROOT, "pubspec.yaml"), "utf8").match(/^version:\s*([\d.]+)\+?(\d+)?/m) || [];
const manifest = fs.existsSync(MANIFEST) ? fs.readFileSync(MANIFEST, "utf8") : "";
const minSdk = Number((manifest.match(/minSdkVersion="(\d+)"/) || [])[1] || 24);
const built = fs.statSync(BUILT).mtime, stamp = built.toISOString().slice(0, 16).replace(/[-:]/g, "").replace("T", "-");
const file = `kredo-${version}-${stamp}.apk`;

fs.mkdirSync(DIR, { recursive: true });
fs.copyFileSync(BUILT, path.join(DIR, file));
list.releases.unshift({ file, version, build: Number(build), published: built.toISOString(), size: bytes.length, sha256,
  minAndroid: ANDROID[minSdk] || `API ${minSdk}`, notes: process.argv[2] || "" });
fs.writeFileSync(LIST, JSON.stringify(list, null, 2) + "\n");
console.log(`Published ${file} (${(bytes.length / 1048576).toFixed(1)} MB). ${list.releases.length} version(s) on the download page.`);
