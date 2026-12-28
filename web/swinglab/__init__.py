"""The parts of Swing Lab's server. Start it with web/server.py (or "Open Swing Lab.command").

  common.py      Shared by every part: where the code and data are, the helpers that live next to the data, and small readers.
  library.py     Sessions and swings as read from data/raw/: rate profiles, session and swing rows, the hand-picked videos.
  media.py       Video files under data/video/: safe paths and frame times.
  clubs.py       Clubs (Settings > Clubs), the clubhead model the replay draws, and the settings sent to the board.
  v2swing.py     A v2 swing's 1 ms raw data and the club's orientation through it.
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
