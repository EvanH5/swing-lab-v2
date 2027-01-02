// The Lab's tests: what each one asks for (swings, steps, what the player reads off another instrument) and how its swings
// are scored against the notebook's goals. The Mac's page and table use the same ids (web/swinglab/labtests.py).
import '../data/swing_store.dart';
import 'strike.dart';

/// What the player types in after a swing.
enum Reading { none, speed, angles, spot }

/// Swings of one sort within a test: [word] names one on the page, [how] says how to make it.
class SwingKind {
  final String id, word, how;
  final int count;

  /// The test's reading is asked for after one of these (a swing without a ball leaves no print).
  final bool reads;
  const SwingKind(this.id, this.count, this.word, this.how, {this.reads = true});
}

/// Something about the place that is measured once for a test, in [unit]; it may stay empty.
class SetupField {
  final String id, name, unit;
  final double least, most;
  const SetupField(this.id, this.name, this.unit, this.least, this.most);
}

class LabTest {
  final String id, title, what, minutes;
  final List<SwingKind> kinds;

  /// This many of the first [kinds] are made in turn, one of each, rather than one kind after the other.
  final int inTurn;
  final List<SetupField> setup;
  final Reading reading;

  /// The reading may stay empty (the club is on trial, not the number).
  final bool optional;

  /// Filmed at 240 pictures a second, the whole club in the picture.
  final bool film;

  /// Where the camera stands (data/clips.dart views), and what the filming page says about it.
  final String view, place;

  /// What the club should say about these swings: true = it hit something, false = air, null = not asked.
  final bool? hits;

  /// The club stays armed this long (s) in this test; null: as in Settings.
  final int? armFor;
  final List<String> steps;

  /// Some of its swings hit a ball (the tee test's hit the empty tee).
  bool get hasBall => kinds.any((k) => const {'ball', 'middle', 'toe', 'heel'}.contains(k.id));

  const LabTest({
    required this.id,
    required this.title,
    required this.what,
    required this.minutes,
    required this.kinds,
    required this.steps,
    this.inTurn = 0,
    this.setup = const [],
    this.reading = Reading.none,
    this.optional = false,
    this.film = false,
    this.view = 'front',
    this.place = 'Hip height, square to your chest. The whole club in the picture at the top of the swing.',
    this.hits,
    this.armFor,
  });

  /// The club's own spot on the face is worth working out: it is what these swings are about, or stands beside a print.
  bool get spots => hits == true || reading == Reading.spot;

  int get swings => kinds.fold(0, (a, k) => a + k.count);
  SwingKind kind(String id) => kinds.firstWhere((k) => k.id == id, orElse: () => kinds.last);
}

LabTest? labTest(String? id) => labTests.where((t) => t.id == id).firstOrNull;

const labTests = <LabTest>[
  LabTest(
    id: 'first',
    title: 'First swings',
    what: 'Is the club safe, and does a swing reach the phone and the Mac?',
    minutes: '45 min',
    kinds: [
      SwingKind('slow', 3, 'slow swing', 'Slow, no ball.'),
      SwingKind('half', 1, 'half-speed swing', 'Half speed, no ball.'),
      SwingKind('threequarter', 1, 'three-quarter swing', 'Three-quarter speed, no ball.'),
      SwingKind('full', 1, 'full-speed swing', 'Full speed, no ball.'),
    ],
    reading: Reading.speed,
    optional: true,
    film: true,
    hits: false,
    steps: [
      'Make 3 slow swings with no ball. If a swing is not saved, go a little faster.',
      'Check that each one shows up under Swings below.',
      'Go to Lab and tap Send everything to the Mac. Check that the Mac has all 3.',
      'Turn on the Rapsodo in R-Speed mode, 6 to 8 feet behind you.',
      'Swing at half speed, then three-quarter, then full. Check the club after each one.',
      'Type in each Rapsodo speed.',
    ],
  ),
  LabTest(
    id: 'tempo',
    title: 'Tempo',
    what: 'Does the club time the backswing and downswing as the video does?',
    minutes: '75 min',
    kinds: [SwingKind('full', 12, 'full swing', 'Your normal full swing, no ball.')],
    film: true,
    hits: false,
    steps: [
      'Put the phone on the tripod sideways, at hip height, square to your chest.',
      'Tap Film swings. Step back until the whole club fits in the picture at the top of the swing.',
      "Press the club's button and hold still. Filming starts by itself.",
      'Swing. Wait until the screen says the swing and video are saved.',
      'Do this 12 times.',
    ],
  ),
  LabTest(
    id: 'tee',
    title: 'Contact: rubber tee',
    what: 'Does the club notice a light hit, and know it was a tee?',
    minutes: '25 min',
    kinds: [SwingKind('tee', 10, 'tee', 'Clip the top of the tee. Stay off the ground.')],
    hits: true,
    steps: [
      'Set up the rubber tee with no ball.',
      "Press the club's button, hold still, then clip the top of the tee.",
      'Never hit the ground or a real ball.',
      'Do this 10 times.',
    ],
  ),
  LabTest(
    id: 'foam', // (its name before 2026-12-31; sheets and swings from then keep finding it)
    title: 'Contact: plastic balls',
    what: 'Does the contact map find the real spot?',
    minutes: '50 min',
    kinds: [
      SwingKind('middle', 10, 'plastic ball, middle', 'Aim for the middle of the face.'),
      SwingKind('toe', 5, 'plastic ball, toe', 'Aim toward the toe.'),
      SwingKind('heel', 5, 'plastic ball, heel', 'Aim toward the heel.'),
    ],
    reading: Reading.spot,
    hits: true,
    steps: [
      'Put washable marker on the plastic ball and wipe the face clean.',
      "Press the club's button, hold still, then hit the ball.",
      'Find the middle of the marker print. Measure with a ruler how far it is from the middle of the face.',
      'Tap the same spot on the picture here, then move it 1 mm at a time until the numbers match the ruler. Save it.',
      'Photograph just one print from each aim, 3 photos in all, with the swing number beside it.',
      'Wipe the face and mark the ball again.',
      'Aim 10 at the middle, 5 toward the toe and 5 toward the heel.',
    ],
  ),
  LabTest(
    id: 'speed',
    title: 'Club speed',
    what: 'Does the club read the same speed as the Rapsodo?',
    minutes: '50 min',
    kinds: [
      SwingKind('easy', 5, 'easy swing', 'Easy, no ball.'),
      SwingKind('normal', 5, 'normal swing', 'Your normal speed, no ball.'),
      SwingKind('fast', 5, 'fast swing', 'As fast as you can control, no ball.'),
    ],
    reading: Reading.speed,
    hits: false,
    steps: [
      'Put the Rapsodo 6 to 8 feet behind you in R-Speed mode, with no training program.',
      "Press the club's button, hold still, then swing.",
      "Read the speed in the Rapsodo's app. You can leave this app to do it.",
      'Come back here and type the speed in. If the Rapsodo missed the swing, tap No reading.',
      'Make 5 easy swings, 5 normal and 5 fast.',
    ],
  ),
  LabTest(
    id: 'line',
    title: 'Down the line',
    what: 'Does the club know the path it swings on? Filmed from behind the ball.',
    minutes: '60 min',
    kinds: [
      SwingKind('normal', 4, 'normal swing', 'Your normal full swing, no ball.'),
      SwingKind('inout', 4, 'inside-out swing', 'Swing out to the right of the target, no ball.'),
      SwingKind('outin', 4, 'outside-in swing', 'Swing across to the left of the target, no ball.'),
      SwingKind('ball', 6, 'plastic ball', 'Normal swing, a plastic ball on the rubber tee, the tee on the ball spot.'),
    ],
    inTurn: 3,
    film: true,
    view: 'behind',
    place:
        'Right over the tape line, 15 ft behind the ball spot, lens 4 ft high. '
        'The ball spot and the whole club at the top of the swing in the picture, the tape line in the middle.',
    setup: [
      SetupField('tape_line_in', 'Tape line length', 'in', 6, 200),
      SetupField('mat_length_in', 'Mat length, along the target line', 'in', 6, 400),
      SetupField('mat_width_in', 'Mat width', 'in', 6, 400),
      SetupField('club_length_in', 'Club length, grip end to sole', 'in', 20, 60),
      SetupField('phone_ft', 'Phone to ball spot', 'ft', 3, 60),
      SetupField('lens_ft', 'Lens height', 'ft', 0.5, 10),
    ],
    steps: [
      'Tape a 4 ft line on the mat, pointing at the target.',
      'Tape a 1 ft strip across its middle, square to it. Where they cross is the ball spot.',
      'Put the phone sideways on the tripod, right over the tape line, 15 ft behind the ball spot (12 ft at least).',
      'Set the lens 4 ft high. Tilt it up until the ball spot and the whole club at the top of the swing both show.',
      'Measure the lengths above and type them in.',
      'Tap Film swings.',
      "Press the club's button, set the leading edge along the cross strip and hold still for 2 seconds.",
      'Swing over the ball spot without touching the mat. This page says which kind of swing comes next.',
      'After 12 swings, put the rubber tee on the ball spot with a plastic ball on it. Hit 6 with your normal swing.',
      "Don't move the phone between swings. If it moves, add a note to the next swing.",
    ],
  ),
  LabTest(
    id: 'line2', // a test of its own, so that the first round keeps its swings, numbers and lengths
    title: 'Down the line 2',
    what: 'Is the path right once the face starts square to the tape? Filmed from behind the ball.',
    minutes: '60 min',
    kinds: [
      SwingKind('normal', 5, 'normal swing, no ball', 'Your normal full swing over the ball spot.', reads: false),
      SwingKind('ball', 15, 'plastic ball', 'Normal swing, a marked plastic ball on the rubber tee.'),
    ],
    reading: Reading.spot,
    film: true,
    view: 'behind',
    place:
        'Right over the tape line, 15 ft behind the ball spot, lens 4 ft high. '
        'The ball spot and the whole club at the top of the swing in the picture, the tape line in the middle.',
    setup: [
      SetupField('net_in', 'Ball spot to net, at the height the ball hits it', 'in', 12, 600),
      SetupField('phone_ft', 'Phone to ball spot', 'ft', 3, 60),
      SetupField('lens_ft', 'Lens height', 'ft', 0.5, 10),
      SetupField('tape_line_in', 'Tape line length', 'in', 6, 200),
      SetupField('mat_length_in', 'Mat length, along the target line', 'in', 6, 400),
      SetupField('mat_width_in', 'Mat width', 'in', 6, 400),
      SetupField('club_length_in', 'Club length, grip end to sole', 'in', 20, 60),
    ],
    steps: [
      'Tape the mat as in the first round: a 4 ft line at the target, and a 1 ft strip square to it across the ball spot.',
      'Put the phone sideways on the tripod, right over the tape line, 15 ft behind the ball spot, lens 4 ft high.',
      'Measure from the ball spot to the net, at about the height the ball hits it. Type in the lengths above.',
      'Tap Film swings and leave that screen open until the last swing. Nothing is filmed while it is closed. '
          "From here on, don't move the net, the mat or the phone.",
      'Set the face square to the tape with a book, then take the book away without moving the club.',
      "Press the club's button and hold still for 2 seconds. Swing only once the phone's screen says Filming.",
      "Before the next swing, look for the green line that says the swing's video is saved. "
          'If it is red, tap Leave it out and make that swing again.',
      'Make 5 normal swings with no ball, then hit 15 plastic balls off the rubber tee with your normal swing.',
      'Put marker on the ball before every hit. After it, write down the swing number and how many mm the print is from '
          'the middle of the face, toward the toe or heel and up or down. Then wipe the face.',
      'After the last swing, close the filming screen. This page then asks for the 15 prints, one after the other.',
    ],
  ),
  LabTest(
    id: 'angles',
    title: 'Loft and lie',
    what: 'Does the club know its own angles at address?',
    minutes: '40 min',
    kinds: [SwingKind('address', 10, 'easy swing', 'Read the gauge at address, then make an easy swing.')],
    reading: Reading.angles,
    armFor: 180,
    steps: [
      "Press the club's button, set the club at address and hold it still.",
      'Read loft and lie off the angle gauge. You have 3 minutes before the club gives up.',
      'Lift off and make an easy swing, so the club saves its own angles.',
      'Type in the loft and lie you read.',
      'Change the lie by a few degrees and do it again, 10 times in all.',
    ],
  ),
];

/// One line of a test's result. [status]: good, warn, or null (nothing to judge, or too few swings yet).
class ScoreLine {
  final String name, under, value, unit;
  final String? status;
  const ScoreLine(this.name, this.under, this.value, {this.unit = '', this.status});
}

/// What was read off the other instrument.
typedef Read = ({double? mph, double? loft, double? lie, double? toe, double? high});

/// A swing with its reading and, where something was hit, the spot the club worked out.
typedef Scored = ({SwingEntry swing, Read read, Strike? strike});

const _enough = 10; // pairs before a goal is judged

String _n1(double v) => v.toStringAsFixed(1);
double _mean(List<double> v) => v.reduce((a, b) => a + b) / v.length;
double _worst(List<double> v) => v.map((x) => x.abs()).reduce((a, b) => a > b ? a : b);

/// Differences (club less reading) against a goal for their average size and for the worst one.
List<ScoreLine> _against(String name, List<double> d, String unit, double average, double every) {
  if (d.isEmpty) return [ScoreLine(name, 'no swings with both numbers yet', '–')];
  final size = _mean([for (final x in d) x.abs()]), worst = _worst(d), lean = _mean(d);
  String? judge(bool ok) => d.length < _enough ? null : (ok ? 'good' : 'warn');
  final few = d.length < _enough ? ', ${d.length} of $_enough needed' : '';
  return [
    ScoreLine(
      '$name, on average',
      'goal within ${_n1(average)}$unit$few',
      _n1(size),
      unit: unit,
      status: judge(size <= average),
    ),
    ScoreLine(
      '$name, worst swing',
      'goal within ${_n1(every)}$unit',
      _n1(worst),
      unit: unit,
      status: judge(worst <= every),
    ),
    ScoreLine(
      '$name, which way',
      lean >= 0 ? 'the club reads high' : 'the club reads low',
      _n1(lean.abs()),
      unit: unit,
    ),
  ];
}

const foamWithin = 9.0; // mm: 19 of 20 plastic balls this close to the marker print

/// How the counted swings of [t] did. The tests check the club, so they count its own numbers, not those read again.
List<ScoreLine> scoreOf(LabTest t, List<Scored> swings) {
  if (swings.isEmpty) return const [];
  final all = <Scored>[for (final x in swings) (swing: x.swing.asSent, read: x.read, strike: x.strike)];
  final out = <ScoreLine>[];
  switch (t.id) {
    case 'first':
      final resets = all.where((x) => (x.swing.num('v2_sensor_resets') ?? 0) > 0).length;
      out.add(
        ScoreLine(
          'Sensor restarts',
          'goal none',
          '$resets',
          unit: 'of ${all.length}',
          status: resets == 0 ? 'good' : 'warn',
        ),
      );
      for (final (k, name, design) in [
        ('v2_address_loft_deg', 'Loft at address', '31'),
        ('v2_address_lie_deg', 'Lie at address', '63'),
      ]) {
        final v = [for (final x in all) ?x.swing.num(k)];
        if (v.isNotEmpty) out.add(ScoreLine(name, 'average; the design is $design°', _n1(_mean(v)), unit: '°'));
      }
    case 'tempo':
      final v = [for (final x in all) ?x.swing.tempoRatio];
      out.add(
        v.isEmpty
            ? const ScoreLine('Tempo', 'not found yet', '–')
            : ScoreLine(
                'Tempo by the club',
                'found on ${v.length} of ${all.length}, on average',
                _mean(v).toStringAsFixed(2),
                unit: 'to 1',
              ),
      );
    case 'angles':
      List<double> d(String k, double? Function(Read) of) => [
        for (final x in all)
          if (x.swing.num(k) != null && of(x.read) != null) x.swing.num(k)! - of(x.read)!,
      ];
      out.addAll(_against('Loft', d('v2_address_loft_deg', (r) => r.loft), '°', 1, 1.5));
      out.addAll(_against('Lie', d('v2_address_lie_deg', (r) => r.lie), '°', 1, 1.5));
    case 'tee':
      // (the jolt alone, on a calibrated club, doesn't tell a tee from a ball)
      final felt = all.where((x) => x.strike?.hit == true && !x.strike!.jolt);
      final tee = felt.where((x) => x.strike!.what == 'tee').length;
      if (felt.isNotEmpty) {
        out.add(ScoreLine('Called a tee', 'by how light the hit felt', '$tee', unit: 'of ${felt.length}'));
      }
    case 'line' || 'line2':
      out.add(
        ScoreLine('Filmed swings', 'the path is checked on the Mac, from the videos', '${all.length}', unit: 'made'),
      );
      final off = [
        for (final x in all)
          if (x.strike case final k?) ?spotApart(k, x.read),
      ]..sort();
      if (off.isNotEmpty) {
        out.add(
          ScoreLine(
            'Usual miss of the contact spot',
            'half are closer to the print, ${off.length} marked',
            _n1(off[off.length ~/ 2]),
            unit: 'mm',
          ),
        );
      }
    case 'foam':
      final marked = all.where((x) => x.read.toe != null && x.strike != null).toList();
      final off = [
        for (final x in marked)
          if (x.strike!.placed) spotApart(x.strike!, x.read)!,
      ]..sort();
      final close = off.where((d) => d <= foamWithin).length, n = marked.length;
      out.add(
        ScoreLine(
          'Within ${foamWithin.toStringAsFixed(0)} mm of the print',
          'goal 19 of 20${n < 20 ? ', $n marked so far' : ''}',
          '$close',
          unit: 'of $n',
          status: n < 20 ? null : (close >= 0.95 * n ? 'good' : 'warn'),
        ),
      );
      if (off.isNotEmpty) {
        out.add(ScoreLine('Usual miss', 'half of the spots are closer', _n1(off[off.length ~/ 2]), unit: 'mm'));
      }
  }
  if (t.reading == Reading.speed) {
    final d = [
      for (final x in all)
        if (x.swing.speedMph != null && x.read.mph != null) (x.swing.speedMph! / x.read.mph! - 1) * 100,
    ];
    if (t.id == 'speed') {
      out.addAll(_against('Speed', d, ' %', 2, 5));
    } else if (d.isNotEmpty) {
      out.add(
        ScoreLine(
          'Against the Rapsodo',
          'on average, ${d.length} read',
          _n1(_mean([for (final x in d) x.abs()])),
          unit: '%',
        ),
      );
    }
  }
  if (t.hits != null) {
    final right = all.where((x) => x.swing.ball == t.hits).length;
    out.add(
      ScoreLine(
        t.hits! ? 'Noticed the hit' : 'Nothing hit, and it says so',
        'goal every swing',
        '$right',
        unit: 'of ${all.length}',
        status: right == all.length ? 'good' : 'warn',
      ),
    );
  }
  return out;
}

/// mm between the club's spot and the marker print; null when one is missing.
double? spotApart(Strike s, Read r) {
  if (!s.placed || r.toe == null || r.high == null) return null;
  return Strike(toe: s.toe! - r.toe!, high: s.high! - r.high!).offMiddle;
}
