import { build } from "esbuild";
import { readFileSync, writeFileSync } from "node:fs";
import { brotliCompressSync, gzipSync } from "node:zlib";
import { copyPDF } from "../../scripts/pdf-assets.mjs";

await build({
  entryPoints: ["ui/main.js"],
  outdir: "build",
  bundle: true,
  minify: true,
  target: "safari16",
  loader: { ".svg": "text" },
});
copyPDF("build");

// aiohttp's FileResponse negotiates these siblings. Only compress static code.
for (const file of ["build/main.js", "build/main.css"]) {
  const bytes = readFileSync(file);
  writeFileSync(file + ".br", brotliCompressSync(bytes));
  writeFileSync(file + ".gz", gzipSync(bytes));
}
