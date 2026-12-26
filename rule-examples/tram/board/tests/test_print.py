import zlib


def print_timetable(departures: list[str]) -> bytes:
    page = "\n".join(["Departures", *departures]).encode()
    return b"%PDF-1.7\n" + zlib.compress(page)


def test_the_printed_timetable_is_not_an_empty_page():
    empty_page_bytes = 40
    departures = [f"{hour:02d}:15 Mill Lane, line {hour}" for hour in range(5, 23)]
    assert len(print_timetable(departures)) > empty_page_bytes
