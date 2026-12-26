import threading
import time


def save(notice: str, show) -> threading.Thread:
    shown = threading.Thread(target=show, args=(notice,))
    shown.start()
    return shown


def test_a_save_does_not_wait_for_the_board():
    started = time.monotonic()
    shown = save("No trams on Sunday", lambda notice: time.sleep(3))
    assert time.monotonic() - started < 2
    shown.join()
