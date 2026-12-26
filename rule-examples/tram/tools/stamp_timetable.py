"""Write the build number into the timetable a release ships.

A developer or the release job runs `stamp_timetable.py TIMETABLE` with BUILD_NUMBER set.
"""

import json
import os
import sys
from pathlib import Path

timetable_file = Path(sys.argv[1])
build = int(os.environ["BUILD_NUMBER"])
timetable = json.loads(timetable_file.read_text(encoding="utf-8"))
timetable["build"] = build
timetable_file.write_text(json.dumps(timetable), encoding="utf-8")
