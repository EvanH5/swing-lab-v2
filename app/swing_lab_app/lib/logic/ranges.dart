// Written by analysis/v2_monte_carlo.py --publish (40 simulated clubs x 10 swings); don't edit by hand.
// 95 of 100 simulated swings are within this of the truth. SIMULATED: not the club's measured accuracy.
// Unit, with an alignment calibration, without one (the CAD's sensor place). pct = % of the value.
const v2Ranges = <String, (String, double, double)>{
  'speed': ('pct', 1.5, 1.5),
  'tempo': ('pct', 1.2, 1.2),
  'backswing': ('ms', 5, 5),
  'downswing': ('ms', 4, 4),
  'face': ('deg', 2.4, 5.5),
  'dyn_loft': ('deg', 1.4, 2.5),
  'dyn_lie': ('deg', 1, 2),
  'shaft_lean': ('deg', 1.2, 1.2),
  'path': ('deg', 2.5, 4.9),
  'attack': ('deg', 1.7, 1.7),
  'loft': ('deg', 1, 2.5),
  'lie': ('deg', 0.9, 2),
};
