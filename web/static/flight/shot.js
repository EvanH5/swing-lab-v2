// A v2 swing hitting a digital ball: the board's numbers at impact -> ballflight.js -> carry, side and shape, with a ±.
//
// The printed head weighs 82 g against a real iron's 268 g, so it is swung faster; realSpeed() takes that back out before the
// ball is hit. Nothing has checked it yet, and it can't be until a head of a real weight is swung. The page calls it "predicted
// based on swing data" (user, 2026-12-30) and shows its ±. A foam or plastic ball's flight isn't worked out at all: those hits are for the contact (ui/contactcard.js).
//
// Where on the face the ball is met comes from the server (swinglab/strike.py: how the hit twisted the head) or from the
// player; without either it is the middle.
import { isNum } from "../core/fmt.js";
import { rangeOf } from "../core/rangeof.js";
import { fly, impact } from "./ballflight.js";

// typical head weights, kg
const HEADS = { driver: 0.2, "3wood": 0.212, "5wood": 0.218, "3hybrid": 0.23, "4hybrid": 0.235, "3iron": 0.24, "4iron": 0.247, "5iron": 0.254, "6iron": 0.261, "7iron": 0.268, "8iron": 0.275, "9iron": 0.283, pitchingwedge: 0.29, approachwedge: 0.295, sandwedge: 0.3, lobwedge: 0.3 };
const PRINTED = { mass: 0.082 };          // the printed v2.2 head B with everything in it, from its CAD (swinglab/strike_model.json; the test compares them)
// Speed against weight: how hard a club is to swing round the hands (head weight + a third of the shaft's, times length
// squared) to the power -0.26. Daish's golfers and Cross & Bower's rods gave 0.26 and 0.27 (in Cross & Nathan, Sports
// Technology 2009). MacKenzie 2015 (driver heads of 174 to 200 g) fits it too. 82 g is far lighter than any of the golf clubs
// tried, so the ± runs from 0.18 to 0.34.
const EFFORT = 0.26, EFFORT_PM = 0.08, SHAFT = 0.112;
const MODEL_PCT = 13;    // the model itself: against averages it wasn't fitted to, 7 % off at worst for tour players, 13 % for amateurs
// deg: the ± of the swing path and of the angle of descent (at a hit, without one), as the page shows them: twice the errors in swinglab/swingpath.py, from video (the test compares them)
const PATH_PM = 4, ATTACK_PM = [7, 4];
const WILD = { face: 45, path: 45, attack: 30 };          // deg: past these the board lost the club, and there's no shot to work out
const key = (c) => String(c || "").toLowerCase().replace(/[^a-z0-9]+/g, "");
const kindOf = (c) => (/driver|wood|hybrid/.test(key(c)) ? "wood" : "iron");
const knownHead = (c) => key(c) in HEADS;
const headMass = (c) => HEADS[key(c)] || HEADS.approachwedge;          // the same stand-in as clubs.py CLUB_FALLBACK
const isPrinted = (sw) => !sw.v2_head || /^v2/.test(sw.v2_head);      // every v2 swing so far; a metal head will say its own name

const NEEDS = { speed: "v2_speed_c_mps", loft: "v2_dyn_loft_deg", face: "v2_face_deg", attack: "v2_attack_deg_experimental", path: "v2_path_deg_experimental" };
const RANGE = { speed: "speed", loft: "dyn_loft", face: "face", attack: "attack", path: "path" };

/** The speed the same effort gives a real head of this weight, when the printed one went at `speed`. */
const realSpeed = (speed, mass, power = EFFORT) => speed * ((PRINTED.mass + SHAFT / 3) / (mass + SHAFT / 3)) ** power;

/** The club at impact for ballflight.js, or null when this swing doesn't have every number it takes. */
function clubAtImpact(sw) {
  if (key(sw.club) === "putter" || sw.v2_motion || !Object.values(NEEDS).every((k) => isNum(sw[k])) || !(sw.v2_speed_c_mps > 0)) return null;
  const c = Object.fromEntries(Object.entries(NEEDS).map(([k, f]) => [k, sw[f]]));
  if (Object.entries(WILD).some(([k, most]) => Math.abs(c[k]) > most)) return null;
  c.face = -c.face;                      // the board: + = closed (left, right-hander)
  return { ...c, kind: kindOf(sw.club), mass: headMass(sw.club), toe: 0, high: 0 };
}

/**
 * simulate(sw, { toe, high (m), pm ({ toe, high } m: how sure the strike spot is) })
 * -> { club, ball, flight, range: { carry, side } | null } | null
 */
function simulate(sw, opts = {}) {
  const base = clubAtImpact(sw);
  if (!base) return null;
  const printed = isPrinted(sw), club = { ...base, toe: opts.toe || 0, high: opts.high || 0 };
  const slow = (v, power) => (printed ? realSpeed(v, base.mass, power) : v);
  const hit = (c, every, power) => { const ball = impact({ ...c, speed: slow(c.speed, power) }); return { ball, flight: fly(ball, every) }; };
  const { ball, flight } = hit(club, 0.02);
  // ±: each number off by its own 95 % range, one at a time, added as squares, and the model's own error
  let carry = ((flight.carry * MODEL_PCT) / 100) ** 2, side = 0, known = true;
  const off = (a, b) => {
    carry += Math.max(Math.abs(a.flight.carry - flight.carry), Math.abs(b.flight.carry - flight.carry)) ** 2;
    side += Math.max(Math.abs(a.flight.side - flight.side), Math.abs(b.flight.side - flight.side)) ** 2;
  };
  for (const k of Object.keys(NEEDS)) {
    let r = rangeOf(RANGE[k], sw, sw[NEEDS[k]]);
    if (r == null) { known = false; break; }
    if (k === "path") r = Math.max(r, PATH_PM);
    if (k === "attack") r = Math.max(r, ATTACK_PM[sw.v2_ball === "yes" ? 0 : 1]);
    off(hit({ ...club, [k]: club[k] + r }, 1), hit({ ...club, [k]: club[k] - r }, 1));
  }
  if (known && printed) off(hit(club, 1, EFFORT - EFFORT_PM), hit(club, 1, EFFORT + EFFORT_PM));
  if (known && opts.pm) for (const k of ["toe", "high"]) off(hit({ ...club, [k]: club[k] + opts.pm[k] }, 1), hit({ ...club, [k]: club[k] - opts.pm[k] }, 1));
  return { club: { ...club, speed: slow(club.speed), swung: club.speed }, ball, flight, range: known ? { carry: Math.sqrt(carry), side: Math.sqrt(side) } : null };
}

export { ATTACK_PM, PATH_PM, PRINTED, clubAtImpact, headMass, isPrinted, knownHead, realSpeed, simulate };
