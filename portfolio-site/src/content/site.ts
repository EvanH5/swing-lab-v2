// Your details and links. Set a value to null and the site shows a labeled placeholder instead.
export const site = {
  name: 'Evan Hall',
  subtitle: 'Engineering Student | Electrical Engineering | Embedded Systems & Instrumentation',
  title: 'Evan Hall | Engineering portfolio',
  description:
    'Engineering portfolio of Evan Hall: electronics, embedded systems and instrumentation, with Swing Lab, a golf club that measures its own swing.',
  intro:
    'I am an engineering student interested in the intersection of electronics, embedded systems, and physical instrumentation. I enjoy taking ideas from initial concept through prototyping, testing, and iterative development. My work focuses on building practical systems, understanding their limitations, and improving their performance through experimentation.',

  // The site's address once GitHub Pages is turned on. Used for link previews.
  url: 'https://evanh5.github.io/swing-lab-v2' as string | null,

  email: 'evanmikehall@gmail.com' as string | null,
  // The Swing Lab repository. Every GitHub link on the site goes here. It has to be public, or visitors will get a 404.
  swingLabRepo: 'https://github.com/EvanH5/swing-lab-v2' as string | null,

  // true shows missing items as "to be added", which helps while editing. Keep it false on the live site.
  showPlaceholders: false,
};

// These appear on the site as soon as the file exists in public/files/.
export const files = {
  portfolio: 'files/swing-lab-engineering-portfolio.pdf',
  quickRead: 'files/swing-lab-portfolio-quick-read.pdf',
  resume: 'files/evan-hall-resume.pdf',
};

// The showcase video, near the top of the page. Use a file in public/files/ (GitHub refuses files over 100 MB),
// or a YouTube embed address. With neither, the section is left off.
export const video = {
  embedUrl: null as string | null, // 'https://www.youtube-nocookie.com/embed/VIDEO_ID'
  file: 'files/swing-lab-showcase.mp4' as string | null,
  poster: 'photos/showcase-poster.png',
  title: 'Swing Lab in 94 seconds',
  text: 'How the club went from a sensor taped to a wedge to electronics inside the head, with real swings filmed along the way.',
  note: 'The video has sound. The 3D scenes are animated, screens marked “Example data” use simulated swings, and ball flight is predicted from swing data.',
};

export const interests = [
  { title: 'Embedded systems', text: 'Small controllers that have to sample, store and send data within tight limits on memory, power and time.' },
  { title: 'Instrumentation', text: 'Choosing a sensor for the job, calibrating it, and comparing it with an independent reference.' },
  { title: 'Electronics', text: 'Wiring, soldering and fault finding today. A circuit board of my own is a future plan.' },
  { title: 'Hardware integration', text: 'Fitting a sensor, a controller and a battery into a printed part that still has to work as a golf club.' },
];
