// How far a real ball goes when its speed and launch were measured on video. The spin wasn't, so it is what an iron gives a ball
// that leaves this fast and this high (ballflight.js impact()), and the +- lets it be a quarter more or less.
import { YD, fly, impact } from "./ballflight.js";

/** ball: { speed m/s, launch deg, pm: { speed, launch } } -> { carry, pm (yd), rpm }, or null for a launch no iron gives. */
function carryOf(ball) {
  if (!(ball.speed > 8) || !(ball.launch > 3 && ball.launch < 50)) return null;
  let loft = ball.launch + 8, speed = ball.speed / 1.3, b = null;
  for (let i = 0; i < 12; i++) {
    b = impact({ speed, loft, face: 0, attack: -3, path: 0, mass: 0.268, kind: "iron", toe: 0, high: 0 });
    loft += (ball.launch - b.launch) * 0.9; speed *= ball.speed / b.speed;
  }
  if (Math.abs(b.launch - ball.launch) > 0.5) return null;
  const go = (v, up, k) => fly({ speed: v, launch: up, start: 0, rpm: b.rpm * k, tilt: 0 }).carry / YD, at = go(ball.speed, ball.launch, 1);
  const off = (x) => Math.abs(x - at), wide = (f) => Math.max(off(f(1)), off(f(-1)));
  return { carry: at, rpm: b.rpm, pm: Math.hypot(wide((s) => go(ball.speed + s * ball.pm.speed, ball.launch, 1)), wide((s) => go(ball.speed, ball.launch + s * ball.pm.launch, 1)), wide((s) => go(ball.speed, ball.launch, 1 + 0.25 * s))) };
}

export { carryOf };
