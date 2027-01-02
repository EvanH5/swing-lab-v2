// The clubhead's path through a swing, from the club's own sensor: a Dart port of web/swinglab/swingpath.py (read its header
// for how it works and what the numbers rest on). The same constants, in the block below; test/swing_path_test.dart holds the
// two together with web/test/swingpath_cases.json. An estimate, checked against video of one day's swings.
import 'dart:math' as math;

import 'shock.dart' show Mount, firstShock;

// --- copied from swingpath.py: change them there first ---
// No hit: what gives the sensor's drift away (swingpath.py HANDS and the lines round it)
const _grip = 0.80;
const _hands = [
  [0.0637, 0.450, 0.693],
  [-0.2369, 0.592, 0.576],
  [-1.2314, 0.731, 0.515],
];
const _usual = [
  [-0.04, 0.11, 1.07],
  [-0.32, 0.14, 0.95],
];
const _near = [
  [0.45, 0.30, 0.18],
  [0.55, 0.35, 0.30],
];
const _drift = [-0.17, -0.09, 0.04];
const _driftS = 1.66;

const _stillFrom = 650.0, _stillTo = 150.0; // ms before the takeaway: the club rests, this is gravity
const _lowEnd = 15.2, _blend = 1.5; // g: from here down to 1.5 g less the 320 g sensor fades out
const _hgScale = 0.983, _hgOffset = [0.278, -0.030, -0.228]; // the 320 g sensor, after matching it at address (g)
const _sensorToFace = [-0.00411, 0.00427, -0.00451]; // m, sensor axes: head v2.2 B
const pathLean = 1.5; // deg: the path reads this much too far in to out; taken off it (library.py LEAN)
const _contactLean = 4.4; // deg: no hit, the shaft leans this much further ahead than at address
const _maxOff = 30.0; // deg: at contact the shaft is this close to its address direction
const _short = 200.0; // ms of rest at the least, to begin where the board saw the club come to rest
const _late = 8.0; // ms: a jolt this long after that lean is the mat or a knock, not the ball
const _rock = 20.0, _shake = 0.08; // deg/s and g (rms): more than this and the club wasn't resting
const _boardMs = 3.0; // a hit the board felt is this close to the time it gave (shock.py BOARD_MS)
const _downMs = (200.0, 600.0), _backMs = 2500.0; // before a hit the top can be, before the top the swing can start
const _setsOff = 20.0, _swung = 1000.0; // deg/s: the club sets off; less than this before the hit was no swing
const _gap = 3.0; // ms without a sample: the path can't be carried over it
const _every = 4.0; // ms between the points
const _arc = 0.762; // m of the head's way before contact that the swing plane is taken from (2.5 ft)
const _descentPm = (3.5, 2.0),
    _pathPm = (2.0, 2.0),
    _lowPm = (3.5, 2.0),
    _planePm = (1.5, 1.5); // one standard deviation: (hit, no hit)
// ---------------------------------------------------------

/// For logic/after.dart: a reading of the 320 g sensor matched to the other one, and from the sensor to the middle of the face.
List<double> highG(List<double> v) => [for (var k = 0; k < 3; k++) v[k] * _hgScale - _hgOffset[k]];
const faceFromSensor = _sensorToFace;

const _g = 9.80665, _mph = 2.2369363;

/// deg: the ± of face to path as the pages show it: the path's 4 and the face's 5 (web/static/core/rangeof.js TESTED) together.
const facePathPm = 6;

/// One place on the path: metres from the address, x where the face pointed there, y to the left of that, z up.
typedef PathPoint = ({double t, double x, double y, double z});

/// The club at contact by the board's own rules (v2swing.cpp): face (+ closed) and lean against square to the shaft at address.
typedef ClubAt = ({double face, double lean, double loft, double lie, double faceRate, double path, double attack});

class SwingPath {
  /// Why there is no path; null when there is one.
  final String? why;
  final bool hit;
  final double contactMs, topMs, pathDeg, descentDeg, speedMph, topSpeedMph;

  /// Inches past contact (- = before it); null when it can't be told.
  final double? lowPointIn;

  /// The swing plane: its tilt from the ground (90 = upright), and which way it runs along the ground (+ = in to out, only for
  /// drawing it); null when the way is too straight to tell.
  final double? planeDeg, planeWayDeg;

  /// One standard deviation of each.
  final double pathPm, descentPm, lowPm, planePm;

  /// From there on the club can't be followed (a hit, a knock or missing samples); null: to the end of the recording.
  final double? endMs;

  /// The fastest turn up to contact, deg/s.
  final double peakDps;
  final ClubAt? club;

  /// The club at rest: face from square to the shaft, loft, lie.
  final ({double face, double loft, double lie})? address;

  /// How far above its address place the head meets the ball, metres: 0 without a hit, on the mat or when the tee isn't known.
  final double riseM;

  /// Where the head passes at contact, metres from its address place. At a hit that is the ball; without one it is the sensor's way
  /// less its drift, which the hands at the top give away ([placeFrom] "hands"), or else only the usual drift ("time").
  final List<double> place;
  final String placeFrom;

  /// The drawing: taken to [place] at contact, bit by bit from the takeaway on.
  final List<PathPoint> points;

  /// The swing path from the swing's video, as Swing Lab on the Mac read it, and its one standard deviation: then [pathDeg] and [pathPm]
  /// are the video's, and [clubPathDeg] and [clubPathPm] the club's own. Null: there is none.
  final ({double deg, double pm})? video;
  final double clubPathDeg, clubPathPm;

  /// When the points set off for [place] (the takeaway), ms.
  final double fromMs;

  /// What has been taken off the path as the sensor gave it, degrees.
  final double leanOffDeg;
  const SwingPath({
    required this.hit,
    required this.contactMs,
    required this.topMs,
    required this.pathDeg,
    required this.descentDeg,
    required this.lowPointIn,
    required this.planeDeg,
    required this.planeWayDeg,
    required this.speedMph,
    required this.topSpeedMph,
    required this.pathPm,
    required this.descentPm,
    required this.lowPm,
    required this.planePm,
    required this.endMs,
    required this.peakDps,
    required this.club,
    required this.address,
    required this.riseM,
    required this.place,
    required this.placeFrom,
    required this.points,
    required this.fromMs,
    this.leanOffDeg = pathLean,
  }) : why = null,
       video = null,
       clubPathDeg = pathDeg,
       clubPathPm = pathPm;
  const SwingPath.no(String this.why)
    : hit = false,
      contactMs = 0,
      topMs = 0,
      pathDeg = 0,
      descentDeg = 0,
      lowPointIn = null,
      planeDeg = null,
      planeWayDeg = null,
      speedMph = 0,
      topSpeedMph = 0,
      pathPm = 0,
      descentPm = 0,
      lowPm = 0,
      planePm = 0,
      endMs = null,
      peakDps = 0,
      club = null,
      address = null,
      riseM = 0,
      place = const [0, 0, 0],
      placeFrom = 'ball',
      points = const [],
      video = null,
      clubPathDeg = 0,
      clubPathPm = 0,
      leanOffDeg = 0,
      fromMs = 0;

  /// [p] with the path from its video, the way web/swinglab/pathvideo.py with_video() does it: the target line in the club's world is turned.
  /// Without a hit its [there], where the video saw the head pass, takes the points along (swingpath.py moved()).
  SwingPath._seen(SwingPath p, double deg, double pm, List<double>? there)
    : why = null,
      hit = p.hit,
      contactMs = p.contactMs,
      topMs = p.topMs,
      pathDeg = deg,
      descentDeg = p.descentDeg,
      speedMph = p.speedMph,
      topSpeedMph = p.topSpeedMph,
      lowPointIn = p.lowPointIn,
      planeDeg = p.planeDeg,
      planeWayDeg = p.planeWayDeg == null ? null : p.planeWayDeg! - (p.clubPathDeg - deg),
      pathPm = pm,
      descentPm = p.descentPm,
      lowPm = p.lowPm,
      planePm = p.planePm,
      endMs = p.endMs,
      peakDps = p.peakDps,
      club = p.club,
      address = p.address,
      riseM = p.riseM,
      place = there ?? p.place,
      placeFrom = there == null ? p.placeFrom : 'video',
      fromMs = p.fromMs,
      points = there == null
          ? p.points
          : [
              for (final s in p.points)
                () {
                  final u = ((s.t - p.fromMs) / (p.contactMs - p.fromMs)).clamp(0.0, 1.0), k = u * u * (3 - 2 * u);
                  return (
                    t: s.t,
                    x: s.x + (there[0] - p.place[0]) * k,
                    y: s.y + (there[1] - p.place[1]) * k,
                    z: s.z + (there[2] - p.place[2]) * k,
                  );
                }(),
            ],
      video = (deg: deg, pm: pm),
      clubPathDeg = p.clubPathDeg,
      clubPathPm = p.clubPathPm,
      leanOffDeg = p.leanOffDeg + p.clubPathDeg - deg;

  /// This path as the pages show it: from the video ([deg], one standard deviation [pm], and [place]: where the
  /// head passed, metres from its address place) where it could be read.
  SwingPath withVideo(double? deg, double? pm, [List<double>? place]) =>
      why != null || video != null || deg == null || pm == null
      ? this
      : SwingPath._seen(this, deg, pm, hit ? null : place);
}

/// How far the face was closed (+) or open (-) to the path, degrees. [face]: from where it pointed at address, as the club's own
/// path is (one from the video isn't).
double? faceToPath(double? face, SwingPath? p) =>
    face == null || p == null || p.why != null ? null : face + p.clubPathDeg;

/// "closed", "open" or "square", for a face angle shown with [digits] decimals.
String faceWord(double v, [int digits = 1]) => double.parse(v.toStringAsFixed(digits)) == 0
    ? 'square'
    : v > 0
    ? 'closed'
    : 'open';

typedef _V = List<double>;

double _dot(_V a, _V b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
_V _cross(_V a, _V b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
_V _less(_V a, _V b, double k) => [a[0] - k * b[0], a[1] - k * b[1], a[2] - k * b[2]];
_V? _unit(_V a) {
  final n = math.sqrt(_dot(a, a));
  return n > 1e-9 ? [a[0] / n, a[1] / n, a[2] / n] : null;
}

double _rad(double deg) => deg * math.pi / 180;
double _deg(double rad) => rad * 180 / math.pi;
double _asinDeg(double v) => _deg(math.asin(v.clamp(-1.0, 1.0)));

/// [v] turned by the unit quaternion [q] (w, x, y, z).
_V _turn(_V q, _V v) {
  final u = [q[1], q[2], q[3]], t = [for (final x in _cross(u, v)) 2 * x], c = _cross(u, t);
  return [for (var k = 0; k < 3; k++) v[k] + q[0] * t[k] + c[k]];
}

/// [q] followed, in the club's own axes, by the turn [r] (rad, as a vector).
_V _then(_V q, _V r) {
  final a = math.sqrt(_dot(r, r)), s = a < 1e-9 ? 0.5 : math.sin(a / 2) / a, c = math.cos(a / 2);
  final w = q[0], x = q[1], y = q[2], z = q[3], i = r[0] * s, j = r[1] * s, k = r[2] * s;
  final out = [
    w * c - x * i - y * j - z * k,
    w * i + x * c + y * k - z * j,
    w * j - x * k + y * c + z * i,
    w * k + x * j - y * i + z * c,
  ];
  final n = math.sqrt(out.fold(0.0, (s, v) => s + v * v));
  return [for (final v in out) v / n];
}

/// The path of the middle of the face. [rows]: t (ms), gyro (deg/s) x 3, low-g (g) x 3, high-g (g) x 3. [bias]: the gyro's,
/// deg/s. [boardHitMs]: when the board felt a hit, if it did. [addressMs]: when the club came to rest. The golfer's side is read
/// from the lean of the shaft. [teeIn]: inches from the mat to the bottom of the ball at a hit, 0 = on the mat, null = not known;
/// it moves only the points.
SwingPath swingPath(
  List<List<double>> rows,
  Mount mount,
  List<double> bias,
  double? takeawayMs,
  double? topMs, {
  double? boardHitMs,
  double? addressMs,
  double? teeIn,
}) {
  if (takeawayMs == null || topMs == null || takeawayMs >= topMs) {
    return const SwingPath.no("The start or the top of the swing wasn't found.");
  }
  final n = rows.length, shaft = mount.shaft, face = mount.face;
  var since = takeawayMs - _stillFrom;
  if (addressMs != null && addressMs <= takeawayMs - _stillTo - _short) {
    since = math.max(since, addressMs);
  }
  final still = [
    for (var i = 0; i < n; i++)
      if (since <= rows[i][0] && rows[i][0] < takeawayMs - _stillTo) i,
  ];
  if (still.length < 20) return const SwingPath.no('The club rested too briefly before the swing.');
  final start = still.last + 1;
  var later = start;
  while (later < n && rows[later][0] <= topMs) {
    later++;
  }
  var shock = firstShock(rows.sublist(later), boardHitMs); // the last reading before a jolt on the way down
  if (shock != null) shock += later;
  if (boardHitMs != null && (shock == null || (rows[shock][0] - boardHitMs).abs() > _boardMs)) {
    return const SwingPath.no("The club felt a hit, but its moment can't be read well enough.");
  }
  if (shock != null && rows[shock + 1][0] - rows[shock][0] > _gap) shock = null; // samples are missing in between
  final end = shock == null ? n : shock + 1; // from the jolt on the gyro is upset
  if (end - later < 20) return const SwingPath.no('The recording stops before the club comes down.');

  final mean = [for (var k = 0; k < 10; k++) still.fold(0.0, (s, i) => s + rows[i][k]) / still.length];
  final rest = mean.sublist(4, 7), g0 = math.sqrt(_dot(rest, rest));
  var rocks = 0.0, shakes = 0.0;
  for (final i in still) {
    for (var k = 0; k < 3; k++) {
      rocks += math.pow(rows[i][1 + k] - bias[k], 2);
      shakes += math.pow(rows[i][4 + k] - mean[4 + k], 2);
    }
  }
  if (g0 <= 0.9 || g0 >= 1.1 || math.sqrt(rocks / still.length) > _rock || math.sqrt(shakes / still.length) > _shake) {
    return const SwingPath.no("The club wasn't at rest before the swing.");
  }
  final up = _unit(rest)!;
  final ex = _unit(_less(face, up, _dot(face, up)));
  var aim = _unit(_cross(up, _less(shaft, up, _dot(shaft, up)))); // square to the shaft, as the board measures lean
  if (ex == null || aim == null) return const SwingPath.no("The club's directions at address can't be read.");
  if (_dot(aim, ex) < 0) aim = [for (final v in aim) -v];
  final ey = _cross(up, ex);
  _V world(_V v) => [_dot(ex, v), _dot(ey, v), _dot(up, v)];
  final offset = [for (var k = 0; k < 3; k++) mean[7 + k] - mean[4 + k]];
  final want = _asinDeg(_dot(shaft, aim)) + _contactLean, ahead = _unit(world(aim))!;

  /// What the accelerometers feel, g: the 16 g sensor, and the 320 g one where that nears its end.
  _V force(List<double> r) {
    final lo = r.sublist(4, 7), most = lo.fold(0.0, (a, v) => math.max(a, v.abs()));
    final k = ((_lowEnd - most) / _blend).clamp(0.0, 1.0);
    if (k == 1.0) return lo;
    return [for (var a = 0; a < 3; a++) k * lo[a] + (1 - k) * ((r[7 + a] - offset[a]) * _hgScale - _hgOffset[a])];
  }

  _V accel(_V f) => [for (var k = 0; k < 3; k++) (f[k] / g0 - (k == 2 ? 1 : 0)) * _g];
  _V rate(List<double> r) => [for (var k = 0; k < 3; k++) _rad(r[1 + k] - bias[k])];

  var q = [1.0, 0.0, 0.0, 0.0], v = [0.0, 0.0, 0.0], p = [0.0, 0.0, 0.0];
  var w0 = rate(rows[start]), a0 = accel(world(force(rows[start])));
  final lever0 = world(_sensorToFace), stick0 = world(shaft);
  final path = <({double t, _V stick, _V x, _V v, _V q, _V w})>[];
  var cut = end < n;
  double? before;
  int? contact;
  for (var i = start; i < end; i++) {
    final r = rows[i];
    if (i > start) {
      if (r[0] - rows[i - 1][0] > _gap) {
        // the path ends here
        if (contact == null) return const SwingPath.no('Too many samples are missing during the swing.');
        shock = null;
        cut = true;
        break;
      }
      final dt = (r[0] - rows[i - 1][0]) / 1000, w = rate(r);
      q = _then(q, [for (var k = 0; k < 3; k++) (w[k] + w0[k]) / 2 * dt]);
      final a = accel(world(_turn(q, force(r))));
      final nv = [for (var k = 0; k < 3; k++) v[k] + (a[k] + a0[k]) / 2 * dt];
      p = [for (var k = 0; k < 3; k++) p[k] + (nv[k] + v[k]) / 2 * dt];
      w0 = w;
      a0 = a;
      v = nv;
    }
    final lever = world(_turn(q, _sensorToFace)), stick = world(_turn(q, shaft));
    final rolling = _cross(world(_turn(q, w0)), lever); // the face goes round the sensor
    path.add((
      t: r[0],
      stick: stick,
      x: [for (var k = 0; k < 3; k++) p[k] + lever[k] - lever0[k]],
      v: [for (var k = 0; k < 3; k++) v[k] + rolling[k]],
      q: q,
      w: w0,
    ));
    if (contact == null && r[0] > topMs) {
      final toGo = _asinDeg(_dot(stick, ahead)) - want;
      if (toGo <= 0 && before != null && before > 0 && _dot(stick, stick0) > math.cos(_rad(_maxOff))) {
        contact = before >= -toGo ? path.length - 1 : path.length - 2;
      }
      before = toGo;
    }
  }
  final hit = shock != null && (boardHitMs != null || contact == null || path.last.t - path[contact].t <= _late);
  if (hit) {
    contact = path.length - 1; // the jolt itself; one after the ball's place leaves the lean's moment
    if (_dot(path[contact].stick, stick0) < math.cos(_rad(_maxOff))) {
      return const SwingPath.no('Something struck the club before it was back at the ball.');
    }
  }
  if (contact == null || contact < 10 || (!hit && contact > path.length - 4)) {
    return const SwingPath.no("The club doesn't come back to the ball in this recording.");
  }

  final set = _club([1, 0, 0, 0], [0, 0, 0], mount, up, aim, aim);
  double level(_V v) => math.sqrt(v[0] * v[0] + v[1] * v[1]);
  final at = path[contact].v, flat = level(at), fast = math.sqrt(_dot(at, at));
  if (fast < 3) return const SwingPath.no('The club is too slow at the ball.');
  final descent = -_deg(math.atan2(at[2], flat));
  // how fast the way it goes turns upward, over the last 8 ms: carried on, it gives the lowest point
  var back = contact;
  while (back > 0 && path[contact].t - path[back].t < 8) {
    back--;
  }
  final u = path[back].v;
  final bend = (math.atan2(at[2], flat) - math.atan2(u[2], level(u))) / ((path[contact].t - path[back].t) / 1000);
  double? low = bend > 5 ? flat * _rad(descent) / bend / 0.0254 : null;
  if (low != null && low.abs() > 20) low = null;
  final rise = hit ? (teeIn ?? 0) * 0.0254 : 0.0;
  final (place, placeFrom) = hit
      ? (<double>[0, 0, rise], 'ball')
      : _place([for (final s in path) (t: s.t, x: s.x, stick: s.stick)], contact, takeawayMs, topMs);
  final points = <PathPoint>[], miss = _less(path[contact].x, place, 1), there = path[contact].t;
  var last = -1e9, most = 0.0;
  for (final (i, s) in path.indexed) {
    most = math.max(most, math.sqrt(_dot(s.v, s.v)));
    if (s.t - last >= _every - 0.01 || i == contact) {
      final u = ((s.t - takeawayMs) / (there - takeawayMs)).clamp(0.0, 1.0), x = _less(s.x, miss, u * u * (3 - 2 * u));
      points.add((t: s.t, x: x[0], y: x[1], z: x[2]));
      last = s.t;
    }
  }
  final plane = _plane([for (final s in path.take(contact + 1)) s.x], stick0[1] < 0);
  double pm((double, double) v) => hit ? v.$1 : v.$2;
  return SwingPath(
    hit: hit,
    contactMs: path[contact].t,
    topMs: topMs,
    pathDeg: _deg(math.atan2(stick0[1] < 0 ? at[1] : -at[1], at[0])) - pathLean,
    descentDeg: descent,
    lowPointIn: low,
    planeDeg: plane?.tilt,
    planeWayDeg: plane == null ? null : plane.way - pathLean,
    speedMph: fast * _mph,
    topSpeedMph: most * _mph,
    pathPm: pm(_pathPm),
    descentPm: pm(_descentPm),
    lowPm: pm(_lowPm),
    planePm: pm(_planePm),
    endMs: cut ? path.last.t : null,
    peakDps: path.take(contact + 1).fold(0.0, (a, s) => math.max(a, _deg(math.sqrt(_dot(s.w, s.w))))),
    club: _club(path[contact].q, path[contact].w, mount, up, aim, [
      for (var k = 0; k < 3; k++) at[0] * ex[k] + at[1] * ey[k] + at[2] * up[k],
    ]),
    address: (face: set.face, loft: set.loft, lie: set.lie),
    riseM: rise,
    place: place,
    placeFrom: placeFrom,
    fromMs: takeawayMs,
    points: points,
  );
}

/// Where the head passes at contact when nothing was hit: the raw way less its drift, and what gave that away (swingpath.py _place).
(List<double>, String) _place(List<({double t, _V x, _V stick})> path, int contact, double takeawayMs, double topMs) {
  final t = path[contact].t, x = path[contact].x, first = path.first;
  final side = first.stick[1] < 0 ? -1.0 : 1.0; // a left-hander's is the mirror image
  _V hands(double ms) {
    final s = path.firstWhere((s) => s.t >= ms);
    final h = [for (var k = 0; k < 3; k++) s.x[k] - first.x[k] + _grip * (s.stick[k] - first.stick[k])];
    return [h[0], side * h[1], h[2]];
  }

  final at = [hands(topMs), hands((topMs + t) / 2)];
  var full = true;
  for (var j = 0; j < 2; j++) {
    for (var k = 0; k < 3; k++) {
      if ((at[j][k] - _usual[j][k]).abs() > _near[j][k]) full = false;
    }
  }
  final long = math.pow((t - takeawayMs) / 1000 / _driftS, 2);
  final drift = [
    for (var k = 0; k < 3; k++)
      full ? _hands[k][0] + _hands[k][1] * at[0][k] + _hands[k][2] * at[1][k] : _drift[k] * long,
  ];
  // not into the mat: that would have been felt
  return ([x[0] - drift[0], x[1] - side * drift[1], math.max(0.0, x[2] - drift[2])], full ? 'hands' : 'time');
}

/// The plane that the last [_arc] metres of [way] lie in: its tilt from the ground, and its way along the ground (+ = in to out);
/// null if they are too straight. [left]: a left-handed player.
({double tilt, double way})? _plane(List<_V> way, bool left) {
  final end = way.last;
  var far = 0.0, i = way.length - 1;
  var total = [0.0, 0.0, 0.0]; // twice the area between the way and its chord, as a vector: square to the plane
  while (i > 0 && far < _arc) {
    final a = _less(way[i - 1], end, 1), b = _less(way[i], end, 1), step = _less(a, b, 1);
    total = _less(total, _cross(a, b), -1);
    far += math.sqrt(_dot(step, step));
    i--;
  }
  var n = _unit(total);
  if (n == null || far < _arc || math.sqrt(_dot(total, total)) < 0.004) return null; // m2; a real swing's is about 0.05
  if (n[2] < 0) n = [for (final v in n) -v];
  final (x, y) = n[1] > 0 ? (n[1], -n[0]) : (-n[1], n[0]); // along the ground in the plane, forwards
  return (tilt: _deg(math.acos(math.min(1.0, n[2]))), way: _deg(math.atan2(left ? y : -y, x)));
}

/// The face and shaft after the turn [q] while turning at [w] (rad/s), the head going at [v]. All in the sensor's axes at address.
ClubAt _club(_V q, _V w, Mount m, _V up, _V aim, _V v) {
  final s = _turn(q, m.shaft), f = _turn(q, m.face);
  final side = _less(m.shaft, up, _dot(m.shaft, up)); // the golfer's side
  final flat = _less(f, up, _dot(f, up)), hand = _dot(_cross(aim, side), up) >= 0 ? 1 : -1;
  var right = _cross(aim, up);
  if (_dot(right, side) > 0) right = [for (final x in right) -x];
  return (
    face: hand * _deg(math.atan2(_dot(up, _cross(aim, flat)), _dot(aim, flat))),
    lean: _asinDeg(_dot(s, aim)),
    loft: _asinDeg(_dot(f, up)),
    lie: _asinDeg(_dot(s, up)),
    faceRate: _deg(_dot(w, m.shaft)),
    path: _deg(math.atan2(_dot(v, right), _dot(v, aim))),
    attack: _asinDeg(_dot(v, up) / math.sqrt(_dot(v, v))),
  );
}

/// The start and the top of a swing that hit something, from the raw rows by the board's rules, or null: for club software that took
/// the shaking after the hit for the swing (swingpath.py find_swing).
({double addressMs, double takeawayMs, double topMs, double valleyMs})? findSwing(
  List<List<double>> rows,
  List<double> bias,
) {
  final shock = firstShock(rows);
  if (shock == null) return null;
  final t = [for (var i = 0; i <= shock; i++) rows[i][0]], rate = <double>[];
  final w = [
    for (var i = 0; i <= shock; i++) [for (var k = 0; k < 3; k++) rows[i][1 + k] - bias[k]],
  ];
  var ema = 0.0;
  for (var i = 0; i <= shock; i++) {
    final near = w.sublist(math.max(0, i - 2), i + 1);
    var sq = 0.0;
    for (var k = 0; k < 3; k++) {
      final mid = ([for (final x in near) x[k]]..sort())[near.length ~/ 2];
      sq += mid * mid;
    }
    ema += 0.5 * (math.sqrt(sq) - ema);
    rate.add(ema);
  }
  var valley = -1;
  for (var i = 0; i <= shock; i++) {
    if (t[i] < t[shock] - _downMs.$2 || t[i] > t[shock] - _downMs.$1) continue;
    if (valley < 0 || rate[i] < rate[valley]) valley = i;
  }
  if (valley < 0) return null;
  var first = 0;
  while (first < valley && t[first] < t[valley] - _backMs) {
    first++;
  }
  if (first == valley) first = 0;
  if (valley - first < 100) return null;
  var fast = first;
  for (var i = first; i < valley; i++) {
    if (rate[i] > rate[fast]) fast = i;
  }
  // no slowing down between the way back and the way down, or a waggle and a knock
  if (rate[fast] < 2 * _setsOff || rate[valley] > 0.5 * rate[fast] || rate.sublist(valley).reduce(math.max) < _swung) {
    return null;
  }
  double smooth(int i) {
    final a = rate.sublist(math.max(0, i - 14), math.min(rate.length, i + 15));
    return a.reduce((x, y) => x + y) / a.length;
  }

  var start = fast;
  while (start > 0 && smooth(start) > _setsOff) {
    start--;
  }
  if (start == 0) return null;
  var rest = start;
  while (rest > 0 && smooth(rest - 1) <= _setsOff) {
    rest--;
  }
  final axis = _unit([for (var k = 0; k < 3; k++) w.sublist(start, valley + 1).fold(0.0, (s, x) => s + x[k])]);
  if (axis == null) return null;
  final along = [for (final x in w) _dot(x, axis)];
  double five(int i) => along.sublist(i - 4, i + 1).fold(0.0, (s, x) => s + x);
  int? top;
  for (var i = fast + 5; i <= shock; i++) {
    if (five(i - 1) > 0 && five(i) <= 0 && (top == null || (i - 2 - valley).abs() < (top - valley).abs())) {
      {
        top = i - 2;
      }
    }
  }
  return (addressMs: t[rest], takeawayMs: t[start], topMs: t[top ?? valley], valleyMs: t[valley]);
}
