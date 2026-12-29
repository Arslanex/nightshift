// Import sınırları: kim kimi import edebilir. Kaynak: architecture/mode2.md, "Ön yüz"
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const src = resolve(dirname(fileURLToPath(import.meta.url)), "../src");

const ALLOWED = {
  main: ["app", "styles"],
  app: ["app", "pages", "features", "ui", "styles"], // router oturumu features/auth'tan alır
  pages: ["features", "ui", "api"],
  features: ["features", "ui", "api"], // yalnız kendi feature'ı; aşağıda ayrıca bakılır
  ui: ["ui", "styles"],
  api: ["api"],
  styles: ["styles"],
};

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : /\.(ts|tsx)$/.test(name) ? [path] : [];
  });
}
const layerOf = (path) => {
  const [first] = relative(src, path).split("/");
  return first.includes(".") ? "main" : first;
};
const featureOf = (path) => relative(src, path).split("/")[1];

let failed = false;
for (const file of files(src)) {
  const from = layerOf(file);
  const text = readFileSync(file, "utf8");
  for (const [, spec] of text.matchAll(/(?:from|import)\s+["'](\.[^"']*)["']/g)) {
    const target = resolve(dirname(file), spec);
    const to = layerOf(target);
    const crossFeature = from === "features" && to === "features" && featureOf(file) !== featureOf(target);
    const deepUi = from !== "ui" && to === "ui" && relative(src, target) !== "ui";
    if (!ALLOWED[from]?.includes(to) || crossFeature || deepUi) {
      failed = true;
      const why = crossFeature ? "feature başka feature'ı import edemez" : deepUi ? "ui yalnız ui/index üzerinden import edilir" : `${from} → ${to} yasak`;
      console.log(`İHLAL: ${relative(src, file)} → ${spec} (${why})`);
    }
  }
}
process.exit(failed ? 1 : 0);
