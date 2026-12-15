// Print a PDF's text the way pdf.js extracts it (used by verify.py).
import { getDocument } from "./node_modules/pdfjs-dist/legacy/build/pdf.mjs";
const doc = await getDocument({ url: process.argv[2], verbosity: 0 }).promise;
let out = "";
for (let i = 1; i <= doc.numPages; i++) {
  const { items } = await (await doc.getPage(i)).getTextContent();
  for (const it of items) out += it.str + (it.hasEOL ? "\n" : "");
  out += "\n";
}
process.stdout.write(out);
