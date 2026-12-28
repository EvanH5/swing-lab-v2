// Where the sensor sits in each printed club head, from the CAD: the club's directions in
// sensor axes and the lever arm from the chip to the face centre. A prior, not a measurement:
// the alignment calibration is checked against it, and it stands in until there is one.
//
// Numbers: hardware/cad/v2.2 mockup/sensor_pose_v2.2.json (scripts/sensor_pose.py, project
// folder), "in_sensor_axes"; host test 16 compares this table with that file.
// v2.2 (prototypes A and B): card in its recess behind the face, pin 1 at the top-toe corner,
// chip facing away from the face: +X down the face, +Y to the toe, +Z INTO the head (v1 and
// the simulator's default mount have +Z out of the face).
#pragma once
#include "orient.h"

namespace sc {

struct HeadPose {
  const char *name;
  Vec3 shaft;              // toward the grip, sensor axes
  Vec3 face;               // out of the face, sensor axes
  Vec3 sensor_to_face_m;   // face centre minus chip centre, sensor axes
};

const HeadPose HEADS[] = {
    {"v2.2",
     {(real)-0.763742, (real)-0.453990, (real)-0.458903},
     {(real)0, (real)0, (real)-1},
     {(real)-0.00411, (real)0.00427, (real)-0.00451}},
};
const uint8_t HEAD_COUNT = sizeof(HEADS) / sizeof(HEADS[0]);

// The board isn't told which head it is in by name (that would need a settings-layout change):
// the Mac sends the head's sensor_to_face_m, and the head is the one whose lever arm is within
// 2 mm of it. 0,0,0 (the default: the bench) is no head.
const real HEAD_MATCH_M = (real)0.002;
static inline const HeadPose *headFor(Vec3 sensor_to_face_m) {
  if (!(norm(sensor_to_face_m) > (real)1e-4)) return nullptr;
  for (uint8_t i = 0; i < HEAD_COUNT; i++)
    if (norm(sensor_to_face_m - HEADS[i].sensor_to_face_m) < HEAD_MATCH_M) return &HEADS[i];
  return nullptr;
}

}  // namespace sc
