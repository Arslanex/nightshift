// tokens.css dosyasını .nightshift/design/tokens.json'dan üretir. Görünümün tek kaynağı o dosyadır.
//   node scripts/gen-tokens.mjs           üret
//   node scripts/gen-tokens.mjs --check   üretilmiş dosya kaynağıyla aynı mı
import { readFileSync, writeFileSync } from "node:fs";

const root = new URL("..", import.meta.url);
const source = new URL("../.nightshift/design/tokens.json", root);
const target = new URL("src/styles/tokens.css", root);

const tokens = JSON.parse(readFileSync(source, "utf8"));
const lines = Object.entries(tokens).flatMap(([group, values]) =>
  Object.entries(values).map(([name, value]) => `  --${group}-${name}: ${value};`),
);
const css = `/* ÜRETİLDİ: elle değiştirme. Kaynak: .nightshift/design/tokens.json → npm run gen:tokens */\n:root {\n${lines.join("\n")}\n}\n`;

if (process.argv.includes("--check")) {
  let current = "";
  try {
    current = readFileSync(target, "utf8");
  } catch {}
  if (current !== css) {
    console.log("İHLAL: tokens.css, tokens.json ile aynı değil (npm run gen:tokens)");
    process.exit(1);
  }
} else {
  writeFileSync(target, css);
}
