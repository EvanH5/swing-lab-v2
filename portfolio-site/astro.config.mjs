import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'astro/config';

// Makes every address in the built site relative, so the same build works at
// https://name.github.io/, at https://name.github.io/some-repo/ and on any other host.
// It relies on every page sitting at the top level (index.html, about.html), not in folders.
const relativePaths = {
  name: 'relative-paths',
  hooks: {
    'astro:build:done': ({ dir }) => {
      const root = fileURLToPath(dir);
      for (const file of readdirSync(root, { recursive: true })) {
        if (!/\.(html|css)$/.test(file)) continue;
        const text = readFileSync(root + file, 'utf8');
        writeFileSync(root + file, text.replace(/(?<=["'(\s,])\/_astro\//g, file.endsWith('.css') ? './' : '_astro/'));
      }
    },
  },
};

export default defineConfig({
  output: 'static',
  build: { format: 'file', inlineStylesheets: 'never' },
  integrations: [relativePaths],
  devToolbar: { enabled: false },
});
