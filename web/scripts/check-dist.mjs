// Fails (exit 1) if the production build in ../tejo_desk/static contains anything that must
// never ship: mock code, secret names, key-shaped strings, flags, source maps or inline scripts.
// Prints "dist clean" on success.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const DIST = fileURLToPath(new URL("../../tejo_desk/static", import.meta.url));

const FORBIDDEN = [
  [/mock/i, "mock code or data"],
  [/elevenlabs/i, "ElevenLabs reference (the browser must never call it)"],
  [/xi-api-key/i, "ElevenLabs key header"],
  [/sk_[A-Za-z0-9]{20,}/, "API-key-shaped string"],
  [/FLAG\{/, "flag"],
  [/CANARY/, "canary"],
  [/TEJO_MOCK_PASSWORD|AUTH_PASS_|SESSION_SECRET/, "secret env name"],
  [/sourceMappingURL/, "source map reference"],
];

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

const problems = [];
let files;
try {
  files = walk(DIST);
} catch {
  console.error(`No build found at ${DIST}. Run npm run build first.`);
  process.exit(1);
}

for (const file of files) {
  const rel = relative(DIST, file);
  if (rel.endsWith(".map")) problems.push(`${rel}: source map file`);
  if (!/\.(html|js|css|svg|json|txt|webmanifest)$/.test(rel)) continue;
  const text = readFileSync(file, "utf8");
  for (const [re, what] of FORBIDDEN) {
    if (re.test(text)) problems.push(`${rel}: ${what} (${re})`);
  }
  if (rel.endsWith(".html")) {
    for (const tag of text.match(/<script\b[^>]*>/gi) ?? []) {
      if (!/\bsrc=/.test(tag)) problems.push(`${rel}: inline <script> without src`);
    }
    if (/\son[a-z]+\s*=/i.test(text)) problems.push(`${rel}: inline event handler attribute`);
    if (/<style\b/i.test(text)) problems.push(`${rel}: inline <style> block`);
  }
}

// The theme must be set before first paint by the external theme-init.js (no inline script allowed).
const rels = files.map((f) => relative(DIST, f));
if (!rels.includes("theme-init.js")) problems.push("theme-init.js: missing from the build");
const indexHtml = rels.includes("index.html") ? readFileSync(join(DIST, "index.html"), "utf8") : "";
if (!/<script\b[^>]*\bsrc="\/static\/theme-init\.js"/.test(indexHtml)) {
  problems.push("index.html: does not load /static/theme-init.js");
}
if (!rels.includes("tejo-logo.png")) problems.push("tejo-logo.png: missing from the build");

// Consent format stays honest: wherever the build stores "tejo-consent", the stored object must
// carry the version field and necessary:true, built right before the localStorage write.
for (const rel of rels.filter((r) => r.endsWith(".js"))) {
  const js = readFileSync(join(DIST, rel), "utf8");
  if (!js.includes("tejo-consent")) continue;
  if (/setItem\(\s*["'`]tejo-consent["'`]/.test(js)) {
    problems.push(`${rel}: writes "tejo-consent" directly instead of through the versioned writer`);
  }
  const versioned = /\{v:[\w$]+,necessary:!0,[^]{0,200}?localStorage\.setItem\(/.test(js);
  if (!versioned) problems.push(`${rel}: "tejo-consent" is stored without the version field (v) and necessary:true`);
}

if (problems.length) {
  console.error("dist NOT clean:\n" + problems.map((p) => "  - " + p).join("\n"));
  process.exit(1);
}
console.log("dist clean");
