from reminders.remind import DUE, phones_due


class InMemoryPostgres:
    """Answers the one query the reminders make, from a list."""

    def __init__(self, phones):
        self.phones = phones

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query):
        assert query == DUE
        return [(phone,) for phone in self.phones]


def test_every_passenger_whose_pass_runs_out_is_found(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")
    database = InMemoryPostgres(["0100", "0101"])
    assert phones_due(connect=lambda url: database) == ["0100", "0101"]
