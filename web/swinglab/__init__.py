"""The parts of Swing Lab's server. Start it with web/server.py (or "Open Swing Lab.command").

  common.py      Shared by every part: where the code and data are, the helpers that live next to the data, and small readers.
  library.py     Sessions and swings as read from data/raw/: rate profiles, session and swing rows, the hand-picked videos.
  media.py       Video files under data/video/: safe paths and frame times.
  clubs.py       Clubs (Settings > Clubs), the clubhead model the replay draws, and the settings sent to the board.
  v2swing.py     A v2 swing's raw recording: in units, and at 1 ms.
  pathvideo.py   The swing path from a clip filmed down the target line: asks tools/path_video.py once and keeps the answer.
  tee.py         How high the ball was teed up: what the player says, per swing.
  swingpath.py   The way the clubhead went, from the sensor: contact, swing path, angle of descent (estimates).
  reread.py      Swings from club software that found contact late, read again from their recordings.
  after.py       How a swing probably went on after a hit: an estimate, only for the picture of the replay.
  v2pages.py     The pages' API for one v2 swing: its 1 ms data, and the club's turning and place for the replay.
  strike.py      Where on the face a swing hit, and how hard, from how the hit twisted the head; the player's marks.
  clips.py       A swing's video clips: the automatic picks (auto_video.csv), where an upload goes, live clips' frame logs.
  rawcapture.py  Reading raw 1 kHz captures: the sketch's swing pipeline replayed on them, and their video picks.
  videoapi.py    Video against sensor: the comparison tables, automatic picks, the sync curve, live clips' clock placement.
  recorder.py    The recorder: a session over USB or Bluetooth, raw capture, and the phone app's sync store.
  api.py         The pages' read-only API: sessions, swings, raw captures, ports and the running version.
  phone.py       The phone link: LAN listeners, pairing state, live events and the phone app's swing sync.
  inbox.py       The import inbox: 240 fps clips and the phone app's swing files.
  settings.py    Goals and UI settings, kept per Mac.
  handlers.py    HTTP: the routes, the local handler, and the phone link's two handlers.
"""
