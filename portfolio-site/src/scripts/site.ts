// Small extras. The page reads fully without any of this.
const $$ = <T extends Element>(q: string, root: ParentNode = document) => [...root.querySelectorAll<T>(q)];
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

// Close the small-screen menu after a choice.
const menu = document.querySelector<HTMLDetailsElement>('.menu');
menu?.addEventListener('click', (e) => { if ((e.target as Element).closest('a')) menu.open = false; });

// Mark the part of the Swing Lab section being read.
const toc = $$<HTMLAnchorElement>('.toc a');
const seen = new IntersectionObserver((entries) => {
  for (const e of entries) if (e.isIntersecting) for (const a of toc) {
    if (a.hash === `#${e.target.id}`) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
  }
}, { rootMargin: '-25% 0px -70% 0px' });
$$('.lab .body > section').forEach((s) => seen.observe(s));

// Full-size image viewer.
const viewer = document.querySelector<HTMLDialogElement>('#viewer')!;
const shots = $$<HTMLAnchorElement>('[data-zoom]');
let at = 0;
const show = (i: number) => {
  at = (i + shots.length) % shots.length;
  const img = viewer.querySelector('img')!;
  img.src = shots[at].href;
  img.alt = shots[at].querySelector('img')!.alt;
  viewer.querySelector('p')!.textContent = shots[at].dataset.caption ?? '';
};
shots.forEach((a, i) => a.addEventListener('click', (e) => {
  if (e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault(); show(i); viewer.showModal();
}));
viewer.addEventListener('click', (e) => {
  const t = e.target as HTMLElement;
  if (t.dataset.step) show(at + Number(t.dataset.step)); else if (t === viewer || 'close' in t.dataset) viewer.close();
});
viewer.addEventListener('keydown', (e) => { if (e.key === 'ArrowRight') show(at + 1); if (e.key === 'ArrowLeft') show(at - 1); });
viewer.addEventListener('close', () => shots[at].focus({ preventScroll: true }));

// Portfolio page preview.
const strip = document.querySelector<HTMLElement>('.pages');
if (strip) {
  const sheets = $$<HTMLElement>('img', strip);
  const label = document.querySelector('.turn span')!;
  const step = () => sheets[1].offsetLeft - sheets[0].offsetLeft;
  const max = () => strip.scrollWidth - strip.clientWidth;
  const now = () => (strip.scrollLeft >= max() - 4 ? sheets.length - 1 : Math.round(strip.scrollLeft / step()));
  strip.addEventListener('scroll', () => { label.textContent = `Page ${now() + 1} of ${sheets.length}`; }, { passive: true });
  $$<HTMLButtonElement>('[data-turn]').forEach((b) => b.addEventListener('click', () =>
    strip.scrollBy({ left: step() * Number(b.dataset.turn), behavior: calm ? 'auto' : 'smooth' })));
}

// Chart values on hover, tap and keyboard focus.
const tip = document.querySelector<HTMLElement>('#tip')!;
const place = (el: HTMLElement) => {
  tip.textContent = el.dataset.tip!; tip.hidden = false;
  const r = el.getBoundingClientRect(), w = tip.offsetWidth;
  tip.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2))}px`;
  tip.style.top = `${Math.max(8, r.top - tip.offsetHeight - 8)}px`;
};
$$<HTMLElement>('[data-tip]').forEach((el) => {
  for (const ev of ['pointerenter', 'focus', 'click']) el.addEventListener(ev, () => place(el));
  for (const ev of ['pointerleave', 'blur']) el.addEventListener(ev, () => { tip.hidden = true; });
});
addEventListener('scroll', () => { tip.hidden = true; }, { passive: true });
