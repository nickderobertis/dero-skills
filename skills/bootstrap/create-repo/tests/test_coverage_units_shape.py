"""The composed Rust coverage shape and what `check_repo_baseline.py` holds it to."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
import yaml
from ci_cd_shape import (
    CHECKER,
    COMPOSER,
    GOOD_COMPILE,
    NAME,
    compose,
    pinned_coverage_tools,
    workspace_files,
)
from test_check_repo_baseline import crb

CI = Path(__file__).resolve().parents[1] / "assets" / "ci"


@pytest.mark.parametrize("script", ["coverage-unit.sh", "coverage-merge.mjs"])
def test_each_script_header_matches_its_body_and_versions_file(script):
    path = CI / script
    header = crb.parse_figures_header(path.read_bytes())
    assert header is not None and header.version >= 1
    assert crb.figures_digest(header.body) == header.sha256
    entries = crb.read_figures_versions(path.with_suffix(".versions"))
    assert entries[-1] == crb.FiguresVersion(header.version, header.sha256)
    text = path.read_text()
    for needle in (
        "Exit:",
        "Reads",
        "Writes" if script.endswith("sh") else "Writes nothing",
    ):
        assert needle in text
    assert (
        "--fail-under-lines" if script.endswith("mjs") else "<cargo llvm-cov arguments>"
    ) in text


@pytest.mark.parametrize(
    ("manifest", "before", "after", "kind"),
    [
        ("crates/lib/project.json", '"name": "demo-lib"', '"name": "-lib"', "project"),
        ("crates/lib/Cargo.toml", 'name = "demo-lib"', 'name = "-lib"', "package"),
        ("crates/lib/project.json", '"name": "demo-lib"', '"name": "a b"', "project"),
    ],
    ids=["leading-hyphen-project", "leading-hyphen-package", "space-in-project"],
)
def test_the_composer_refuses_a_name_a_unit_command_cannot_carry(
    tmp_path, manifest, before, after, kind
):
    repo = compose(
        tmp_path / "repo", "rust", "linux", files=workspace_files(GOOD_COMPILE)
    )
    path = repo / manifest
    original = re.sub(r'"name":\s+"demo-lib"', '"name": "demo-lib"', path.read_text())
    assert before in original
    path.write_text(original.replace(before, after))
    done = subprocess.run(
        ["uv", "run", "--script", str(COMPOSER), "--ci-cd", str(repo)]
        + ["--language", "rust", "--name", NAME, "--platforms", "linux"],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 2, done.stderr
    assert "a coverage unit's command cannot carry" in done.stderr
    assert f"rename the {kind}" in done.stderr


@pytest.mark.parametrize("script", ["coverage-unit.sh", "coverage-merge.mjs"])
def test_editing_a_script_without_its_header_fails_the_digest(script):
    original = (CI / script).read_bytes()
    edited = original + b"\n# an edit left unstamped\n"
    header = crb.parse_figures_header(edited)
    assert crb.figures_digest(header.body) != header.sha256


def test_the_composer_writes_cached_units_and_a_merge_naming_every_one(tmp_path):
    repo = compose(
        tmp_path / "repo", "rust", "linux", files=workspace_files(GOOD_COMPILE)
    )
    project = json.loads((repo / "crates/lib/project.json").read_text())
    target = project["targets"]["test"]
    assert target["cache"] is True
    assert target["outputs"] == ["{workspaceRoot}/target/coverage-units/demo-lib.lcov"]
    root = json.loads((repo / "project.json").read_text())
    assert root["name"] == f"{NAME}-coverage"
    assert (
        "coverage-merge.mjs --fail-under-lines 96 --dir target/coverage-units --unit demo-lib"
        in root["targets"]["coverage"]["command"]
    )
    assert root["targets"]["coverage"]["dependsOn"] == [
        {"projects": ["demo-lib"], "target": "test"}
    ]
    assert (repo / "scripts/coverage-unit.sh").stat().st_mode & 0o111
    assert (repo / "scripts/coverage-merge.mjs").is_file()


def baseline(repo: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["uv", "run", "--script", str(CHECKER), str(repo)],
        capture_output=True,
        text=True,
    )


def findings(repo: Path) -> str:
    done = baseline(repo)
    return done.stdout + done.stderr


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    files = {
        **workspace_files(GOOD_COMPILE),
        ".cargo/config.toml": '[build]\ntarget-dir = "target"\n[profile.dev]\ndebug = 1\n',
    }
    return compose(tmp_path / "repo", "rust", "linux", files=files)


def test_the_composers_fresh_output_has_no_error(repo):
    assert "ERROR" not in findings(repo)


def _mutate(repo: Path, relative: str, change) -> None:
    path = repo / relative
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


def uncached(project) -> None:
    project["targets"]["test"]["cache"] = False


def extra_output(project) -> None:
    project["targets"]["test"]["outputs"].append("{workspaceRoot}/target/x.profdata")


def misses_pins(project) -> None:
    project["targets"]["test"]["inputs"] = ["{projectRoot}/**/*"]


def spawned_through_a_coverage_run(project) -> None:
    project["targets"]["test"]["dependsOn"] = [
        {"projects": ["demo-lib"], "target": "test"}
    ]


class ShapeCase(NamedTuple):
    """One break of a unit's shape, and what its one finding must say."""

    relative: str
    change: Callable[[dict], None]
    message: str
    remedy: str


CASES: dict[str, ShapeCase] = {
    "uncached": ShapeCase(
        "crates/lib/project.json", uncached, "is not cached", "cache: true"
    ),
    "not only its LCOV": ShapeCase(
        "crates/lib/project.json",
        extra_output,
        "declares outputs",
        "one LCOV report",
    ),
    "inputs miss the pins": ShapeCase(
        "crates/lib/project.json",
        misses_pins,
        "inputs miss",
        "tool pin",
    ),
    "depends on a coverage run": ShapeCase(
        "crates/lib/project.json",
        spawned_through_a_coverage_run,
        "coverage run for a binary",
        "coverage-build",
    ),
}


@pytest.mark.parametrize("name", CASES, ids=list(CASES))
def test_a_unit_that_breaks_the_shape_is_one_error_naming_the_remedy(repo, name):
    case = CASES[name]
    _mutate(repo, case.relative, case.change)
    out = findings(repo)
    errors = [line for line in out.splitlines() if line.startswith("ERROR")]
    relevant = [line for line in errors if "coverage" in line]
    assert len(relevant) == 1, errors
    assert case.message in relevant[0]
    assert case.remedy in out


def test_a_check_that_omits_a_unit_is_one_error_naming_the_remedy(repo):
    def drop_unit(root) -> None:
        target = root["targets"]["coverage"]
        target["command"] = target["command"].replace(
            " --unit demo-lib", " --unit other"
        )

    _mutate(repo, "project.json", drop_unit)
    out = findings(repo)
    assert "no combined coverage check names every unit" in out and "--unit" in out


CI_YML = Path(__file__).resolve().parents[4] / ".github" / "workflows" / "ci.yml"


def test_this_repositorys_ci_installs_the_composed_coverage_pins():
    text = CI_YML.read_text()
    for tool, version in pinned_coverage_tools().items():
        pins = re.findall(rf"{re.escape(tool)}@([\w.+-]+)", text)
        assert pins == [version, version], (
            f"{tool} drifted from the composed pin: {pins}"
        )


TOOLCHAIN_STEP = "Install strace and the pinned Rust toolchain with its llvm tools"
TOOLCHAIN_TEMPLATE = Path(
    "skills/bootstrap/create-repo/assets/rust-toolchain.toml.template"
)


def _toolchain_step_scripts() -> list[str]:
    jobs = yaml.safe_load(CI_YML.read_text())["jobs"]
    return [
        step["run"]
        for job in jobs.values()
        for step in job.get("steps", [])
        if step.get("name") == TOOLCHAIN_STEP
    ]


def _run_toolchain_step(tmp_path: Path, script: str, template: str):
    """Run the CI step's own shell, as the runner does, with sudo and rustup logging calls.

    A real `rustup toolchain install` downloads a toolchain (minutes, network), so the two
    commands that reach outside are doubled; the channel lookup and its guard run for real.
    """
    (tmp_path / TOOLCHAIN_TEMPLATE).parent.mkdir(parents=True)
    (tmp_path / TOOLCHAIN_TEMPLATE).write_text(template)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls"
    for tool in ("sudo", "rustup"):
        (bin_dir / tool).write_text(f'#!/bin/sh\necho "{tool} $*" >> "{log}"\n')
        (bin_dir / tool).chmod(0o755)
    done = subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=tmp_path,
        env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return done, [c for c in calls if c.startswith("rustup ")]


def test_ci_installs_and_defaults_the_skills_pinned_rust_channel(tmp_path):
    scripts = _toolchain_step_scripts()
    assert len(scripts) == 2, "check and check-all each provision the pinned toolchain"
    assert len(set(scripts)) == 1, "the two jobs' toolchain steps drifted apart"
    template = (CI_YML.parents[2] / TOOLCHAIN_TEMPLATE).read_text()
    channel = re.search(r'^channel = "(.+)"$', template, re.M).group(1)
    done, rustup = _run_toolchain_step(tmp_path, scripts[0], template)
    assert done.returncode == 0, done.stderr
    assert rustup == [
        f"rustup toolchain install {channel} --profile minimal --component llvm-tools",
        f"rustup default {channel}",
    ]


def test_ci_refuses_a_template_without_a_channel_and_installs_nothing(tmp_path):
    template = (CI_YML.parents[2] / TOOLCHAIN_TEMPLATE).read_text()
    unpinned = re.sub(r"^channel = .*\n", "", template, flags=re.M)
    done, rustup = _run_toolchain_step(tmp_path, _toolchain_step_scripts()[0], unpinned)
    assert done.returncode == 1
    assert (
        "::error::no channel in the skill's rust-toolchain.toml.template" in done.stdout
    )
    assert rustup == []


def test_a_target_running_instrumented_tests_with_cache_false_is_an_error(repo):
    def plain_llvm_cov(project) -> None:
        project["targets"]["test"]["command"] = (
            "cargo llvm-cov --no-report nextest -p demo-lib"
        )
        project["targets"]["test"]["cache"] = False

    _mutate(repo, "crates/lib/project.json", plain_llvm_cov)
    out = findings(repo)
    assert "runs instrumented tests with `cache: false`" in out
    assert "coverage-unit.sh" in out


def _doubled_cargo(tmp_path: Path, body: str) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cargo = bin_dir / "cargo"
    cargo.write_text(f"#!/usr/bin/env bash\n{body}\n")
    cargo.chmod(0o755)
    return {"PATH": f"{bin_dir}:{os.environ['PATH']}"}


def _unit(root: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "scripts/coverage-unit.sh", *args],
        cwd=root,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
    )


@pytest.fixture
def unit_root(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()
    shutil.copy(CI / "coverage-unit.sh", tmp_path / "scripts/coverage-unit.sh")
    return tmp_path


def test_coverage_unit_refuses_a_bad_unit_name_and_usage(unit_root):
    named = _unit(unit_root, {}, "bad.name", "--", "nextest")
    assert named.returncode == 2 and "is not a unit name" in named.stderr
    assert "bad.name" in named.stderr and "ACTION:" in named.stderr
    assert _unit(unit_root, {}, "unit-only").returncode == 2
    refused = _unit(unit_root, {}, "--tool-version", "gcc")
    assert refused.returncode == 2 and "'--tool-version gcc'" in refused.stderr
    assert "ACTION:" in refused.stderr


def _show_env_double(tmp_path: Path, printed: str) -> tuple[dict[str, str], Path]:
    """A cargo whose `llvm-cov show-env` prints ``printed`` and which logs any other call."""
    (tmp_path / "printed").write_text(printed)
    called = tmp_path / "called"
    return (
        _doubled_cargo(
            tmp_path,
            'if [ "$1 $2" = "llvm-cov show-env" ]; then\n'
            f"  cat {tmp_path / 'printed'}\n"
            "else\n"
            f'  printf "%s|%s\\n" "$*" "$FROM_SHOW_ENV" >> {called}\n'
            "fi",
        ),
        called,
    )


@pytest.mark.parametrize(
    ("printed", "value"),
    [
        ("export FROM_SHOW_ENV=/a/b-c.d\n", "/a/b-c.d"),
        (
            "export FROM_SHOW_ENV='-C\x1finstrument coverage'\n",
            "-C\x1finstrument coverage",
        ),
        ("export FROM_SHOW_ENV='it'\\''s'\n", "it's"),
    ],
    ids=["bare", "quoted", "escaped-quote"],
)
def test_coverage_cargo_applies_the_assignments_show_env_prints(
    unit_root, tmp_path, printed, value
):
    env, called = _show_env_double(tmp_path, printed)
    done = _unit(unit_root, env, "--cargo", "--", "build", "-p", "demo")
    assert done.returncode == 0, done.stderr
    assert called.read_text() == f"build -p demo|{value}\n"


@pytest.mark.parametrize(
    "line",
    [
        "touch {marker}",
        "export FROM_SHOW_ENV=$(touch {marker})",
        "export FROM_SHOW_ENV=`touch {marker}`",
        "export FROM_SHOW_ENV=a; touch {marker}",
        "export FROM_SHOW_ENV='a'; touch {marker}",
        "export FROM_SHOW_ENV='a' && touch {marker} && echo 'b'",
    ],
    ids=[
        "command",
        "substitution",
        "backticks",
        "bare-then",
        "quoted-then",
        "quote-chain",
    ],
)
def test_coverage_cargo_runs_nothing_when_show_env_prints_more_than_assignments(
    unit_root, tmp_path, line
):
    marker = tmp_path / "ran"
    printed = f"export OK=1\n{line.format(marker=marker)}\n"
    env, called = _show_env_double(tmp_path, printed)
    done = _unit(unit_root, env, "--cargo", "--", "build")
    assert done.returncode == 1
    assert "other than an assignment" in done.stderr and "ACTION:" in done.stderr
    assert not marker.exists(), "an unvalidated line of show-env was evaluated"
    assert not called.exists(), "cargo ran after show-env was refused"


@pytest.mark.parametrize(
    ("fragment", "complaint"),
    [
        ("crates/(unclosed", "not a valid regular expression"),
        ("[unterminated", "not a valid regular expression"),
        ("generated/|", "matches every file"),
        (".*", "matches every file"),
    ],
    ids=["open-group", "open-bracket", "empty-alternative", "match-all"],
)
def test_coverage_unit_refuses_a_bad_ignore_fragment_before_touching_anything(
    unit_root, tmp_path, fragment, complaint
):
    report = unit_root / "target/coverage-units/unit.lcov"
    report.parent.mkdir(parents=True)
    report.write_text("the previous report\n")
    ran = tmp_path / "cargo-ran"
    env = _doubled_cargo(tmp_path, f'touch "{ran}"')
    env["COVERAGE_UNIT_IGNORE_REGEX"] = fragment
    done = _unit(unit_root, env, "unit", "--", "nextest")
    assert done.returncode == 2, done.stderr
    assert "COVERAGE_UNIT_IGNORE_REGEX" in done.stderr and complaint in done.stderr
    assert fragment in done.stderr and "ACTION:" in done.stderr
    assert not ran.exists() and report.read_text() == "the previous report\n"


def test_coverage_unit_runs_with_a_valid_ignore_fragment(unit_root, tmp_path):
    ran = tmp_path / "cargo-ran"
    env = _doubled_cargo(tmp_path, f'touch "{ran}"')
    env["COVERAGE_UNIT_IGNORE_REGEX"] = "crates/generated/.*[.]rs$"
    done = _unit(unit_root, env, "unit", "--", "nextest")
    assert ran.exists(), done.stderr
    assert "COVERAGE_UNIT_IGNORE_REGEX" not in done.stderr


def test_coverage_unit_refuses_a_run_that_writes_no_profile(unit_root, tmp_path):
    env = _doubled_cargo(tmp_path, "exit 0")
    done = _unit(unit_root, env, "demo", "--", "nextest")
    assert done.returncode == 1 and "wrote no profile" in done.stderr


def test_coverage_unit_refuses_when_every_profile_is_unmergeable(unit_root, tmp_path):
    env = _doubled_cargo(
        tmp_path,
        "mkdir -p target/llvm-cov-target && printf garbage > target/llvm-cov-target/demo.1-1.profraw",
    )
    env["LLVM_PROFDATA"] = _profdata_rejecting_everything(tmp_path)
    done = _unit(unit_root, env, "demo", "--", "nextest")
    assert done.returncode == 1 and "unmergeable" in done.stderr
    kept = unit_root / "target/llvm-cov-target/demo.1-1.profraw"
    assert kept.read_text() == "garbage", "an unmerged profile was removed"


def _profdata_rejecting_everything(tmp_path: Path) -> str:
    double = tmp_path / "bin" / "fake-profdata"
    double.write_text('#!/usr/bin/env bash\necho "invalid profile" >&2\nexit 1\n')
    double.chmod(0o755)
    return str(double)


def _doubled_report_tools(unit_root: Path, tmp_path: Path) -> dict[str, str]:
    """Doubles past the point a real instrumented build can be spelled, so the report step runs."""
    env = _doubled_cargo(
        tmp_path,
        "mkdir -p target/llvm-cov-target/debug\n"
        "printf garbage > target/llvm-cov-target/demo.1-1.profraw\nexit 0",
    )
    lcov = tmp_path / "bin" / "fake-cov"
    lcov.write_text(
        '#!/usr/bin/env bash\ncase "$1" in export) printf "SF:/elsewhere/x.rs\\nend_of_record\\n";;'
        " *) echo llvm 1;; esac\n"
    )
    readobj = tmp_path / "bin" / "llvm-readobj"
    readobj.write_text('#!/usr/bin/env bash\necho "Build ID: abc"\n')
    profdata = tmp_path / "bin" / "fake-profdata"
    profdata.write_text(
        '#!/usr/bin/env bash\ncase "$1" in merge) shift; while [ $# -gt 0 ]; do if [ "$1" = -o ]; '
        'then : > "$2"; shift; fi; shift; done;; show) printf "Binary IDs:\\nabc\\n";; esac\n'
    )
    for tool in (lcov, readobj, profdata):
        tool.chmod(0o755)
    object_dir = unit_root / "target/llvm-cov-target/debug"
    object_dir.mkdir(parents=True)
    obj = object_dir / "real"
    obj.write_bytes(b"\x7fELF" + b"\0" * 12)
    obj.chmod(0o755)
    env["LLVM_COV"] = str(lcov)
    env["LLVM_PROFDATA"] = str(profdata)
    return env


def test_coverage_unit_refuses_a_file_outside_the_workspace(unit_root, tmp_path):
    env = _doubled_report_tools(unit_root, tmp_path)
    done = _unit(unit_root, env, "demo", "--", "nextest")
    assert done.returncode == 1 and "/elsewhere/x.rs" in done.stderr


def _find_failing_with(tmp_path: Path, message: str) -> None:
    double = tmp_path / "bin" / "find"
    double.write_text(
        '#!/usr/bin/env bash\ncase "$*" in *-perm*) ;; *) exec /usr/bin/find "$@";; esac\n'
        "printf '%s\\0' target/llvm-cov-target/debug/real\n"
        f"echo 'find: x: {message}' >&2\nexit 1\n"
    )
    double.chmod(0o755)


def test_a_file_vanishing_during_the_object_scan_is_tolerated(unit_root, tmp_path):
    env = _doubled_report_tools(unit_root, tmp_path)
    _find_failing_with(tmp_path, "No such file or directory")
    # Reaches the export step past the scan, which the outside-workspace refusal proves.
    assert "/elsewhere/x.rs" in _unit(unit_root, env, "demo", "--", "nextest").stderr


def test_another_find_error_during_the_object_scan_stops_the_report(
    unit_root, tmp_path
):
    env = _doubled_report_tools(unit_root, tmp_path)
    _find_failing_with(tmp_path, "Permission denied")
    done = _unit(unit_root, env, "demo", "--", "nextest")
    assert done.returncode == 1 and "could not list" in done.stderr


def test_off_linux_the_unit_runs_uninstrumented_and_writes_no_report(
    unit_root, tmp_path
):
    log = tmp_path / "cargo.args"
    env = _doubled_cargo(tmp_path, f'echo "$*" >> "{log}"')
    uname = tmp_path / "bin" / "uname"
    uname.write_text("#!/usr/bin/env bash\necho Darwin\n")
    uname.chmod(0o755)
    assert _unit(unit_root, env, "demo", "--", "nextest", "-p", "x").returncode == 0
    assert _unit(unit_root, env, "--cargo", "--", "build", "-p", "x").returncode == 0
    versions = _unit(unit_root, env, "--tool-version", "llvm-cov")
    assert versions.returncode == 0 and "unused off Linux" in versions.stdout
    assert log.read_text().splitlines() == ["nextest run -p x", "build -p x"]
    assert not (unit_root / "target/coverage-units/demo.lcov").exists()


def _merge(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["node", str(CI / "coverage-merge.mjs"), *args],
        cwd=root,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("--fail-under-lines", "96"),
        ("--fail-under-lines", "96.123", "--dir", "d", "--unit", "a"),
        ("--fail-under-lines", "101", "--dir", "d", "--unit", "a"),
        ("--fail-under-lines", "96", "--dir", "d", "--unit", "a", "--unit", "a"),
        ("--fail-under-lines", "96", "--dir", "d", "--unit"),
    ],
    ids=[
        "none",
        "partial",
        "too-precise",
        "above-100",
        "duplicate-unit",
        "no-unit-values",
    ],
)
def test_coverage_merge_refuses_a_bad_command_line(tmp_path, args):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.lcov").write_text("SF:x.rs\nDA:1,1\nend_of_record\n")
    assert _merge(tmp_path, *args).returncode == 2


@pytest.mark.parametrize("kind", ["absent", "a-file"])
def test_coverage_merge_refuses_a_dir_that_is_not_a_directory(tmp_path, kind):
    if kind == "a-file":
        (tmp_path / "d").write_text("SF:x.rs\nDA:1,1\nend_of_record\n")
    done = _merge(
        tmp_path, "--fail-under-lines", "0", "--dir", "d", "--unit", "alpha", "beta"
    )
    assert done.returncode == 2, done.stderr
    assert "--dir d: not an existing directory" in done.stderr
    assert "alpha, beta" in done.stderr


def test_coverage_merge_refuses_a_unit_name_that_leaves_its_directory(tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "outside.lcov").write_text("SF:x.rs\nDA:1,1\nend_of_record\n")
    done = _merge(
        tmp_path, "--fail-under-lines", "0", "--dir", "d", "--unit", "../outside"
    )
    assert done.returncode == 2 and "../outside" in done.stderr
    assert "a unit name" in done.stderr


@pytest.mark.parametrize(
    ("body", "complaint"),
    [
        ("SF:x.rs\nDA:0,1\nend_of_record\n", "malformed"),
        ("DA:1,1\nend_of_record\n", "malformed"),
        ("SF:x.rs\nNOPE:1\nend_of_record\n", "malformed"),
        ("end_of_record\n", "outside a record"),
        ("SF:x.rs\nDA:1,1\n", "truncated"),
        ("TN:\n", "hold no line"),
    ],
    ids=[
        "line-zero",
        "da-outside-sf",
        "unknown-record",
        "stray-end",
        "truncated",
        "no-lines",
    ],
)
def test_coverage_merge_refuses_a_malformed_report(tmp_path, body, complaint):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.lcov").write_text(body)
    done = _merge(tmp_path, "--fail-under-lines", "0", "--dir", "d", "--unit", "a")
    assert done.returncode == 2 and complaint in done.stderr


def test_an_edited_copy_of_either_script_is_an_error(repo):
    for script in ("scripts/coverage-unit.sh", "scripts/coverage-merge.mjs"):
        path = repo / script
        original = path.read_bytes()
        path.write_bytes(original + b"\n# edited in place\n")
        out = findings(repo)
        assert script in out and "ERROR" in out
        path.write_bytes(original)


@pytest.mark.parametrize("name", ["nx.json", "crates/lib/project.json"])
def test_a_non_json_config_is_a_finding_not_a_traceback(repo, name):
    (repo / name).write_text("not json")
    out = findings(repo)
    assert "not a JSON object" in out and "Traceback" not in out


@pytest.mark.parametrize(
    "table", ["dependencies", "dev-dependencies", "build-dependencies"]
)
def test_a_workspace_inherited_path_dependency_reaches_the_units_key(tmp_path, table):
    files = {
        **workspace_files(GOOD_COMPILE),
        "Cargo.toml": (
            '[workspace]\nmembers = ["crates/*"]\nresolver = "2"\n'
            '[workspace.dependencies]\ndemo-dep = { path = "crates/dep" }\n'
        ),
        "crates/lib/Cargo.toml": (
            '[package]\nname = "demo-lib"\nversion = "0.1.0"\nedition = "2021"\n'
            f"[{table}]\ndemo-dep = {{ workspace = true }}\n"
        ),
        "crates/dep/project.json": json.dumps(
            {"name": "demo-dep", "root": "crates/dep"}
        ),
    }
    repo = compose(tmp_path / "repo", "rust", "linux", files=files)
    project = json.loads((repo / "crates/lib/project.json").read_text())
    assert project["implicitDependencies"] == ["demo-dep"]
    assert "^coverageDependencyInputs" in project["targets"]["test"]["inputs"]


def test_a_workspace_inherited_binary_is_reached_through_its_coverage_build(tmp_path):
    files = {
        **workspace_files(GOOD_COMPILE),
        "Cargo.toml": (
            '[workspace]\nmembers = ["crates/*"]\nresolver = "2"\n'
            '[workspace.dependencies]\ndemo-dep = { path = "crates/dep" }\n'
        ),
        "crates/lib/Cargo.toml": (
            '[package]\nname = "demo-lib"\nversion = "0.1.0"\nedition = "2021"\n'
            "publish = false\n[dev-dependencies]\ndemo-dep = { workspace = true }\n"
        ),
        "crates/dep/src/main.rs": "fn main() {}\n",
        "crates/dep/project.json": json.dumps(
            {"name": "demo-dep", "root": "crates/dep"}
        ),
    }
    repo = compose(tmp_path / "repo", "rust", "linux", files=files)
    project = json.loads((repo / "crates/lib/project.json").read_text())
    assert project["targets"]["test"]["dependsOn"] == [
        {"projects": ["demo-dep"], "target": "coverage-build"}
    ]
    spawned = json.loads((repo / "crates/dep/project.json").read_text())
    assert spawned["targets"]["coverage-build"]["cache"] is False


@pytest.mark.parametrize(
    ("relative", "text", "message"),
    [
        (
            "crates/lib/project.json",
            '{"root": "crates/lib", "targets": {}}',
            "names no project",
        ),
        ("crates/lib/Cargo.toml", "[package]\n", "names no package"),
        (
            "crates/lib/project.json",
            '{"name": "lib; touch pwned", "root": "crates/lib", "targets": {}}',
            "rename the project",
        ),
        (
            "crates/lib/Cargo.toml",
            '[package]\nname = "lib$(touch pwned)"\n',
            "rename the package",
        ),
    ],
    ids=[
        "nameless-project",
        "nameless-package",
        "unsafe-project-name",
        "unsafe-package-name",
    ],
)
def test_the_composer_refuses_a_workspace_it_cannot_wire(
    tmp_path, relative, text, message
):
    files = {**workspace_files(GOOD_COMPILE), relative: text}
    with pytest.raises(AssertionError, match=message):
        compose(tmp_path / "repo", "rust", "linux", files=files)


def test_every_doc_stating_the_rust_floor_names_the_composers_floor():
    composer = (CI.parents[1] / "scripts" / "compose_repo_plan.py").read_text()
    floor = re.search(r'RUST_COVERAGE_FLOOR = "(\d+)"', composer).group(1)
    for relative in (
        "references/languages/rust.md",
        "references/ci.md",
        "references/intersections/rust-cli.md",
        "assets/justfile.template",
    ):
        text = (CI.parents[1] / relative).read_text()
        assert (
            f"--fail-under-lines {floor}" in text
            or f"Rust's default is {floor}" in text
            or f"({floor} on" in text
        ), relative


def test_a_failing_test_propagates_its_status_and_writes_no_report(unit_root, tmp_path):
    env = _doubled_cargo(
        tmp_path,
        "mkdir -p target/llvm-cov-target && printf partial > target/llvm-cov-target/demo.1-1.profraw\nexit 7",
    )
    done = _unit(unit_root, env, "demo", "--", "nextest")
    assert done.returncode == 7
    assert not (unit_root / "target/coverage-units/demo.lcov").exists()
    kept = unit_root / "target/llvm-cov-target/demo.1-1.profraw"
    assert kept.read_text() == "partial", "a failing run's profile was removed"


def test_a_merged_unit_removes_its_raw_profiles_and_no_other_units(unit_root, tmp_path):
    env = _doubled_report_tools(unit_root, tmp_path)
    cov = unit_root / "target/llvm-cov-target"
    other = cov / "demo-e2e.1-1.profraw"
    other.write_text("another unit's")
    # Past the merge, the report step refuses the doubled export's path.
    assert "/elsewhere/x.rs" in _unit(unit_root, env, "demo", "--", "nextest").stderr
    assert sorted(p.name for p in cov.glob("*.profraw")) == [other.name]
    assert other.read_text() == "another unit's"


def test_a_merged_profile_that_cannot_be_removed_stops_the_unit(unit_root, tmp_path):
    env = _doubled_report_tools(unit_root, tmp_path)
    cov = unit_root / "target/llvm-cov-target"
    double = Path(env["LLVM_PROFDATA"])
    # The merge writes its output, then the directory turns read-only, so `rm` is refused.
    double.write_text(
        double.read_text().replace(': > "$2";', f': > "$2"; chmod a-w {cov};')
    )
    try:
        done = _unit(unit_root, env, "demo", "--", "nextest")
    finally:
        cov.chmod(0o755)
    assert done.returncode == 1, done.stderr
    assert "could not remove the merged raw profiles of demo" in done.stderr
    assert "ACTION:" in done.stderr and "Permission denied" in done.stderr
    assert not (unit_root / "target/coverage-units/demo.lcov").exists()


def test_a_failing_llvm_profdata_show_is_reported(unit_root, tmp_path):
    env = _doubled_report_tools(unit_root, tmp_path)
    double = Path(env["LLVM_PROFDATA"])
    double.write_text(
        double.read_text().replace(
            'show) printf "Binary IDs:\\nabc\\n";;', "show) exit 3;;"
        )
    )
    done = _unit(unit_root, env, "demo", "--", "nextest")
    assert done.returncode == 1 and "could not list the binaries" in done.stderr


def test_a_failing_llvm_cov_export_is_reported(unit_root, tmp_path):
    env = _doubled_report_tools(unit_root, tmp_path)
    Path(env["LLVM_COV"]).write_text("#!/usr/bin/env bash\nexit 4\n")
    done = _unit(unit_root, env, "demo", "--", "nextest")
    assert done.returncode == 1 and "could not export" in done.stderr


GOOD_RECORD = "SF:x.rs\n{}\nDA:1,1\nend_of_record\n"


@pytest.mark.parametrize(
    ("body", "record"),
    [
        (GOOD_RECORD.format("LF:garbage"), "LF:garbage"),
        (GOOD_RECORD.format("LH:"), "LH:"),
        (GOOD_RECORD.format("FNF:1x"), "FNF:1x"),
        (GOOD_RECORD.format("FNH:-1"), "FNH:-1"),
        (GOOD_RECORD.format("BRF:garbage"), "BRF:garbage"),
        (GOOD_RECORD.format("BRH:garbage"), "BRH:garbage"),
        (GOOD_RECORD.format("FN:garbage"), "FN:garbage"),
        (GOOD_RECORD.format("FN:12,"), "FN:12,"),
        (GOOD_RECORD.format("FNDA:garbage"), "FNDA:garbage"),
        (GOOD_RECORD.format("FNDA:1,"), "FNDA:1,"),
        (GOOD_RECORD.format("BRDA:garbage"), "BRDA:garbage"),
        (GOOD_RECORD.format("BRDA:1,0,0,x"), "BRDA:1,0,0,x"),
        (GOOD_RECORD.format("BRDA:1,0,0"), "BRDA:1,0,0"),
        (GOOD_RECORD.format("TN:inside"), "TN:inside"),
        ("SF:a.rs\nDA:1,1\nSF:b.rs\nDA:1,1\nend_of_record\n", "SF:b.rs"),
        ("LF:1\nSF:x.rs\nDA:1,1\nend_of_record\n", "LF:1"),
        ("SF:x.rs\nDA:1,1\nend_of_record\nFNDA:1,f\n", "FNDA:1,f"),
    ],
)
def test_coverage_merge_names_the_unit_file_and_the_offending_record(
    tmp_path, body, record
):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.lcov").write_text(body)
    done = _merge(tmp_path, "--fail-under-lines", "0", "--dir", "d", "--unit", "a")
    assert done.returncode == 2, done.stdout
    assert "a.lcov:" in done.stderr and record in done.stderr


def test_coverage_merge_accepts_every_supported_record_form(tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.lcov").write_text(
        "TN:\nTN:a test\nSF:x.rs\nFN:3,_RNvCs_1f\nFN:3,9,other\nFNDA:0,_RNvCs_1f\nFNF:2\nFNH:1\n"
        "BRDA:3,0,0,-\nBRDA:3,0,1,4\nBRF:2\nBRH:1\nDA:3,1\nDA:4,0,checksum\nLF:2\nLH:1\n"
        "end_of_record\n"
    )
    done = _merge(tmp_path, "--fail-under-lines", "50", "--dir", "d", "--unit", "a")
    assert done.returncode == 0, done.stderr
    assert "lines covered: 1\nlines total: 2\n" in done.stdout


def _crate(directory: str, package: str, tags: list[str], test: dict) -> dict[str, str]:
    """A workspace member with one ignored test, whose project declares ``tags``."""
    return {
        f"{directory}/Cargo.toml": (
            f'[package]\nname = "{package}"\nversion = "0.1.0"\nedition = "2021"\n'
        ),
        f"{directory}/src/lib.rs": "pub fn value() -> u8 { 2 }\n",
        f"{directory}/tests/live.rs": "#[test]\n#[ignore]\nfn calls_out() {}\n",
        f"{directory}/project.json": json.dumps(
            {
                "name": package,
                "root": directory,
                "tags": tags,
                "targets": {"test": test},
            }
        ),
    }


# Neither declares `cache: false`, and the uncovered one's own inputs and outputs are ones
# the shared test cache's rewrite would replace and filter, so any rewrite shows.
LIVE_TEST = {"command": "cargo test --locked -p demo-live -- --ignored"}
UNCOVERED_TEST = {
    "command": "cargo nextest run --locked -p demo-quiet",
    "inputs": ["default"],
    "outputs": ["{workspaceRoot}/target/quiet"],
}


def tiered_files(lib_tier: str = "unit") -> dict[str, str]:
    """A workspace with an ordinary crate, a live suite and an ignored-only suite."""
    files = {
        **workspace_files(GOOD_COMPILE),
        ".cargo/config.toml": '[build]\ntarget-dir = "target"\n[profile.dev]\ndebug = 1\n',
        **_crate("crates/live", "demo-live", ["tier:live"], LIVE_TEST),
        **_crate("crates/quiet", "demo-quiet", ["tier:uncovered"], UNCOVERED_TEST),
    }
    lib = json.loads(files["crates/lib/project.json"])
    files["crates/lib/project.json"] = json.dumps({**lib, "tags": [f"tier:{lib_tier}"]})
    return files


@pytest.mark.parametrize("lib_tier", ["unit", "integration", "e2e"])
def test_only_report_producing_projects_become_units_the_merge_depends_on(
    tmp_path, lib_tier
):
    files = tiered_files(lib_tier)
    repo = compose(tmp_path / "repo", "rust", "linux", files=files)
    lib = json.loads((repo / "crates/lib/project.json").read_text())["targets"]
    assert lib["test"]["command"].startswith("bash scripts/coverage-unit.sh demo-lib")
    for directory in ("live", "quiet"):
        relative = f"crates/{directory}/project.json"
        assert json.loads((repo / relative).read_text()) == json.loads(files[relative])
    root = json.loads((repo / "project.json").read_text())
    merge = root["targets"]["coverage"]
    assert merge["command"].endswith("--unit demo-lib")
    assert merge["dependsOn"] == [{"projects": ["demo-lib"], "target": "test"}]
    assert root["implicitDependencies"] == ["demo-lib"]
    assert "ERROR" not in findings(repo)


def _second_tier(project: dict) -> None:
    project["tags"] = ["tier:live", "tier:unit"]


def _repeated_tier(project: dict) -> None:
    project["tags"] = ["tier:uncovered", "tier:uncovered"]


def _unknown_tier(project: dict) -> None:
    project["tags"] = ["tier:nightly"]


def _untagged_selecting(selector: str):
    def change(project: dict) -> None:
        del project["tags"]
        project["targets"]["test"]["command"] += f" {selector}"

    return change


def _tags_not_a_list(project: dict) -> None:
    project["tags"] = "tier:uncovered"


def _tag_not_a_string(project: dict) -> None:
    project["tags"] = ["tier:uncovered", 7]


def _targets_not_an_object(project: dict) -> None:
    project["targets"] = ["test"]


def _test_not_an_object(project: dict) -> None:
    project["targets"]["test"] = "cargo nextest run -p demo-quiet"


def _command_not_a_string(project: dict) -> None:
    project["targets"]["test"]["command"] = ["cargo", "nextest", "run"]


def _unreported_over_a_unit(tier: str):
    def change(project: dict) -> None:
        project["targets"]["test"]["command"] = (
            "bash scripts/coverage-unit.sh demo-quiet -- nextest --locked -p demo-quiet"
        )
        project["tags"] = [f"tier:{tier}"]

    return change


@pytest.mark.parametrize(
    ("change", "complaint", "fix"),
    [
        (_second_tier, "in tiers live, unit", "tag it with exactly one of tier:unit"),
        (_repeated_tier, "in tiers uncovered, uncovered", "tag it with exactly one"),
        (_unknown_tier, "in tier 'nightly'", "tag it with exactly one of tier:unit"),
        *(
            (_untagged_selecting(selector), "runs ignored tests", 'tag it "tier:live"')
            for selector in (
                "-- --ignored",
                "-- --include-ignored",
                "--run-ignored all",
            )
        ),
        *(
            (
                _unreported_over_a_unit(tier),
                "still a coverage unit",
                "give the test target",
            )
            for tier in ("live", "uncovered")
        ),
        (_tags_not_a_list, "`tags` is not a list of strings", "make `tags` a list"),
        (_tag_not_a_string, "`tags` is not a list of strings", "make `tags` a list"),
        (_targets_not_an_object, "`targets` is not a JSON object", "make `targets`"),
        (_test_not_an_object, "`test` target is not a JSON", "make `targets.test`"),
        (_command_not_a_string, "command is not a string", "make `targets.test.c"),
    ],
    ids=[
        "two-tiers",
        "repeated-tier",
        "unknown-tier",
        "untagged-ignored",
        "untagged-include-ignored",
        "untagged-run-ignored",
        "live-over-a-unit",
        "uncovered-over-a-unit",
        "tags-not-a-list",
        "tag-not-a-string",
        "targets-not-an-object",
        "test-not-an-object",
        "command-not-a-string",
    ],
)
def test_a_project_whose_participation_is_ambiguous_is_refused_before_any_write(
    tmp_path, change, complaint, fix
):
    files = tiered_files()
    quiet = json.loads(files["crates/quiet/project.json"])
    change(quiet)
    files["crates/quiet/project.json"] = json.dumps(quiet)
    with pytest.raises(AssertionError) as refused:
        compose(tmp_path / "repo", "rust", "linux", files=files)
    message = str(refused.value)
    assert "crates/quiet/project.json" in message and "demo-quiet" in message
    assert complaint in message, message
    assert f"fix: {fix}" in message and "then re-run --ci-cd." in message
    assert "Traceback" not in message
    repo = tmp_path / "repo"
    assert not (repo / "scripts/coverage-unit.sh").exists()
    lib = repo / "crates/lib/project.json"
    assert json.loads(lib.read_text()) == json.loads(files["crates/lib/project.json"])


def test_a_workspace_with_no_report_producing_project_gets_no_merge(tmp_path):
    files = tiered_files()
    lib = json.loads(files["crates/lib/project.json"])
    files["crates/lib/project.json"] = json.dumps({**lib, "tags": ["tier:live"]})
    repo = compose(tmp_path / "repo", "rust", "linux", files=files)
    for directory in ("lib", "live", "quiet"):
        relative = f"crates/{directory}/project.json"
        assert json.loads((repo / relative).read_text()) == json.loads(files[relative])
    root_path = repo / "project.json"
    root = json.loads(root_path.read_text()) if root_path.is_file() else {}
    assert "coverage" not in root.get("targets", {})
    assert not set(root.get("implicitDependencies", [])) & {"demo-lib", "demo-live"}


def test_rust_reference_names_every_tier_the_composer_reads():
    composer = (CI.parents[1] / "scripts" / "compose_repo_plan.py").read_text()
    enum = re.search(
        r"class CoverageTier\(StrEnum\):(.*?)\n    @property", composer, re.S
    )
    assert enum, "the composer declares no CoverageTier"
    tiers = re.findall(r'^    [A-Z0-9_]+ = "([a-z0-9-]+)"$', enum.group(1), re.M)
    assert tiers, "the composer declares no tier"
    reference = (CI.parents[1] / "references/languages/rust.md").read_text()
    for tier in tiers:
        assert f"`tier:{tier}`" in reference, tier
