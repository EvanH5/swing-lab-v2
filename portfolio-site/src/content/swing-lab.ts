// Everything in the Swing Lab section. Numbers match the 12-page portfolio PDF (January 2027).
// V2's swing-by-swing data is in v2-tests.json. Keep V1 and V2 results apart: they are different hardware.
import tap from './tap.json';

export const intro = {
  title: 'Swing Lab — Embedded Golf Swing Instrumentation System',
  text: 'An independently initiated engineering project focused on developing an embedded instrumentation system within a golf club to measure and analyze swing dynamics.',
  status: [
    ['V1', 'Finished as a proof of concept'],
    ['V2', 'Finished, calibrated and tested on real swings. Met its speed and tempo goals, missed others'],
  ],
};

export const overview = {
  motivation:
    'I play golf, and I wanted swing data from the club itself: something that stays in the bag, unlike most radar monitors, and shows the result on a phone right away.',
  problem:
    'A golf swing is a hard thing to measure from the inside. The sensor has to resolve about a degree at address and survive a very large acceleration a second later, in a space the size of a club head, with no cable.',
  function:
    'A button arms the club. A motion sensor in the head records the swing, a controller finds its phases and stores it, and Bluetooth sends it out. Swing Lab then shows tempo, club head speed, swing path, where the ball hit the face and a 3D replay.',
  goals: [
    // measurement, average and worst error, reference
    ['Club head speed', '2%', '5%', 'Launch monitor'],
    ['Tempo ratio', '4%', '8%', '240 fps video'],
    ['Backswing and downswing time', '10 ms', '25 ms', '240 fps video'],
    ['Face angle, swing path and launch angle', '1°', '2°', 'TrackMan-class launch monitor'],
    ['Loft and lie at address', '1°', '1.5°', 'Angle gauge on the club'],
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
    caption: 'The electronics in the head, before its cover was bolted on.',
    text: 'The parts sit in pockets inside a 3D-printed head, and the arm button goes in a printed insert at the end of the grip. Four bolts hold the cover. I calibrated the finished club, then recorded 100 swings with it in one day of tests, with no data gaps and no sensor resets.',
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
  { title: 'Configuration and calibration', text: 'Settings were checked against the datasheet and read back from the chip. A six-face test on the breadboard sensor brought every face within 0.7 mg of 1 g. The soldered sensor was calibrated again inside the finished club.' },
  { title: 'Battery management', text: 'The board charges over USB-C and sleeps when idle. It still draws more than it should while asleep, and I have not found the cause.' },
  { title: 'Wireless communication', text: 'Seven stored swings sent over Bluetooth matched their USB copies exactly, at about four seconds per swing. The finished club sends its swings straight to the app on my iPhone.' },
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
  text: 'Swing Lab also has a website that runs on a Mac and a phone app. Both replay each swing in 3D and show the numbers behind it. The app runs on my iPhone, films each swing and gets the data straight from the club. Claude wrote most of the code to the behavior I specified.',
  note: 'Every swing and number in the pictures below is simulated, made to develop the software before V2 was finished. Real results are under V2 test results.',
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

// Every goal V2 was tested against, including the ones it missed.
// measurement, goal (average / worst), result (average / worst), outcome, how it was checked
export const scorecard: [string, string, string, 'Met' | 'Partly met' | 'Not met' | 'Not proven' | 'Not verified' | 'Not tested', string][] = [
  ['Club head speed', '2 / 5%', '1.0 / 2.3%', 'Met', 'Rapsodo MLM2PRO, 15 swings'],
  ['Tempo ratio', '4 / 8%', '0.8 / 2.2%', 'Met', '240 fps video, 12 swings'],
  ['Backswing time', '10 / 25 ms', '6.1 / 16.2 ms', 'Met', 'Same 12 swings'],
  ['Downswing time', '10 / 25 ms', '3.7 / 7.6 ms', 'Met', 'Same 12 swings'],
  ['Feeling a ball hit', 'Every hit', '23 of 23', 'Met', 'New plastic-ball hits'],
  ['Swing path', '2 / 3°', '1.5 / 4.1°', 'Partly met', '240 fps video, 36 swings. The worst swing missed'],
  ['Contact spot', 'Within 9 mm', '14 of 20 hits. Average 10.1 mm', 'Not met', 'Marker prints on the face'],
  ['Loft and lie', '1 / 1.5°', 'Loft within 1.5° in 7 of 10 positions, lie in 4', 'Not proven', 'Phone level, no angle gauge'],
  ['Face angle', '1 / 2°', '3.3 / 4.1°', 'Not verified', 'Ball direction on video, only 5 clean hits'],
  ['Launch angle', '1 / 2°', 'No result', 'Not tested', 'Needs real golf balls'],
];

export const v2tests = {
  lead: 'I swung the finished club and compared it with the most accurate references I had. An inaccurate reference adds its own error to the club’s, so that choice matters as much as the club.',
  headline: [
    { value: '1.0%', text: 'average club head speed error against a launch monitor. The goal was 2%.' },
    { value: '0.8%', text: 'average tempo error against 240 fps video. The goal was 4%.' },
    { value: '1.5°', text: 'average swing path error. The goal was 2°. The worst swing was 4.1° off, over the 3° limit.' },
    { value: '100', text: 'swings recorded in one day of tests, with no data gaps and no sensor resets.' },
  ],
  methods: [
    { title: 'Speed', text: 'A Rapsodo MLM2PRO launch monitor read each swing at the same time as the club.' },
    { title: 'Tempo', text: 'I filmed face on at 240 fps. The takeaway, top and impact were marked frame by frame.' },
    { title: 'Swing path', text: 'I filmed down the target line with tape on the mat, and the head was tracked frame by frame.' },
    { title: 'Contact spot', text: 'I put marker on plastic balls, then compared the print on the face with the spot the club worked out.' },
  ],
  pathNote: 'The 2 / 3° swing path goal is for this prototype, because the video is only good to about 1 to 1.5°. The final club’s goal is 1 / 2°, and V2 does not meet it.',
  // round, ratio, backswing, downswing, outcome
  rounds: [
    ['Goal', '4 / 8%', '10 / 25 ms', '10 / 25 ms', ''],
    ['Round 1, firmware 0.9.5', '2.3 / 4.7%', '6.0 / 17.1 ms', '8.8 / 16.8 ms', 'Met'],
    ['Round 2, firmware 0.9.6', '3.3 / 9.5%', '13.1 / 39.4 ms', '8.9 / 24.9 ms', 'Missed'],
    ['Round 3, firmware 0.9.6', '1.5 / 4.0%', '6.1 / 18.8 ms', '4.4 / 11.6 ms', 'Met'],
    ['Round 3 replayed in 0.9.7, the final code', '0.8 / 2.2%', '6.1 / 16.2 ms', '3.7 / 7.6 ms', 'Met'],
  ],
  roundsNote: 'Twelve new swings in each round. In the final code, the top of the swing comes from the head’s movement and not from the gyroscope alone. The code was locked before the round 3 swings were opened.',
  meaning: [
    'The results I am proudest of are the accuracy of the 3D replay and the club head speed. On 11 swings filmed from the front, the replayed head was typically about 4 cm from the head in the video.',
    'The contact spot is no surprise. It is extremely difficult to work out from motion data alone, when a radar or a high-speed camera can simply see it. Getting this close is something I am happy with.',
    'For swing path, I think the error in measuring from video accounts for most of the miss. Hitting real balls next to the Rapsodo or a TrackMan will settle it.',
  ],
};

export const notProven = [
  'One golfer swung one 7-iron, mostly on one day. Other players and clubs may give different errors.',
  'The final tempo figures come from running the recorded swings through firmware 0.9.7. As recorded on 0.9.6, the same swings also met every goal.',
  'The swing path program takes off a steady 1.5° that was chosen from these same swings. New swings have to confirm it.',
  'A newer contact formula averages 8.5 mm, but it was chosen on the same 20 hits. Low hits are still about 18 mm off.',
  'On ball hits, the video shows the club coming down about 1.4° steeper than the club reports. I have not found the cause.',
  'The head weighs about 83 g against about 260 g for a real 7-iron, so my swing may differ with it.',
];

export const earlier = {
  text: 'V1 is different hardware, so none of its accuracy carries over to V2. Before V2 went into a club, I also taped its soldered board to a ruler and swung it by hand: all ten cordless swings were recorded and sent, with no sensor resets.',
  items: [
    { value: '21/21', text: 'V1 swings reached the sensor’s ±16 g limit. That set the main requirement for V2.' },
    { value: '4.45%', text: 'average V1 tempo error across 19 filmed swings. The goal was 4%, so it narrowly missed.' },
  ],
};

// Samples at the ±16 g limit in each of the 21 V1 swings.
export const clipped = [225, 217, 175, 147, 175, 203, 202, 197, 168, 190, 152, 194, 191, 207, 205, 216, 184, 203, 207, 219, 212];

// Tempo-ratio error against video for each filmed V1 swing, in percent.
export const tempo = [
  { name: 'Dusk', values: [-7.6, -2.6, 8.4, -3.0, -5.4, -3.1, 0.2, -3.2, 1.4, -7.7] },
  { name: 'Daylight', values: [0.2, 6.5, 7.0, -4.0, -7.9, 4.4] },
  { name: 'Raw capture', values: [8.5, -2.2, 1.2] },
];

// [milliseconds from the peak, high-range g, low-range g], redrawn from the original plot of swing 10.
export const tapTrace = tap as [number, number, number][];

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
    title: 'Missed ball hits',
    found: 'In the first tests with balls, the club felt only 19 of 30 hits. After a hit the gyroscope shakes for up to a fifth of a second, and the code took that for the swing.',
    decision: 'Changed the firmware to look for the first jolt on the high-range accelerometer. On new hits it felt 23 of 23.',
  },
  {
    title: 'Tempo that got worse',
    found: 'The second round of filmed swings missed the tempo goals, with one swing 9.5% off, even though the new code had looked better on old data.',
    decision: 'Went back over the club data and the videos, combined the original method with a new fix, and tested it on twelve new swings.',
  },
  {
    title: 'Replay mistakes I caught',
    found: 'The 3D replay pulled the club back to where it started, which is right at contact but not on a swing without a ball. It also mixed up open and closed, marked impact late and let the club sink into the ground.',
    decision: 'Reviewed my swings against the videos and had each one fixed. Without a ball, the replayed club now goes where the sensor says it went.',
  },
  {
    title: 'Battery drain',
    found: 'The club uses too much power asleep: 4.08 V fell to 3.97 V in 11 hours. Moving the button to another pin did not fix it, and the cause is not confirmed.',
    decision: 'This version is a prototype, so I left it for now and will come back to it if V3 does the same.',
  },
  {
    title: 'Failed hosel joint',
    found: 'I glued a two-pin joint, let it cure and bent it by hand. The hosel lifted, then both pins snapped.',
    decision: 'Changed to a curved tongue and groove that puts more glued area where the first joint peeled. I could not break it by hand, and it held through every V2 test swing.',
    image: 'photos/joint-pins-broken.jpg',
    alt: 'The blue head and hosel after the test, with torn pins and split epoxy at the joint.',
    caption: 'The two-pin joint after my test.',
  },
  {
    title: 'Cover that did not close flat',
    found: 'With the electronics in the head, the parts sat slightly proud of the pocket.',
    decision: 'Added a 1 mm recess inside the cover over the electronics, instead of a thicker head. Four bolts hold the final cover.',
    image: 'photos/cover-v2-2.jpg',
    alt: 'The bright green printed back cover with four screw holes.',
    caption: 'The first v2.2 back cover.',
  },
];

// Ideas only. Nothing here belongs in results, skills or finished work until I have done it myself.
export const future = {
  first: 'The first step is a heavier head. V2’s is between a quarter and a third of the weight of a real one, and I want the next club to feel like a golf club so that the data comes from a more realistic swing.',
  text: 'After that come a circuit board and a metal face. I plan to design both of these myself and have not started either one. The pictures are mockups of future plans, and nothing shown has been built.',
  items: [
    { title: 'Custom circuit board', image: 'figures/board-mockup.png', alt: 'Computer render of a green circuit board outline with a few parts and five screw holes.', text: 'The hand-soldered wires broke, came apart and could short inside such a small space. One board would replace most of them and make each club much easier to assemble.' },
    { title: 'Metal club face', image: 'figures/metal-face-mockup.png', alt: 'Computer render of a gray iron-style club head with a grooved metal face and a separate hosel.', text: 'The printed head is for practice swings and plastic balls. A metal face and hosel could take a real golf ball, which gives the player real feel and lets a launch monitor check face angle, path and launch angle.' },
  ],
};

export const status = [
  { name: 'Completed', items: ['V1 proof of concept, range-tested on 21 swings', 'V2 club finished, calibrated and swung', 'Speed checked against a launch monitor', 'Tempo and swing path checked against video', 'Contact spot checked against marked balls', 'Phone app running on my iPhone with the club'] },
  { name: 'Still open on V2', items: ['Contact spot and worst-case swing path, which missed their goals', 'Battery drain while asleep', 'Divots in the 3D replay', 'A real power cut during a save'] },
  { name: 'Not validated', items: ['Face angle', 'Launch angle', 'Loft and lie to 1°', 'Real golf balls', 'Other players and other clubs'] },
];

export const roles = {
  mine: ['Started the project and wrote its measurable goals', 'Chose the sensor and controller', 'Wired, soldered and assembled the hardware', 'Designed most of the final club head in Fusion 360, and the V1 Arduino cradle', 'Worked on the final button insert, hosel joint and cover', 'Printed and fit-tested every club head', 'Made and filmed every swing, and ran the launch monitor and marked-ball tests', 'Picked the V1 video frames by hand', 'Decided what each result meant and what to change'],
  assisted: ['Firmware, website and phone app code, written by Claude to the behavior I specified', 'Data processing and charts', 'Reading the V2 tempo and path videos frame by frame, from my recordings', 'Quick mock-ups and test fits for the sensor, controller and button', 'Help with CAD files for the cover, button insert and hosel joint', 'The physics model of the hosel joint, and the tongue idea'],
  text: 'I use Claude, an AI assistant, as an engineering resource, and I check what it gives me against a datasheet, a recorded swing, a video or the hardware itself.',
};

// What is in github.com/EvanH5/swing-lab-v2. Update this when the repository changes.
export const repo = {
  text: 'The project’s software, test data and results, updated as the project moves forward. Claude wrote most of this code to the behavior I specified, and I tested it on the hardware.',
  contents: [
    { title: 'Firmware', text: 'V1 for the Arduino Uno, and V2 for the XIAO with its software tests and swing simulator.' },
    { title: 'Loggers and tools', text: 'USB and Bluetooth recorders, and the cordless swing test.' },
    { title: 'Swing Lab website', text: 'Records, replays and scores swings on a Mac.' },
    { title: 'Phone app', text: 'Built in Flutter. Runs on my iPhone with the real club.' },
    { title: 'Analysis and data', text: 'Raw swing logs, video frame picks, Python scripts and processed results.' },
    { title: 'This website', text: 'The source of this page, in the portfolio-site folder.' },
    { title: 'Status tables', text: 'The README lists what was tested, how, and what was not.' },
  ],
};
