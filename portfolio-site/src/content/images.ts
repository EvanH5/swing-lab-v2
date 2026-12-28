// Finds images by name, so content files can say 'photos/v1-bench.jpg'.
import type { ImageMetadata } from 'astro';
const all = import.meta.glob<{ default: ImageMetadata }>('/src/assets/{photos,figures}/*.{jpg,jpeg,png,webp}', { eager: true });
const pages = import.meta.glob<{ default: ImageMetadata }>('/src/assets/pdf-pages/*.jpg', { eager: true });

export function image(name: string): ImageMetadata {
  const hit = all[`/src/assets/${name}`];
  if (!hit) throw new Error(`Image not found: src/assets/${name}`);
  return hit.default;
}
export const pdfPages = Object.keys(pages).sort().map((k) => pages[k].default);
