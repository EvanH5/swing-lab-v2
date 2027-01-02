// Skills, research, future projects and the About section.

// help: true marks work done with AI assistance or still being learned. No proficiency levels on purpose.
export const skills = [
  { group: 'Electronics and Hardware', items: [
    { name: 'Circuit design fundamentals', proof: 'Sensor, button, LED and battery circuits', help: true },
    { name: 'Sensor integration', proof: 'MPU-6050 and LSM6DSV320X, wired and mounted' },
    { name: 'Soldering and electronics assembly', proof: 'The complete V2 build' },
    { name: 'Hardware troubleshooting', proof: 'Sensor dropouts traced to one wire' },
  ] },
  { group: 'Embedded Systems', items: [
    { name: 'XIAO nRF52840', proof: 'V2 controller', help: true },
    { name: 'SPI communication', proof: '8 MHz link to the motion sensor', help: true },
    { name: 'Accelerometer and gyroscope integration', proof: 'Two sensors, on two prototypes', help: true },
    { name: 'Bluetooth communication', proof: 'Swings sent from the club to a phone', help: true },
    { name: 'Sensor calibration and data acquisition', proof: 'Six-face and full-turn tests run by hand' },
  ] },
  { group: 'Mechanical Engineering', items: [
    { name: 'CAD', proof: 'Fusion 360: most of the final club head, and the V1 cradle' },
    { name: '3D printing', proof: 'Heads, hosels, covers and test pieces' },
    { name: 'Mechanical prototyping', proof: 'Printed, glued and broken by hand' },
    { name: 'Physical integration', proof: 'Electronics fitted inside a club head' },
  ] },
  { group: 'Experimental Engineering', items: [
    { name: 'Measurement validation', proof: 'Club checked against a launch monitor and 240 fps video' },
    { name: 'Data collection', proof: 'Every swing made and recorded myself' },
    { name: 'Calibration', proof: 'Accelerometer and gyroscope' },
    { name: 'Experimental testing', proof: 'Goals set before the tests' },
    { name: 'Technical documentation', proof: 'The engineering portfolio on this page', help: true },
  ] },
];

// Add a project by copying an entry. status is free text, link is optional.
export const research = [
  {
    title: 'AI agents in engineering workflows',
    status: 'Ongoing research initiative',
    text: [
      'A peer and I are studying how AI agents can be built into engineering work, and how much the result depends on the skill of the person directing them.',
      'So far we have tested different methods in our own projects and put the ideas that came out of them to use. We are now moving to more structured tests, and we are seeking guidance on writing a formal paper.',
      'Swing Lab is where I use an agent in practice. It wrote most of the code to the behavior I specified, and I tested that code on the hardware.',
      'We also want to build a hub, or a plugin, for managing AI agents and structuring the prompts they are given.',
    ],
    note: 'We have not published any results yet.',
    link: null as string | null,
  },
];

export const about = {
  text: [
    'I am an engineering-focused student interested in electrical engineering and electronics. I work by building something, testing it and finding out where it fails.',
    'I started Swing Lab on my own, outside of any school assignment. I am looking for internships and research work where I can keep working with real hardware, and I am drawn to experimental and interdisciplinary problems.',
  ],
  facts: [
    ['Focus', 'Electrical engineering and electronics'],
    ['Independent work', 'Founder of independent engineering projects, including Swing Lab'],
    ['Athletics', 'Varsity golfer'],
    ['Organizations', 'Technical leadership and extracurricular organizations'],
    ['Research interests', 'Experimental research and interdisciplinary engineering'],
  ],
};
