// Load PDF.js only when opening a PDF. Both builds use the same pinned worker.
import { copyFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export function copyPDF(dir) {
  for (const file of ['pdf.min.mjs', 'pdf.worker.min.mjs']) {
    copyFileSync(
      fileURLToPath(new URL('../node_modules/pdfjs-dist/build/' + file, import.meta.url)),
      resolve(dir, file),
    );
  }
}
if (process.argv[1] === fileURLToPath(import.meta.url)) copyPDF(process.argv[2]);
