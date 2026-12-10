"""`actions-cache-prune.mjs` and `actions-budget-figures.sh cache-headroom`, run for real.

Each case runs the real script, the way a composed repository's workflow does, against a local
HTTP server standing in for GitHub at its REST boundary and replaying a recorded listing
(`external/fixtures/cache-listings/`). Keys are matched by prefix, pages cut by `per_page` and
entries tied on the sort key reordered between pages, as GitHub does, so a script that reads
one page less, or pages by a key entries share, sees what it would on GitHub. Its
`actions/cache/usage` answers, in the fields of a recorded real answer, the sum of the entries
it lists or a lagging total a case sets.
"""

# llmlint: ignore[e2e_not_mocked] Only GitHub's REST service is doubled, over a recorded real listing; the scripts under test run unchanged as subprocesses.
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess
import threading
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import chain, repeat
from pathlib import Path
from typing import TypedDict
from urllib.parse import parse_qs, urlparse

import pytest

SKILL = Path(__file__).resolve().parents[2]
PRUNE = SKILL / "assets/ci/actions-cache-prune.mjs"
FIGURES = SKILL / "assets/budgets/actions-budget-figures.sh"
LISTINGS = SKILL / "tests/external/fixtures/cache-listings"
RECORDED = json.loads((LISTINGS / "onetaskgraph.json").read_text())
RECORDED_USAGE = json.loads((LISTINGS / "onetaskgraph-usage.json").read_text())
REPO = "example/project"
MAIN = "refs/heads/main"
GIB = 1_073_741_824
LINUX = "v0-rust-test-linux-"

CacheId = int
"""The `id` GitHub gives a cache entry, which `DELETE actions/caches/{id}` names it by."""


class CacheEntry(TypedDict):
    """One entry of GitHub's cache listing, as the double serves it."""

    id: CacheId
    key: str
    ref: str
    size_in_bytes: int
    created_at: str
    last_accessed_at: str
    version: str


class CacheUsage(TypedDict):
    """GitHub's `actions/cache/usage` answer, as `onetaskgraph-usage.json` recorded it."""

    full_name: str
    active_caches_size_in_bytes: int
    active_caches_count: int


def key_filter(prefix: str) -> re.Pattern[str]:
    """GitHub's key filter, read live: a case-sensitive prefix where `_` and `%` are wildcards."""
    return re.compile(
        "".join(
            "." if c == "_" else ".*" if c == "%" else re.escape(c) for c in prefix
        ),
        re.DOTALL,
    )


class Github(ThreadingHTTPServer):
    """GitHub's cache endpoints over an entry list: only what these scripts call."""

    def __init__(self, entries: list[CacheEntry], limit: int = 10) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.entries = entries
        self.limit = limit
        self.reads: list[str] = []
        self.requests_answered = 0
        self.deleted: list[CacheId] = []
        self.fail_delete: dict[CacheId, int] = {}
        self.fail_page: dict[int, int] = {}
        self.limit_status = 200
        self.usage_status = 200
        # GitHub's usage total, which lags the listing; None answers the listing's own sum.
        self.usage: CacheUsage | None = None
        # A body that is not GitHub's answer at all, for the malformed-response cases.
        self.usage_malformed: object = None
        # A listing read refused by its (key, sort, direction), whatever page it asks for.
        self.fail_listing: dict[tuple[str, str, str], int] = {}
        self.remaining = chain(range(4000, 0, -7), repeat(0))
        self.total_count_extra = 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"


class _Handler(BaseHTTPRequestHandler):
    server: Github

    def log_message(self, *_args) -> None:
        pass

    def _reply(self, status: int, body: object = None) -> None:
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-RateLimit-Remaining", str(next(self.server.remaining)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        server = self.server
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        server.reads.append(self.path)
        if self.headers.get("Authorization") != "Bearer test-token":
            return self._reply(401, {"message": "Bad credentials"})
        if parsed.path == f"/repos/{REPO}/actions/cache/storage-limit":
            if server.limit_status != 200:
                return self._reply(server.limit_status, {"message": "refused"})
            return self._reply(200, {"max_cache_size_gb": server.limit})
        if parsed.path == f"/repos/{REPO}/actions/cache/usage":
            if server.usage_status != 200:
                return self._reply(server.usage_status, {"message": "refused"})
            if server.usage_malformed is not None:
                return self._reply(200, server.usage_malformed)
            return self._reply(200, server.usage or usage_of(server.entries))
        if parsed.path != f"/repos/{REPO}/actions/caches":
            return self._reply(404, {"message": "No such route: " + self.path})
        page = int(query.get("page", ["1"])[0])
        if page in server.fail_page:
            return self._reply(server.fail_page[page], {"message": "refused"})
        prefix = query.get("key", [""])[0]
        refused = (prefix, query["sort"][0], query["direction"][0])
        if refused in server.fail_listing:
            return self._reply(server.fail_listing[refused], {"message": "refused"})
        pattern = key_filter(prefix)
        matching = [e for e in server.entries if pattern.match(str(e["key"]))]
        sort = query["sort"][0]
        # GitHub promises no order among ties, and onepipeline-ui's run 42365784060 read one
        # entry twice and missed another across same-size pages. So ties differ per request.
        server.requests_answered += 1
        nonce = server.requests_answered
        matching.sort(
            key=lambda e: (
                e[sort],
                hashlib.sha256(f"{nonce}:{e['id']}".encode()).hexdigest(),
            ),
            reverse=query["direction"][0] == "desc",
        )
        size = int(query["per_page"][0])
        total = len(matching) + server.total_count_extra
        listed = matching[(page - 1) * size : page * size]
        self._reply(
            200,
            {
                "total_count": total,
                "actions_caches": listed,
            },
        )

    def do_DELETE(self) -> None:
        server = self.server
        match = re.fullmatch(rf"/repos/{REPO}/actions/caches/(\d+)", self.path)
        assert match, self.path
        entry_id: CacheId = int(match.group(1))
        if entry_id in server.fail_delete:
            return self._reply(server.fail_delete[entry_id], {"message": "refused"})
        server.deleted.append(entry_id)
        server.entries[:] = [e for e in server.entries if e["id"] != entry_id]
        self._reply(204)


def usage_of(entries: list[CacheEntry], lag_bytes: int = 0, lag_count: int = 0):
    """The recorded usage answer, its figures set to the entries' sum plus a lag."""
    answer: CacheUsage = {
        **RECORDED_USAGE["response"],
        "full_name": REPO,
        "active_caches_size_in_bytes": sum(e["size_in_bytes"] for e in entries)
        + lag_bytes,
        "active_caches_count": len(entries) + lag_count,
    }
    return answer


@pytest.fixture
def serve() -> Iterator:
    running: list[tuple[Github, threading.Thread]] = []

    def start(entries: list[CacheEntry], limit: int = 10) -> Github:
        server = Github(copy.deepcopy(entries), limit)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        running.append((server, thread))
        return server

    yield start
    for server, thread in running:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def entry(
    entry_id: CacheId,
    key: str,
    ref: str = MAIN,
    size: int = 1000,
    age_minutes: int = 0,
) -> CacheEntry:
    when = datetime(2026, 11, 6, tzinfo=timezone.utc) - timedelta(minutes=age_minutes)
    stamp = when.isoformat().replace("+00:00", "Z")
    return {
        "id": entry_id,
        "key": key,
        "ref": ref,
        "size_in_bytes": size,
        "created_at": stamp,
        "last_accessed_at": stamp,
        "version": "0" * 64,
    }


def prune(server: Github, tmp_path: Path, *families: str, **extra: str):
    args = [item for family in families for item in ("--family", family)]
    summary = tmp_path / "summary.md"
    return subprocess.run(
        ["node", str(PRUNE), *args],
        env={
            **os.environ,
            "GH_TOKEN": "test-token",
            "GITHUB_API_URL": server.url,
            "GITHUB_REPOSITORY": REPO,
            "GITHUB_STEP_SUMMARY": str(summary),
            **extra,
        },
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )


def staged_figures(tmp_path: Path) -> str:
    """The figures script beside its sibling, as a composed repository's scripts/ holds them."""
    scripts = tmp_path / "scripts"
    scripts.mkdir(exist_ok=True)
    for source in (FIGURES, SKILL / "assets/ci/nx-remote-cache.mjs"):
        (scripts / source.name).write_bytes(source.read_bytes())
    return str(scripts / FIGURES.name)


def headroom(server: Github, tmp_path: Path, *families: str):
    """The figure and detail the real command wrote, and how it ended."""
    result = tmp_path / "result.json"
    result.unlink(missing_ok=True)
    args = [item for family in families for item in ("--family", family)]
    done = subprocess.run(
        ["bash", staged_figures(tmp_path), "cache-headroom", *args],
        env={
            **os.environ,
            "ONEBUDGETSPEC_RESULT": str(result),
            "GH_TOKEN": "test-token",
            "GITHUB_API_URL": server.url,
            "GITHUB_REPOSITORY": REPO,
        },
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done, json.loads(result.read_text()) if result.exists() else None


def recorded_family(prefix: str) -> list[CacheEntry]:
    return [e for e in RECORDED["actions_caches"] if e["key"].startswith(prefix)]


def test_the_recorded_listing_holds_what_these_cases_rely_on():
    family = recorded_family(LINUX)
    assert {e["ref"] for e in family} >= {MAIN}
    assert any(e["ref"].startswith("refs/pull/") for e in family)
    assert len(RECORDED["actions_caches"]) > 300  # more than one page
    assert any("tags" in e["ref"] for e in RECORDED["actions_caches"])
    assert any(e["key"].startswith("nx-cache-") for e in RECORDED["actions_caches"])


def test_the_newest_main_copy_survives_and_every_other_ref_goes(serve, tmp_path):
    # The recorded family on main and a pull request, with a tag's copy the way a tag's
    # ref reads on GitHub. The newest entry of all is a pull request's, which must go.
    family = recorded_family(LINUX)
    newest_main = max(
        (e for e in family if e["ref"] == MAIN), key=lambda e: e["created_at"]
    )
    tag = {
        **family[0],
        "id": 91,
        "ref": "refs/heads/refs/tags/v0.14.5",
        "created_at": "2026-11-09T00:00:00.000000Z",
    }
    pull = {
        **family[0],
        "id": 92,
        "ref": "refs/pull/7/merge",
        "created_at": "2026-11-10T00:00:00.000000Z",
    }
    other = entry(93, "v0-rust-test-windows-Windows_NT-x64-a-b", size=5)
    result = entry(94, "nx-cache-123", size=5)
    server = serve([*family, tag, pull, other, result])
    done = prune(server, tmp_path, LINUX)
    assert done.returncode == 0, done.stderr
    assert done.stderr == ""
    assert {e["id"] for e in server.entries} == {newest_main["id"], 93, 94}
    gone = [e for e in [*family, tag, pull] if e["id"] != newest_main["id"]]
    assert sorted(server.deleted) == sorted(e["id"] for e in gone)
    line = (
        f"{LINUX}: kept {newest_main['key']}, deleted {len(gone)}, "
        f"freed {sum(e['size_in_bytes'] for e in gone)} bytes"
    )
    assert done.stdout.splitlines() == [line]
    assert (tmp_path / "summary.md").read_text().splitlines() == [line]
    # The contract's listing request, prefix and order included.
    query = parse_qs(urlparse(server.reads[0]).query)
    assert query["key"] == [LINUX]
    assert (query["sort"], query["direction"]) == (["created_at"], ["desc"])
    assert query["per_page"] == ["100"]


def test_every_page_of_a_family_is_read(serve, tmp_path):
    copies = [
        entry(i, f"{LINUX}a-{i:08x}", ref=f"refs/pull/{i}/merge", age_minutes=i)
        for i in range(1, 251)
    ]
    keeper = entry(999, f"{LINUX}a-main", age_minutes=9999)
    server = serve([*copies, keeper])
    done = prune(server, tmp_path, LINUX)
    assert done.returncode == 0, done.stderr
    assert [e["id"] for e in server.entries] == [999]
    assert len(server.reads) == 3


def test_a_family_with_no_main_copy_loses_nothing_and_warns(serve, tmp_path):
    family = [e for e in recorded_family(LINUX) if e["ref"] != MAIN]
    assert family
    server = serve(family)
    done = prune(server, tmp_path, LINUX)
    assert done.returncode == 0, done.stderr
    assert server.deleted == []
    assert "::warning::" in done.stderr and "no copy on main" in done.stderr
    assert f"{LINUX}: kept nothing, deleted 0, freed 0 bytes" in done.stdout


@pytest.mark.parametrize(
    "family", ["nx-cache-", "nx-cache-123", ""], ids=["nx", "nx-key", "empty"]
)
def test_a_refused_family_is_a_usage_error_that_touches_nothing(
    serve, tmp_path, family
):
    server = serve([entry(1, "nx-cache-123"), entry(2, "nx-cache-456")])
    done = prune(server, tmp_path, family)
    assert done.returncode == 2, done.stdout
    assert "usage:" in done.stderr
    assert server.reads == [] and server.deleted == []


@pytest.mark.parametrize(
    "args",
    [[], ["--family"], ["--bogus", "x"], ["--family", LINUX, "--repo", "no-slash"]],
    ids=["none", "no-value", "unknown", "bad-repo"],
)
def test_other_invalid_invocations_are_usage_errors(tmp_path, args):
    done = subprocess.run(
        ["node", str(PRUNE), *args],
        env={**os.environ, "GITHUB_REPOSITORY": REPO},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode == 2, done.stdout
    assert "usage:" in done.stderr


def test_a_failed_delete_warns_and_carries_on_to_the_rest(serve, tmp_path):
    keeper = entry(1, f"{LINUX}a-main", size=10)
    refused = entry(2, f"{LINUX}a-old", size=20, age_minutes=5)
    deleted = entry(3, f"{LINUX}a-older", size=40, age_minutes=10)
    server = serve([keeper, refused, deleted])
    server.fail_delete[2] = 403
    done = prune(server, tmp_path, LINUX)
    assert done.returncode == 0, done.stderr
    assert "::warning::" in done.stderr and "HTTP 403" in done.stderr
    assert server.deleted == [3]
    assert f"{LINUX}: kept {LINUX}a-main, deleted 1, freed 40 bytes" in done.stdout


def test_a_delete_answering_404_counts_as_gone(serve, tmp_path):
    keeper = entry(1, f"{LINUX}a-main", size=10)
    server = serve([keeper, entry(2, f"{LINUX}a-old", size=20, age_minutes=5)])
    server.fail_delete[2] = 404
    done = prune(server, tmp_path, LINUX)
    assert done.returncode == 0, done.stderr
    assert done.stderr == ""
    assert f"{LINUX}: kept {LINUX}a-main, deleted 1, freed 20 bytes" in done.stdout


def test_a_failed_read_warns_deletes_nothing_and_goes_on_to_the_next_family(
    serve, tmp_path
):
    # The first family's second page fails, so what its first page showed is not all of it.
    first = [
        entry(i, f"{LINUX}a-{i:08x}", ref=f"refs/pull/{i}/merge", age_minutes=i)
        for i in range(1, 121)
    ]
    other = "v0-rust-test-macos-"
    keeper = entry(500, f"{other}a-main", size=10)
    old = entry(501, f"{other}a-old", size=20, age_minutes=5)
    server = serve([*first, keeper, old])
    server.fail_page[2] = 500
    done = prune(server, tmp_path, LINUX, other)
    assert done.returncode == 0, done.stderr
    assert "::warning::" in done.stderr and "HTTP 500" in done.stderr
    assert server.deleted == [501]
    assert f"{LINUX}: kept unknown, deleted 0, freed 0 bytes" in done.stdout
    assert f"{other}: kept {other}a-main, deleted 1, freed 20 bytes" in done.stdout


@pytest.mark.parametrize(
    "malformed",
    [{"id": "../../../contents"}, {"id": -1}, {"ref": None}, {"size_in_bytes": "big"}],
    ids=["path-in-id", "negative-id", "no-ref", "size-not-a-number"],
)
def test_a_malformed_entry_warns_deletes_nothing_and_goes_on_to_the_next_family(
    serve, tmp_path, malformed
):
    keeper = entry(1, f"{LINUX}a-main", size=10)
    old = entry(2, f"{LINUX}a-old", size=20, age_minutes=5)
    bad = {**entry(3, f"{LINUX}a-bad", size=30, age_minutes=9), **malformed}
    other = "v0-rust-test-macos-"
    other_keeper = entry(500, f"{other}a-main", size=10)
    other_old = entry(501, f"{other}a-old", size=20, age_minutes=5)
    server = serve([keeper, old, bad, other_keeper, other_old])
    done = prune(server, tmp_path, LINUX, other)
    assert done.returncode == 0, done.stderr
    assert "::warning::" in done.stderr and "malformed entry" in done.stderr
    assert server.deleted == [501]
    assert f"{LINUX}: kept unknown, deleted 0, freed 0 bytes" in done.stdout


def test_an_unreachable_host_warns_and_exits_zero(tmp_path):
    done = subprocess.run(
        ["node", str(PRUNE), "--family", LINUX],
        env={
            **os.environ,
            "GITHUB_API_URL": "http://127.0.0.1:1",
            "GITHUB_REPOSITORY": REPO,
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode == 0
    assert "::warning::" in done.stderr


def test_a_token_is_never_sent_over_a_host_that_is_not_https_or_loopback(tmp_path):
    done = subprocess.run(
        ["node", str(PRUNE), "--family", LINUX],
        env={
            **os.environ,
            "GITHUB_API_URL": "http://example.com",
            "GITHUB_REPOSITORY": REPO,
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode == 2
    assert "HTTPS or loopback" in done.stderr


def family_of(key: str) -> str:
    return re.sub(r"(-[0-9a-f]{6,})+$", "", key)


RELEASE_PLZ = "v0-rust-release-plz-"
# Onetaskgraph's listing with the Linux family's pull-request copy gone: each named family
# then holds its two copies on main, the most a working cleanup leaves.
TWO_COPIES = [
    e
    for e in RECORDED["actions_caches"]
    if not (e["key"].startswith(LINUX) and e["ref"] != MAIN)
]


def older_copies(entries: list[CacheEntry], family: str) -> list[CacheEntry]:
    members = sorted(
        (e for e in entries if e["key"].startswith(family)),
        key=lambda e: e["created_at"],
        reverse=True,
    )
    return members[1:]


def expected_figure(
    usage_bytes: int, older: list[CacheEntry], limit: int = 10
) -> float:
    counted = usage_bytes - sum(e["size_in_bytes"] for e in older)
    return round((limit * GIB - counted) / 1_000_000_000, 3)


def unrelated(count: int) -> list[CacheEntry]:
    """Per-pull-request caches of the recorded shape: results, `bun-` and `setup-uv-`."""
    shapes = [
        e for e in RECORDED["actions_caches"] if not e["key"].startswith("v0-rust-")
    ]
    made: list[CacheEntry] = []
    for i in range(count):
        shape = shapes[i % len(shapes)]
        digest = hashlib.sha256(str(i).encode()).hexdigest()
        key = (
            f"nx-cache-{int(digest[:16], 16)}"
            if shape["key"].startswith("nx-cache-")
            else f"{family_of(shape['key'])}-{digest[:8]}"
        )
        made.append(
            {
                **entry(
                    20_000_000_000 + i,
                    key,
                    ref=f"refs/pull/{4000 + i % 900}/merge",
                    size=shape["size_in_bytes"],
                    age_minutes=i,
                ),
                "version": shape["version"],
            }
        )
    return made


def grown(family: str, copies: int) -> list[CacheEntry]:
    """Pull-request copies of a family, all older than its newest recorded copy on main."""
    newest = max(
        (e for e in TWO_COPIES if e["key"].startswith(family)),
        key=lambda e: e["created_at"],
    )
    return [
        entry(
            30_000_000_000 + i,
            f"{family_of(newest['key'])}-{i:08x}",
            ref=f"refs/pull/{5000 + i}/merge",
            size=newest["size_in_bytes"] - i,
            age_minutes=60 + i,
        )
        for i in range(copies)
    ]


def cache_reads(server: Github) -> list[dict[str, list[str]]]:
    return [
        parse_qs(urlparse(r).query) for r in server.reads if "/actions/caches?" in r
    ]


def test_the_reads_stay_fixed_however_many_caches_the_repository_holds(serve, tmp_path):
    families = (LINUX, RELEASE_PLZ)
    listings = {
        "recorded": TWO_COPIES,
        "6,000 unrelated": [*TWO_COPIES, *unrelated(6000)],
        "a family of 500": [*TWO_COPIES, *unrelated(6000), *grown(LINUX, 500)],
    }
    counts = {}
    for name, entries in listings.items():
        server = serve(entries)
        done, result = headroom(server, tmp_path, *families)
        assert done.returncode == 0, (name, done.stderr)
        assert (result["value"] == 0) == (name == "a family of 500"), name
        counts[name] = len(server.reads)
        assert f"requests: {len(server.reads)};" in result["detail"]
        reads = cache_reads(server)
        # No second page of anything, one read per named family, and of the reads not
        # narrowed by key only the single size-sorted page.
        assert all(q.get("page", ["1"]) == ["1"] for q in reads), name
        for family in families:
            assert sum(q.get("key") == [family] for q in reads) == 1, name
        assert [q for q in reads if "key" not in q] == [
            {"sort": ["size_in_bytes"], "direction": ["desc"], "per_page": ["100"]}
        ], name
        results = [q for q in reads if q.get("key") == ["nx-cache-"]]
        assert results == [
            {
                "key": ["nx-cache-"],
                "sort": ["created_at"],
                "direction": ["asc"],
                "per_page": ["1"],
            }
        ]
    # The storage limit, the usage, a page per family, the oldest result, the largest page.
    assert set(counts.values()) == {2 + len(families) + 2}, counts


def test_the_figure_is_the_usage_less_the_named_families_older_copies(serve, tmp_path):
    entries = TWO_COPIES
    older = [*older_copies(entries, LINUX), *older_copies(entries, RELEASE_PLZ)]
    assert len(older) == 2 and all(e["size_in_bytes"] for e in older)
    listed = sum(e["size_in_bytes"] for e in entries)
    server = serve(entries)
    # GitHub's usage ran 506 MB behind the listing while caches were being deleted.
    lagging = listed + 506_451_599
    server.usage = usage_of(entries, lag_bytes=506_451_599, lag_count=548)
    done, result = headroom(server, tmp_path, LINUX, RELEASE_PLZ)
    assert done.returncode == 0, done.stderr
    assert result["value"] == expected_figure(lagging, older)
    assert result["value"] != expected_figure(listed, older)
    detail = result["detail"]
    counted = lagging - sum(e["size_in_bytes"] for e in older)
    assert (
        f"allowance: 10737418240 bytes (max_cache_size_gb 10), 10.73741824 GB; "
        f"counted {counted} bytes" in detail
    )
    assert (
        f"usage: {lagging} bytes in {len(entries) + 548} entries, GitHub's "
        "actions/cache/usage figure, which can lag the listing" in detail
    )
    for family, superseded in ((LINUX, older[0]), (RELEASE_PLZ, older[1])):
        newest = max(
            (e for e in entries if e["key"].startswith(family)),
            key=lambda e: e["created_at"],
        )
        assert (
            f"family {family}: newest {newest['key']}; 1 older copy, "
            f"{superseded['size_in_bytes']} bytes, not counted" in detail
        )
    # The result count and the oldest result's age.
    results = [e for e in entries if e["key"].startswith("nx-cache-")]
    assert f"results: {len(results)} entries; oldest result age: " in detail
    oldest = min(results, key=lambda e: e["created_at"])
    age = re.search(r"oldest result age: (\d+)s", detail)
    assert age
    stamp = datetime.fromisoformat(oldest["created_at"].replace("Z", "+00:00"))
    expected_age = (datetime.now(timezone.utc) - stamp).total_seconds()
    assert abs(int(age.group(1)) - expected_age) < 60
    # Non-result bytes per family among the 100 largest, older copies left out.
    largest = sorted(entries, key=lambda e: e["size_in_bytes"], reverse=True)[:100]
    older_ids = {e["id"] for e in older}
    non_results: dict[str, int] = {}
    for e in largest:
        if not e["key"].startswith("nx-cache-") and e["id"] not in older_ids:
            family = family_of(e["key"])
            non_results[family] = non_results.get(family, 0) + e["size_in_bytes"]
    assert (
        f"non-result bytes per family among the 100 largest of {len(entries)} entries:"
        in detail
    )
    lines = [line for line in detail.splitlines() if line.startswith("non-result ")]
    assert lines[1:] == [
        f"non-result {family}: {bytes_} bytes"
        for family, bytes_ in sorted(non_results.items(), key=lambda f: -f[1])
    ]
    # An entry below the 100 largest is no longer broken down.
    below = sorted(entries, key=lambda e: e["size_in_bytes"], reverse=True)[150]
    assert f"non-result {family_of(below['key'])}:" not in detail


def test_a_family_past_two_copies_reads_zero_with_a_lower_bound(serve, tmp_path):
    copies = grown(LINUX, 500)
    server = serve([*TWO_COPIES, *copies])
    done, result = headroom(server, tmp_path, LINUX)
    assert done.returncode == 0, done.stderr
    assert result["value"] == 0
    family = sorted(
        [e for e in [*TWO_COPIES, *copies] if e["key"].startswith(LINUX)],
        key=lambda e: e["created_at"],
        reverse=True,
    )
    on_page = family[1:100]
    bound = sum(e["size_in_bytes"] for e in on_page)
    measured = expected_figure(
        sum(e["size_in_bytes"] for e in [*TWO_COPIES, *copies]), on_page
    )
    assert (
        f"family {LINUX} holds 502 entries by total_count, more than the two a "
        f"working cleanup leaves: figure 0, measured {measured}; older copies on the one "
        f"page read, a lower bound: at least {bound} bytes" in result["detail"]
    )


def test_the_recorded_family_of_three_reads_zero_and_is_named(serve, tmp_path):
    # The recorded onetaskgraph listing's Linux family: two on main, one on a pull request.
    entries = RECORDED["actions_caches"]
    assert len(recorded_family(LINUX)) == 3
    done, result = headroom(serve(entries), tmp_path, LINUX)
    assert done.returncode == 0, done.stderr
    assert result["value"] == 0
    older = older_copies(entries, LINUX)
    measured = expected_figure(sum(e["size_in_bytes"] for e in entries), older)
    assert (
        f"family {LINUX} holds 3 entries by total_count, more than the two a working "
        f"cleanup leaves: figure 0, measured {measured}; older copies "
        f"{sum(e['size_in_bytes'] for e in older)} bytes" in result["detail"]
    )


def test_an_overlapping_prefix_past_two_copies_reads_zero_counting_each_copy_once(
    serve, tmp_path
):
    # GitHub answers `v0-rust-test-` with all three keys, so its total_count is 3: figure 0.
    # The Linux family's older copy is still its own, excluded from the usage once.
    linux = [
        entry(1, f"{LINUX}Linux-x64-aa11bb22", size=2_000_000_000),
        entry(2, f"{LINUX}Linux-x64-cc33dd44", size=3_000_000_000, age_minutes=60),
    ]
    macos = [entry(3, "v0-rust-test-macos-Darwin-arm64-ee55ff66", size=500)]
    server = serve([*linux, *macos])
    done, result = headroom(server, tmp_path, "v0-rust-test-", LINUX)
    assert done.returncode == 0, done.stderr
    assert result["value"] == 0
    detail = result["detail"]
    measured = expected_figure(5_000_000_500, [linux[1]])
    assert (
        "family v0-rust-test- holds 3 entries by total_count, more than the two a "
        f"working cleanup leaves: figure 0, measured {measured}; older copies 0 bytes"
        in detail
    )
    assert "family v0-rust-test-: newest v0-rust-test-macos-" in detail
    assert (
        f"family {LINUX}: newest {linux[0]['key']}; 1 older copy, 3000000000 bytes, "
        "not counted" in detail
    )
    assert "counted 2000000500 bytes" in detail


def test_an_allowance_of_10_is_10_737_gigabytes_before_anything_is_subtracted(
    serve, tmp_path
):
    done, result = headroom(serve([]), tmp_path)
    assert done.returncode == 0, done.stderr
    assert result["value"] == 10.737
    assert "results: 0 entries; oldest result age: n/a" in result["detail"]


def test_a_different_allowance_scales_in_gib(serve, tmp_path):
    done, result = headroom(serve([], limit=25), tmp_path)
    assert done.returncode == 0, done.stderr
    assert result["value"] == round(25 * GIB / 1_000_000_000, 3)
    assert f"allowance: {25 * GIB} bytes (max_cache_size_gb 25)" in result["detail"]
    assert "stated" not in result["detail"]


def test_bytes_over_the_line_read_negative_rather_than_error(serve, tmp_path):
    over = [entry(1, "v0-rust-test-linux-Linux-x64-aa11bb22", size=12_000_000_000)]
    done, result = headroom(serve(over), tmp_path)
    assert done.returncode == 0, done.stderr
    assert result["value"] == round((10 * GIB - 12_000_000_000) / 1_000_000_000, 3)
    assert result["value"] < 0


def test_a_named_familys_older_copy_leaves_the_figure_and_reaches_the_detail(
    serve, tmp_path
):
    newest = entry(1, f"{LINUX}Linux-x64-aa11bb22-cc33dd44", size=2_000_000_000)
    older = entry(
        2, f"{LINUX}Linux-x64-aa11bb22-ee55ff66", size=3_000_000_000, age_minutes=60
    )
    server = serve([newest, older])
    done, named = headroom(server, tmp_path, LINUX)
    assert done.returncode == 0, done.stderr
    assert named["value"] == round((10 * GIB - 2_000_000_000) / 1_000_000_000, 3)
    assert (
        f"family {LINUX}: newest {newest['key']}; 1 older copy, 3000000000 bytes, "
        "not counted" in named["detail"]
    )
    # The same listing with the family unnamed counts both copies in full.
    done, unnamed = headroom(server, tmp_path)
    assert done.returncode == 0, done.stderr
    assert unnamed["value"] == round((10 * GIB - 5_000_000_000) / 1_000_000_000, 3)
    assert "older copy" not in unnamed["detail"]


@pytest.mark.parametrize("status", [403, 429, 500])
def test_a_refused_usage_read_writes_no_figure(serve, tmp_path, status):
    server = serve(TWO_COPIES)
    server.usage_status = status
    done, result = headroom(server, tmp_path, LINUX)
    assert done.returncode == 1
    assert result is None
    assert f"GET actions/cache/usage answered HTTP {status}" in done.stderr


@pytest.mark.parametrize(
    "usage",
    [
        {"active_caches_count": 3},
        {"active_caches_size_in_bytes": "6694411595", "active_caches_count": 3},
        {"active_caches_size_in_bytes": 6694411595, "active_caches_count": -1},
    ],
    ids=["no-bytes", "bytes-as-text", "negative-count"],
)
def test_a_malformed_usage_writes_no_figure(serve, tmp_path, usage):
    server = serve(TWO_COPIES)
    server.usage_malformed = usage
    done, result = headroom(server, tmp_path)
    assert done.returncode == 1
    assert result is None
    assert "cache usage carries no active_caches_size_in_bytes" in done.stderr


@pytest.mark.parametrize("status", [403, 429, 500])
def test_a_refused_listing_read_writes_no_figure(serve, tmp_path, status):
    server = serve(TWO_COPIES)
    server.fail_page[1] = status
    done, result = headroom(server, tmp_path, LINUX)
    assert done.returncode == 1
    assert result is None
    assert f"key={LINUX}&sort=created_at" in done.stderr
    assert f"HTTP {status}" in done.stderr


@pytest.mark.parametrize(
    ("refused", "path"),
    [
        (
            ("nx-cache-", "created_at", "asc"),
            "actions/caches?key=nx-cache-&sort=created_at&direction=asc&per_page=1",
        ),
        (
            ("", "size_in_bytes", "desc"),
            "actions/caches?sort=size_in_bytes&direction=desc&per_page=100",
        ),
    ],
    ids=["oldest-result", "largest-entries"],
)
def test_a_refused_read_after_the_family_reads_writes_no_figure(
    serve, tmp_path, refused, path
):
    # Every read before it answered, so only this one read leaves the figure unwritten.
    server = serve(TWO_COPIES)
    server.fail_listing[refused] = 500
    done, result = headroom(server, tmp_path, LINUX, RELEASE_PLZ)
    assert done.returncode == 1
    assert result is None
    assert f"GET {path} answered HTTP 500" in done.stderr
    keys = [q.get("key") for q in cache_reads(server)]
    assert [LINUX] in keys and [RELEASE_PLZ] in keys
    assert any("/actions/cache/usage" in r for r in server.reads)


@pytest.mark.parametrize("prefix", ["v0-rust-a_b-", "v0-rust-a%b-"])
def test_a_wildcard_in_a_named_family_keeps_only_its_literal_entries(
    serve, tmp_path, prefix
):
    # GitHub's filter reads `_` as any one character and `%` as any run, so the family's page
    # also holds a newer key that only matches the wildcard. It is not the family's copy.
    own = entry(1, f"{prefix}Linux-x64-aa11bb22", size=3_000_000_000, age_minutes=60)
    stranger = entry(2, "v0-rust-axb-Linux-x64-cc33dd44", size=2_000_000_000)
    server = serve([own, stranger])
    done, result = headroom(server, tmp_path, prefix)
    assert done.returncode == 0, done.stderr
    family = [q for q in cache_reads(server) if q.get("key") == [prefix]]
    assert len(family) == 1
    # Nothing is the family's older copy, so the usage counts in full.
    assert result["value"] == expected_figure(5_000_000_000, [])
    assert (
        f"family {prefix}: newest {own['key']}; 0 older copies, 0 bytes, not counted"
        in result["detail"]
    )


def test_the_double_answers_usage_in_the_recorded_fields(serve, tmp_path):
    # One source for the usage contract: the double's answer has the recording's fields and
    # types, and the recorded answer itself is read as the usage total.
    recorded = RECORDED_USAGE["response"]
    assert RECORDED_USAGE["endpoint"] == "GET /repos/{r}/actions/cache/usage"
    assert set(recorded) == set(CacheUsage.__annotations__)
    served = usage_of(TWO_COPIES)
    assert {k: type(v) for k, v in served.items()} == {
        k: type(v) for k, v in recorded.items()
    }
    server = serve(TWO_COPIES)
    server.usage = recorded
    done, result = headroom(server, tmp_path)
    assert done.returncode == 0, done.stderr
    assert result["value"] == expected_figure(
        recorded["active_caches_size_in_bytes"], []
    )
    assert (
        f"usage: {recorded['active_caches_size_in_bytes']} bytes in "
        f"{recorded['active_caches_count']} entries" in result["detail"]
    )


@pytest.mark.parametrize(
    "malformed",
    [{"id": None}, {"key": 7}, {"created_at": "yesterday"}],
    ids=["no-id", "key-not-text", "no-date"],
)
def test_a_malformed_entry_writes_no_figure(serve, tmp_path, malformed):
    server = serve(
        [entry(1, f"{LINUX}a-main", size=10), {**entry(2, "other-a"), **malformed}]
    )
    done, result = headroom(server, tmp_path)
    assert done.returncode == 1
    assert result is None
    assert "malformed entry" in done.stderr


def test_a_family_page_short_of_its_own_total_writes_no_figure(serve, tmp_path):
    server = serve([entry(1, f"{LINUX}Linux-x64-aa11bb22")])
    server.total_count_extra = 1
    done, result = headroom(server, tmp_path, LINUX)
    assert done.returncode == 1
    assert result is None
    assert f"family {LINUX} is incomplete: 1 of 2 entries read" in done.stderr


def test_a_storage_limit_answered_403_uses_the_stated_allowance_and_says_so(
    serve, tmp_path
):
    entries = TWO_COPIES
    # The double's own limit differs, so only the stated allowance can give this figure.
    server = serve(entries, limit=25)
    server.limit_status = 403
    done, result = headroom(server, tmp_path, LINUX)
    assert done.returncode == 0, done.stderr
    usage = sum(e["size_in_bytes"] for e in entries)
    assert result["value"] == expected_figure(usage, older_copies(entries, LINUX))
    detail = result["detail"]
    assert (
        "allowance: 10737418240 bytes (GitHub's stated 10 GiB allowance; "
        "actions/cache/storage-limit answered HTTP 403), 10.73741824 GB" in detail
    )
    assert "max_cache_size_gb" not in detail
    assert "requests: 5;" in detail


def test_a_storage_limit_403_followed_by_a_refused_usage_read_writes_no_figure(
    serve, tmp_path
):
    # A rate-limited token is answered 403 on both, and the usage still has to be read.
    server = serve(TWO_COPIES)
    server.limit_status = 403
    server.usage_status = 403
    done, result = headroom(server, tmp_path)
    assert done.returncode == 1
    assert result is None
    assert "actions/cache/usage answered HTTP 403" in done.stderr


@pytest.mark.parametrize("status", [401, 404, 429, 500])
def test_a_storage_limit_failing_any_other_way_writes_no_figure(
    serve, tmp_path, status
):
    server = serve(TWO_COPIES)
    server.limit_status = status
    done, result = headroom(server, tmp_path)
    assert done.returncode == 1
    assert result is None
    assert f"actions/cache/storage-limit answered HTTP {status}" in done.stderr


def test_a_storage_limit_with_no_figure_writes_no_figure(serve, tmp_path):
    server = serve([], limit=0)
    done, result = headroom(server, tmp_path)
    assert done.returncode == 1
    assert result is None
    assert "storage limit carries no max_cache_size_gb" in done.stderr


@pytest.mark.parametrize(
    "args", [["--family"], ["--repo", "no-slash"], ["--bogus", "x"]]
)
def test_invalid_invocations_exit_2_writing_nothing(serve, tmp_path, args):
    result = tmp_path / "result.json"
    done = subprocess.run(
        ["bash", staged_figures(tmp_path), "cache-headroom", *args],
        env={
            **os.environ,
            "ONEBUDGETSPEC_RESULT": str(result),
            "GH_TOKEN": "test-token",
            "GITHUB_API_URL": serve([]).url,
            "GITHUB_REPOSITORY": REPO,
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode == 2, done.stdout
    assert not result.exists()


def test_it_needs_no_onevcs_and_refuses_with_no_token(serve, tmp_path):
    result = tmp_path / "result.json"
    env = {
        **os.environ,
        "ONEBUDGETSPEC_RESULT": str(result),
        "GITHUB_API_URL": serve([]).url,
        "GITHUB_REPOSITORY": REPO,
        "ONEVCS": "/nonexistent/onevcs",
    }
    env.pop("GH_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    run = ["bash", staged_figures(tmp_path), "cache-headroom"]
    done = subprocess.run(run, env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == 1
    assert "no token" in done.stderr
    assert not result.exists()
    env["GITHUB_TOKEN"] = "test-token"
    done = subprocess.run(run, env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert json.loads(result.read_text())["value"] == 10.737
