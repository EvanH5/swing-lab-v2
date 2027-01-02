# Portfolio website

The source of Evan Hall's engineering portfolio. This folder is separate from the Swing Lab app in `web/`.

A one-page portfolio built with [Astro](https://astro.build). It builds to plain HTML, CSS and images, so any static host can serve it.

## Run it on your computer

You need [Node.js](https://nodejs.org) 22.12 or newer.

```bash
cd portfolio-site
npm ci
npm run dev      # opens at http://localhost:4321 and updates as you edit
npm run build    # makes the finished site in dist/ and checks every link
npm run preview  # shows the finished site
```

`npm run build` also lists what is still a placeholder.

## Update it

| To change | Edit |
|---|---|
| Email, repository link, introduction, interests | `src/content/site.ts` |
| Everything in the Swing Lab section, including test results | `src/content/swing-lab.ts` |
| Skills, research, future projects, About me | `src/content/more.ts` |
| Colors, type and spacing | `src/styles/site.css` |
| Order of the sections | `src/pages/index.astro` |

**Links.** A link set to `null`, or a missing resume, is left off the site. Set `showPlaceholders` to `true` in `site.ts` to see them as "to be added".

**Resume.** Save it as `public/files/evan-hall-resume.pdf`. The download button turns on by itself.

**Portfolio PDFs.** The full portfolio is `public/files/swing-lab-engineering-portfolio.pdf` and the short one is `public/files/swing-lab-portfolio-quick-read.pdf`. Replace either and keep the name. The page counts on the buttons update by themselves. The page previews are remade on the next build.

**Photos.** Put the photo in `src/assets/photos/`, then use its name in the content file, for example `image: 'photos/finished-club.jpg'`. Always fill in `alt` with a short description. The build makes smaller versions and leaves out hidden data such as location, but the original in the repository keeps it. Remove location data first if the repository is public.

**Swing Lab screens.** The website and app pictures, the replay clip and the note that their swings are simulated are under `software` in `src/content/swing-lab.ts`. When real V2 swings replace them, change the note too.

**Test results.** The goals table, test rounds and limits are in `src/content/swing-lab.ts`. The swing-by-swing numbers behind the V2 charts and data tables are in `src/content/v2-tests.json`.

**Video.** The showcase video is `public/files/swing-lab-showcase.mp4`, and its title, note and still picture are under `video` in `site.ts`. GitHub refuses files over 100 MB. To use YouTube instead, set `video.embedUrl` to an embed address (`https://www.youtube-nocookie.com/embed/VIDEO_ID`).

**A new project.** Copy the entry in `research` in `more.ts` and change it.

**Skills.** `help: true` marks work done with AI assistance or still being learned (the open circle). Remove it once you have done that work on your own.

## Put it online with GitHub Pages

Pushing does not change the live site. It updates only when the workflow is run by hand:

1. Make sure the repository is public (GitHub Pages needs that on a free account).
2. In the repository, open **Settings > Pages** and set **Source** to **GitHub Actions**.
3. Open **Actions > Publish portfolio site** and choose **Run workflow**.

The address is `https://evanh5.github.io/swing-lab-v2/`. Run the workflow again after each change you want online. It is defined in `.github/workflows/portfolio-site.yml` at the top of the repository.

The built site uses relative addresses, so it also works in another repository or on another host. If it moves, change `url` in `src/content/site.ts`. For another host, use `npm run build` as the build command and `dist` as the folder to publish.

## Before you publish

- Look through every page of the portfolio PDF, since anyone can download it.
- When this repository changes, update `repo` in `src/content/swing-lab.ts`, which describes what is in it.
- Keep V1 and V2 results separate, and move items in `status` (in `swing-lab.ts`) only when the test is done.

## Files

```
public/files/      the PDFs people download
src/assets/        photos and figures
src/content/       all the text, numbers and links
src/components/    photo, link and chart building blocks
src/pages/         the page itself, and the "not found" page
scripts/           PDF previews and the link check
```
