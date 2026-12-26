import random
import time


def fetch_with_retry(fetch, tries: int = 4, base: float = 0.1):
    """Try again after a random wait, which can double with each try."""
    for attempt in range(tries - 1):
        try:
            return fetch()
        except ConnectionError:
            time.sleep(random.uniform(base, base * 2 ** (attempt + 1)))
    return fetch()


def test_the_fourth_try_comes_after_three_waits():
    answers = iter([ConnectionError, ConnectionError, ConnectionError, "timetable"])

    def fetch():
        answer = next(answers)
        if answer is ConnectionError:
            raise ConnectionError
        return answer

    started = time.monotonic()
    assert fetch_with_retry(fetch) == "timetable"
    assert 0.3 <= time.monotonic() - started <= 5
