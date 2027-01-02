"""Post a notice to the live sign service and wait, for minutes, until a sign shows it."""

import subprocess
from pathlib import Path

POST = Path(__file__).parents[1] / "signs" / "post-notice.sh"


def test_a_sign_shows_the_notice(tmp_path, live_sign):
    notice = tmp_path / "notice.txt"
    notice.write_text("No trams on Sunday\n", encoding="utf-8")
    subprocess.run([POST, notice], check=True)
    assert live_sign.wait_for_text(minutes=5) == "No trams on Sunday"
