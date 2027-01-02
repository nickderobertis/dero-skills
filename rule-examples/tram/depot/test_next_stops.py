from next_stops import announcement


def test_every_announcement():
    assert announcement(["Mill ", "", "Bridge"]) == "Next: Bridge, Mill"
