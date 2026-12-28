// Turns public/files/swing-lab-engineering-portfolio.pdf into the page previews on the site.
// Runs before every build, so replacing the PDF is enough to update the preview.
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { pdf } from 'pdf-to-img';
import sharp from 'sharp';

const src = 'public/files/swing-lab-engineering-portfolio.pdf';
const out = 'src/assets/pdf-pages';
const stamp = `${out}/.source`;

if (!existsSync(src)) {
  rmSync(out, { recursive: true, force: true });
  console.log(`No PDF at ${src}: the site will show a placeholder.`);
} else {
  const hash = createHash('sha256').update(readFileSync(src)).digest('hex');
  if (existsSync(stamp) && readFileSync(stamp, 'utf8') === hash) {
    console.log('PDF previews are up to date.');
  } else {
    rmSync(out, { recursive: true, force: true });
    mkdirSync(out, { recursive: true });
    let n = 0;
    for await (const page of await pdf(src, { scale: 2 })) {
      n += 1;
      await sharp(page).flatten({ background: '#fff' }).jpeg({ quality: 88 })
        .toFile(`${out}/page-${String(n).padStart(2, '0')}.jpg`);
    }
    writeFileSync(stamp, hash);
    console.log(`Made ${n} PDF page previews.`);
  }
}
