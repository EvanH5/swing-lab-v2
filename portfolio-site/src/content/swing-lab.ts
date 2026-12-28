// Everything in the Swing Lab section. Numbers come from the engineering notebook (27 December 2026 edition)
// and the 12-page portfolio. Keep V1 and V2 results apart: they are different hardware.
import tap from './tap.json';

export const intro = {
  title: 'Swing Lab — Embedded Golf Swing Instrumentation System',
  text: 'An independently initiated engineering project focused on developing an embedded instrumentation system within a golf club to measure and analyze swing dynamics.',
  status: [
    ['V1', 'Finished as a proof of concept'],
    ['V2', 'Assembled except for its cover. Bench tested, not yet swung as a golf club'],
  ],
};

export const overview = {
  motivation:
    'I play golf, and I wanted swing data from the club itself: something that stays in the bag, unlike most radar monitors, and shows the result on a phone right away.',
  problem:
    'A golf swing is a hard thing to measure from the inside. The sensor has to resolve about a degree at address and survive a very large acceleration a second later, in a space the size of a club head, with no cable.',
  function:
    'A button arms the club. A motion sensor in the head records the swing, a controller finds its phases and stores it, and Bluetooth sends it out. The target outputs are tempo, club head speed, face angle, loft and lie.',
  goals: [
    // measurement, average error, reference, where it stands
    ['Tempo ratio', '±4%', '240 fps video', 'V1: 4.45%, narrowly missed'],
    ['Club head speed', '±2%', 'Launch monitor or radar', 'Not tested'],
    ['Face angle and swing path', '±1°', 'TrackMan-class launch monitor', 'Not tested'],
    ['Loft and lie at address', '±1°', 'Angle gauge on the club', 'Not tested'],
  ],
};

export const steps = [
  {
    version: 'V1',
    title: 'Arduino Uno and MPU-6050',
    image: 'photos/v1-bench.jpg',
    alt: 'An Arduino Uno wired to a small blue GY-521 sensor board on a cutting mat.',
    caption: 'V1 on the bench, with its arm button.',
    text: 'My budget rule was to buy a part only when the data showed it was needed. V1 used an Uno I already owned and a low-cost sensor board, first on the bench and then taped to an approach wedge with a USB cable to a laptop.',
  },
  {
    version: 'V1',
    title: 'Accelerometer clipping identified',
    image: 'photos/v1-sensor-on-face.jpg',
    alt: 'The V1 sensor board taped to the face of a wedge, with four white wires running up the hosel.',
    caption: 'The V1 sensor on the club face.',
    text: 'Ten full swings and eleven more at up to about 75% effort all drove the accelerometer to its ±16 g limit. The gyroscope stayed inside its range. That gave the next sensor its main requirement.',
  },
  {
    version: 'V2',
    title: 'Move to the XIAO nRF52840',
    image: 'photos/v2-breadboard.jpg',
    alt: 'The V2 electronics on a white breadboard with jumper wires and a USB cable.',
    caption: 'V2 on a breadboard, USB powered.',
    text: 'V2 needed Bluetooth, a battery charger and more memory in a small package. I compared several boards, then asked for a second comparison from scratch. It kept my sensor choice and changed the controller.',
  },
  {
    version: 'V2',
    title: 'LSM6DSV320X integrated',
    image: 'photos/v2-sensor-close-up.jpg',
    alt: 'Close-up of the blue sensor board soldered to the controller, with hot glue over the wires.',
    caption: 'The sensor board, wired to the controller.',
    text: 'One chip with a ±4000 °/s gyroscope, a ±16 g accelerometer for address and a ±320 g accelerometer for the swing. I soldered it to the XIAO and glued every joint after the breadboard wires kept dropping out.',
  },
  {
    version: 'V2',
    title: 'Battery power and Bluetooth',
    image: 'photos/v2-soldered.jpg',
    alt: 'Soldered electronics: a silver battery, a controller, three resistors, an LED and a blue sensor board with hot glue on the joints.',
    caption: 'Soldered, glued and on battery.',
    text: 'A 200 mAh LiPo cell replaced the USB cable, and swings now transfer over Bluetooth Low Energy. The first cordless test was ten hand swings with the board taped to a ruler.',
  },
  {
    version: 'V2',
    title: 'Mechanical integration into a club',
    image: 'photos/v2-head.jpg',
    alt: 'The open black club head on its shaft, with a silver battery, the controller and three resistors in the pocket.',
    caption: 'The assembled club, before its cover goes on.',
    text: 'The parts sit in pockets inside a 3D-printed head, and the arm button goes in a printed insert at the end of the grip. The club is assembled except for its back cover, which is waiting on bolts and inserts. It still has to be calibrated.',
  },
];

export const specs = [
  // item, V1, V2
  ['Controller', 'Arduino Uno, 2 KB RAM', 'XIAO nRF52840, 256 KB RAM'],
  ['Accelerometer range', '±16 g', '±16 g and ±320 g'],
  ['Gyroscope range', '±2000 °/s', '±4000 °/s'],
  ['Sampling', '1,000 per second', '1,920 per second'],
  ['Sensor bus', 'I²C, 400 kHz', 'SPI, 8 MHz'],
  ['Power and link', 'USB cable', '200 mAh LiPo, Bluetooth'],
];

export const electronics = [
  { title: 'Microcontroller integration', text: 'Sensor, status LED, arm button and battery share one 21 × 17.8 mm board. I wired and soldered it and specified how the club should behave.' },
  { title: 'Inertial sensing', text: 'Every axis of the gyroscope and both accelerometers is kept in a ring buffer that holds the last 3.5 seconds.' },
  { title: 'SPI communication', text: 'The sensor produces about 54,000 bytes per second. The XIAO’s I²C moves about 40,000, so V2 uses SPI.' },
  { title: 'Configuration and calibration', text: 'Settings were checked against the datasheet and read back from the chip. A six-face test on the breadboard sensor brought every face within 0.7 mg of 1 g. The soldered sensor still needs its own calibration.' },
  { title: 'Battery management', text: 'The board charges over USB-C and sleeps when idle. It once lost far more charge than it should have, so sleep is not signed off.' },
  { title: 'Wireless communication', text: 'Seven stored swings sent over Bluetooth matched their USB copies exactly, at about four seconds per swing.' },
];

export const heads = [
  { image: 'photos/head-v2-1.jpg', name: 'Head v2.1', text: 'Too large, with a square toe. The hosel snapped.', alt: 'A blue printed club head with its hosel snapped off beside it.' },
  { image: 'photos/head-v2-2-first.jpg', name: 'Head v2.2, first print', text: 'Smaller, with a rounded toe.', alt: 'A smaller blue printed club head with a rounded toe.' },
  { image: 'photos/head-v2-2-final.jpg', name: 'Head v2.2, final print', text: 'Printed face down, with grooves for the hosel joint.', alt: 'The final black printed head with two curved slots at the heel.' },
];

export const fits = [
  // constraint, what a print or fit check showed, change
  ['Sensor cannot move', 'Loose at 0.25 mm and 0.1 mm clearance per side', 'Three-size test piece. 0.025 mm held best'],
  ['Hosel must survive', 'Snapped along a layer line', 'Printed on its side as a separate part'],
  ['Clean face and pockets', 'Supports left rough pocket floors', 'Head printed face down, without supports'],
  ['Look like a 7-iron', '95 × 57 mm was too big', '88 × 52 mm'],
];

// Screens of the Swing Lab website and phone app. Every swing in them is simulated: say so until real V2 swings replace them.
export const software = {
  text: 'Swing Lab also has a website that runs on a Mac and a phone app. The website replays each swing in 3D, and both show the numbers behind it. Claude wrote most of the code to the behavior I specified.',
  note: 'Every swing and number in these pictures is simulated. V2 has not recorded a golf swing yet, and the phone app has only run with a simulated club, not on a phone.',
  replay: { file: 'files/swing-lab-3d-replay.mp4', poster: 'photos/app-replay-poster.jpg', caption: 'A simulated swing replayed on the 3D driving range, from three camera angles.' },
  website: [
    { image: 'photos/app-range-night.jpg', title: '3D range at night', text: 'The club at impact, with the path it took drawn behind it.', alt: 'Swing Lab website in its dark theme: a 3D driving range at night with the club at impact and its path drawn as a curve.' },
    { image: 'photos/app-range-day.jpg', title: '3D range by day', text: 'The same swing seen down the line, with a timeline underneath.', alt: 'Swing Lab website in its light theme: a 3D driving range in daylight, seen down the line, with distance signs and flags.' },
    { image: 'photos/app-impact.jpg', title: 'Impact close-up', text: 'The club head from above, with faded copies showing how it moved through the ball.', alt: 'Close-up from above of an iron meeting a golf ball, with faded copies of the club head before and after impact.' },
    { image: 'photos/app-compare.jpg', title: 'Two swings compared', text: 'Two swings drawn on top of each other and lined up in time.', alt: 'Compare page: two club paths, one yellow and one blue, drawn over each other on the 3D range.' },
  ],
  phone: [
    { image: 'photos/phone-today.png', title: 'Today', text: 'The latest swing at a glance.', alt: 'Phone app Today screen with a club speed, a verdict and the spot where the ball met the face.' },
    { image: 'photos/phone-day.png', title: 'Scorecard', text: 'A practice day, swing by swing.', alt: 'Phone app day screen with a scorecard of speed, face, tempo and contact for twelve swings.' },
    { image: 'photos/phone-swing.png', title: 'Swing detail', text: 'Speed, face angle and contact.', alt: 'Phone app swing screen with a rotation curve, a face angle diagram and the contact point on the face.' },
    { image: 'photos/phone-progress.png', title: 'Progress', text: 'How practice days compare.', alt: 'Phone app Progress screen with a line chart of average club speed over five practice days.' },
  ],
};

export const results = {
  v1: {
    name: 'Prototype V1',
    note: 'Arduino Uno and MPU-6050 on an approach wedge. One golfer, one club.',
    items: [
      { value: '21/21', text: 'initial swings reached the MPU-6050’s ±16 g measurement limit.' },
      { value: '4.45%', text: 'mean absolute tempo error across 19 swings against 240 fps video. The goal was 4%.' },
    ],
  },
  v2: {
    name: 'Prototype V2',
    note: 'Soldered board on battery, taped to a ruler and swung by hand. Preliminary, and not a golf swing.',
    items: [
      { value: '10/10', text: 'cordless hand swings recorded and transmitted, with no sensor resets.' },
      { value: '103 g', text: 'tap captured by the high-range accelerometer.' },
    ],
  },
};

// Samples at the ±16 g limit in each of the 21 V1 swings.
export const clipped = [225, 217, 175, 147, 175, 203, 202, 197, 168, 190, 152, 194, 191, 207, 205, 216, 184, 203, 207, 219, 212];

// Tempo-ratio error against video for each filmed V1 swing, in percent.
export const tempo = [
  { name: 'Dusk', values: [-7.6, -2.6, 8.4, -3.0, -5.4, -3.1, 0.2, -3.2, 1.4, -7.7] },
  { name: 'Daylight', values: [0.2, 6.5, 7.0, -4.0, -7.9, 4.4] },
  { name: 'Raw capture', values: [8.5, -2.2, 1.2] },
];

// [milliseconds from the peak, high-range g, low-range g], redrawn from the notebook's figure of swing 10.
export const tapTrace = tap as [number, number, number][];

export const notProven = [
  'V1’s accuracy does not carry over to V2, because the sensor is different.',
  'No club head speed, face angle, loft or lie value has been checked on a real swing.',
  'The hand swings turned about half as fast as my V1 golf swings.',
];

export const challenges = [
  {
    title: 'Accelerometer clipping',
    found: 'All 21 V1 swings hit the ±16 g limit, for 147 to 225 samples each.',
    decision: 'Set a new requirement: at least ±200 g for the swing, plus a low range fine enough for loft and lie. That led to a sensor with both.',
  },
  {
    title: 'Sensor and connection reliability',
    found: 'On the breadboard, jolts reset the sensor and cost 44 to 131 ms of data per swing. I nudged one wire at a time and traced the soldered board’s dropouts to the wire on pin D9.',
    decision: 'Soldered the board and glued the joints. The next ten swings had no resets and no lost data.',
  },
  {
    title: 'Battery drain',
    found: 'The cell fell from 4.16 V to 3.28 V in a day. The button input was reading as grounded, which would keep the board awake. That is the suspected cause, not a confirmed one.',
    decision: 'Moved the button to another pin. A timed voltage test on battery will show whether that fixed it.',
  },
  {
    title: 'Failed hosel joint',
    found: 'I glued a two-pin joint, let it cure and bent it by hand. The hosel lifted, then both pins snapped.',
    decision: 'Changed to a curved tongue and groove that puts more glued area where the first joint peeled. I could not break the printed version by hand.',
    image: 'photos/joint-pins-broken.jpg',
    alt: 'The blue head and hosel after the test, with torn pins and split epoxy at the joint.',
    caption: 'The two-pin joint after my test.',
  },
  {
    title: 'Mechanical redesign',
    found: 'With the electronics in the head, the parts sit slightly proud of the pocket.',
    decision: 'Testing a second cover with more room over the battery, instead of a thicker head.',
    image: 'photos/cover-v2-2.jpg',
    alt: 'The bright green printed back cover with four screw holes.',
    caption: 'The first v2.2 back cover.',
  },
];

// Ideas only. Nothing here belongs in results, skills or finished work until I have done it myself.
export const future = {
  text: 'I plan to design both of these myself and have not started either one. The pictures are mockups of future plans, and nothing shown has been built.',
  items: [
    { title: 'Custom circuit board', image: 'figures/board-mockup.png', alt: 'Computer render of a green circuit board outline with a few parts and five screw holes.', text: 'The soldered build works, but it needs a tangle of wires. One board would replace most of them, bolt into the head and leave out plugs so the head can be thinner.' },
    { title: 'Metal club face', image: 'figures/metal-face-mockup.png', alt: 'Computer render of a gray iron-style club head with a grooved metal face and a separate hosel.', text: 'The printed head is for practice swings, not real golf balls. A metal face would have to survive a strike, bring the head closer to the weight of a real 7-iron and still let Bluetooth through.' },
  ],
};

export const status = [
  { name: 'Completed', items: ['V1 proof of concept, range-tested on 21 swings', 'V2 electronics soldered and running on battery', 'Ten cordless hand swings sent over Bluetooth', 'Printed v2.2 head, with the electronics fitted', 'Club assembled, except for its back cover', 'Grip button press registered by the board'] },
  { name: 'In progress', items: ['Confirming the battery drain is fixed', 'Second back cover', 'Bolting the cover on, once the bolts and inserts arrive'] },
  { name: 'Not started or not validated', items: ['Full swings with V2', 'Calibration of the assembled club', 'Speed check against a launch monitor or radar', 'Loft, lie and face angle on a real club', 'Phone app with the real club'] },
];

export const roles = {
  mine: ['Started the project and wrote its measurable goals', 'Chose the sensor and controller', 'Wired, soldered and assembled the hardware', 'Designed and printed the Arduino cradle in Fusion 360', 'Printed and fit-tested every club head', 'Made and filmed the swings, and picked the video frames by hand', 'Decided what each result meant and what to change'],
  assisted: ['Firmware, website and phone app code, written by Claude to the behavior I specified', 'Data processing and charts', 'CAD support', 'The joint model that suggested the tongue and groove'],
  text: 'I use Claude, an AI assistant, as an engineering resource, and I check what it gives me against a datasheet, a recorded swing, a video or the hardware itself.',
};

// What is in github.com/EvanH5/swing-lab-v2. Update this when the repository changes.
export const repo = {
  text: 'The project’s software, test data and results, updated as the project moves forward. Claude wrote most of this code to the behavior I specified, and I tested it on the hardware.',
  contents: [
    { title: 'Firmware', text: 'V1 for the Arduino Uno, and V2 for the XIAO with its software tests and swing simulator.' },
    { title: 'Loggers and tools', text: 'USB and Bluetooth recorders, and the cordless swing test.' },
    { title: 'Swing Lab website', text: 'Records, replays and scores swings on a Mac.' },
    { title: 'Phone app', text: 'Built in Flutter. Tested in the iPhone simulator with a simulated club, not on a phone.' },
    { title: 'Analysis and data', text: 'Raw swing logs, video frame picks, Python scripts and processed results.' },
    { title: 'This website', text: 'The source of this page, in the portfolio-site folder.' },
    { title: 'Status tables', text: 'The README lists what was tested, how, and what was not.' },
  ],
};
