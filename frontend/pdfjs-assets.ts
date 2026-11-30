import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import type { Plugin } from "vite";

export function pdfjsAssets(): Plugin {
  const require = createRequire(import.meta.url);
  const root = path.dirname(require.resolve("pdfjs-dist/package.json"));
  return { name: "local-pdfjs-assets", generateBundle() {
    for (const directory of ["cmaps", "standard_fonts", "wasm"]) {
      for (const name of fs.readdirSync(path.join(root, directory))) {
        const file = path.join(root, directory, name);
        if (fs.statSync(file).isFile()) this.emitFile({ type: "asset", fileName: `pdfjs-assets/${directory}/${name}`, source: fs.readFileSync(file) });
      }
    }
  } };
}
