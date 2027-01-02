/* One drill per pattern (coach/engine.js). steps: what to do, in order; then: what Swing Lab will show if it works; from: the
 * lesson it follows. The steps are adapted for this club: no real balls, and nothing hard for the printed head to hit. The number
 * of swings is this project's choice, not the lesson's. Written so they hold for right- and left-handed golfers. */
const FACE = { name: "MyGolfSpy, clubface drills", url: "https://mygolfspy.com/news-opinion/instruction/3-drills-to-help-you-control-the-clubface-through-impact/" };
const GRIP = { name: "GOLF.com, grip check", url: "https://golf.com/instruction/2-ways-check-grip-square-clubface/" };
const GATE = { name: "Hank Haney, gate drill", url: "https://www.worldwidegolfshops.com/insider/post/hank-haney-gate-drill-for-solid-irons" };
const HEEL = { name: "MyGolfSpy, heel strikes", url: "https://mygolfspy.com/news-opinion/why-do-i-keep-hitting-irons-toward-the-heel/" };
const TWO = { name: "GOLF.com, low point drill", url: "https://golf.com/instruction/2-tees-low-point-drill-nick-kumpis/" };
const COUNT = { name: "MyGolfSpy, tempo drills", url: "https://mygolfspy.com/news-opinion/why-your-swing-tempo-is-hurting-your-ball-striking-and-how-to-fix-it/" };

const DRILLS = {
  "face-open": { name: "Check the grip, then half swings", from: GRIP, steps: [
    "Take your grip and look down at your lead hand, the one at the top. If you see fewer than two knuckles, turn that hand a little away from the target until two show.",
    "Swing from waist high to waist high, 10 times. Stop at the finish and look: the toe should point up, not lie back.",
    "Make 10 normal swings with the same grip."], then: "The average face moves toward square." },
  "face-closed": { name: "Check the grip, then half swings", from: FACE, steps: [
    "Take your grip and look down at your lead hand, the one at the top. If you see three knuckles or more, turn that hand a little toward the target until two show.",
    "Slide your other hand a few inches down the grip, so there is a gap between them, and make 10 slow half swings. The gap stops your hands from flipping the club over.",
    "Put your hands back together and make 10 normal swings."], then: "The average face moves toward square." },
  "face-spread": { name: "Waist high to waist high", from: FACE, steps: [
    "Swing back slowly until your hands are waist high and stop. The leading edge should lean the same way as your back.",
    "Swing through to waist high on the other side and check it again. Do this 5 times.",
    "Make 10 half swings without stopping, then 10 normal ones. Go back to half swings when two in a row miss."], then: "The swings bunch closer together around square." },
  toe: { name: "One-sided gate", from: GATE, steps: [
    "Set the club down behind the ball. Stand a paper cup just inside the heel, on your side of the club.",
    "Make 10 slow swings that miss the cup. Hits on the toe mean the club comes through too close to you, over the cup.",
    "Take the cup away and hit 10 foam balls."], then: "The hits move from the toe toward the middle." },
  heel: { name: "One-sided gate", from: HEEL, steps: [
    "Stand half an inch farther from the ball than usual, with your arms hanging and your weight in the middle of your feet.",
    "Stand a paper cup just past the toe of the club. Make 10 slow swings that miss it. Hits on the heel mean the club comes through too far from you.",
    "Take the cup away and hit 10 foam balls."], then: "The hits move from the heel toward the middle." },
  low: { name: "Brush the same spot", from: TWO, steps: [
    "Without a ball, make 5 slow half swings that lightly brush the grass or mat. Keep a little more weight on your front foot.",
    "Lay a strip of tape just ahead of where the ball sits and make 5 more, just as slow, that brush the ground there.",
    "Hit 10 foam balls from a low tee at an easy speed. Let the club pass low, without hitting the ground."], then: "The hits move up toward the middle." },
  high: { name: "Lower the ball", from: null, steps: [
    "Use a shorter tee. A ball that sits high is met high on the face.",
    "Without a ball, make 5 slow half swings that clip the top of the tee.",
    "Hit 10 foam balls from the shorter tee."], then: "The hits move down toward the middle." },
  "contact-spread": { name: "Gate drill", from: GATE, steps: [
    "Stand two paper cups up, one just past the toe and one just inside the heel, with a finger's width of room on each side.",
    "Swing through the gap without touching a cup, 10 times, slowly at first.",
    "Move the cups a little closer, then take them away and hit 10 foam balls."], then: "More of the hits land within 10 mm of the middle." },
  "speed-costs-face": { name: "Find the speed you can hold", from: COUNT, steps: [
    "Make 10 swings at about 70 % effort and look at the face on each.",
    "Go up a little, 5 swings at a time, for as long as at least 4 of the 5 stay inside your face goal.",
    "Stop at the first speed where they don't. The one below it is your speed for now."], then: "The face stays inside your goal on the faster swings too." },
  "speed-fades": { name: "Short sets", from: null, steps: [
    "Swing in sets of 5 and put the club down for a minute between them.",
    "End the session when a whole set is slower than your first one."], then: "The last sets are as fast as the first. If you slowed down on purpose, leave this one out." },
  "tempo-quick": { name: "Count to four", from: COUNT, steps: [
    "Say \"one, two, three\" on the way back and \"four\" at the ball, out loud, 5 times without a ball.",
    "Pause for a moment at the top on 5 more swings, so nothing rushes the way down.",
    "Make 10 normal swings with the same count in your head."], then: "The backswing takes longer and the ratio goes up." },
  "tempo-long": { name: "Count to four", from: COUNT, steps: [
    "Say \"one, two, three\" on the way back and \"four\" at the ball, out loud and evenly, 10 times without a ball. Reach the top on \"three\", not after it.",
    "Make 10 normal swings with the same count in your head."], then: "The backswing gets shorter in time and the ratio comes down." },
  "tempo-spread": { name: "The same count every time", from: COUNT, steps: [
    "Pick a count that feels normal, such as \"one, two, three\" back and \"four\" at the ball.",
    "Make 10 swings and say it out loud every time, at the same pace.",
    "Make 10 more and only think it."], then: "The ratios bunch closer together." },
};

export { DRILLS };
