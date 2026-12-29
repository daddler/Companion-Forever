"""
Der Wettlauf um die macOS-Fassung (scripts/mac_build.py), gegen ein
nachgestelltes GitHub mit eigener Uhr.

Was hier steht, ist in der CI wirklich passiert: kein Rechner frei,
ein Rechner, der beim Installieren hängen bleibt, GitHub ohne Antwort.
"""

import importlib.util
from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parent.parent

_spec = importlib.util.spec_from_file_location(
    "mac_build",
    ROOT / "scripts" / "mac_build.py",
)

mac_build = importlib.util.module_from_spec(_spec)
sys.modules["mac_build"] = mac_build
_spec.loader.exec_module(mac_build)


ARM = "macos-latest"
INTEL = "macos-15-intel"
INTEL_NEW = "macos-26-intel"

NO_RUNNER = (900, "cancelled", False)
BROKEN = (120, "failure", True)
GOOD = (240, "success", True)
LOST = "lost"
NEVER = (10 ** 9, "success", True)


class FakeGitHub:
    """
    `plan[rechner]` ist, was die Versuche dort nacheinander tun:
    (Dauer, Ergebnis, hatte einen Rechner). Der letzte wiederholt sich.
    """

    def __init__(self, plan):

        self.now = 0.0
        self.plan = plan
        self.started = []
        self.cancelled = []
        self.downloaded = []
        self.silent_until = 0.0
        self._runs = {}

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def start(self, sha, runner, key):

        if self.now < self.silent_until:
            raise mac_build.GitHubError("502")

        steps = self.plan[runner]
        number = sum(1 for r in self.started if r == runner)
        step = steps[min(number, len(steps) - 1)]

        self.started.append(runner)

        if step != LOST:
            self._runs[key] = (len(self.started), runner, self.now, step)

    def runs(self):

        if self.now < self.silent_until:
            raise mac_build.GitHubError("502")

        result = {}

        for key, (run_id, _, start, step) in self._runs.items():

            done = self.now - start >= step[0]

            result[key] = {
                "id": run_id,
                "status": "completed" if done else "queued",
                "conclusion": step[1] if done else None,
                "html_url": f"https://example.invalid/{run_id}",
            }

        return result

    def _entry(self, run_id):
        return next(e for e in self._runs.values() if e[0] == run_id)

    def had_runner(self, run_id):
        return self._entry(run_id)[3][2]

    def download(self, run_id, folder):
        self.downloaded.append(self._entry(run_id)[1])

    def cancel(self, run_id):
        self.cancelled.append(self._entry(run_id)[1])


def _race(plan):

    github = FakeGitHub(plan)

    race = mac_build.Race(
        github, "abc", "ziel", "macOS 1.1",
        clock=github.clock, sleep=github.sleep,
    )

    return github, race


def test_an_intel_mac_delivers_when_apple_silicon_is_scarce():
    """
    Der Fall von v1.9.0: 15 Minuten warten, dann nichts.
    """

    github, race = _race({
        ARM: [NO_RUNNER], INTEL: [GOOD], INTEL_NEW: [NEVER],
    })

    assert race.run() is True
    assert github.downloaded == [INTEL]
    assert github.now < 300
    assert sorted(github.cancelled) == [INTEL_NEW, ARM]


def test_without_any_runner_it_keeps_trying():

    github, race = _race({
        ARM: [NO_RUNNER, NO_RUNNER, NO_RUNNER, GOOD],
        INTEL: [NO_RUNNER],
        INTEL_NEW: [NO_RUNNER],
    })

    assert race.run() is True
    assert github.downloaded == [ARM]
    assert github.started.count(ARM) == 4


def test_a_broken_build_ends_instead_of_repeating_for_hours():

    github, race = _race({
        ARM: [BROKEN], INTEL: [BROKEN], INTEL_NEW: [BROKEN],
    })

    assert race.run() is False
    assert len(github.started) == 3 * mac_build.MAX_FAILURES
    assert github.now < 900
    assert github.downloaded == []


def test_one_broken_kind_of_runner_does_not_stop_the_others():

    github, race = _race({
        ARM: [NO_RUNNER, GOOD], INTEL: [BROKEN], INTEL_NEW: [BROKEN],
    })

    assert race.run() is True
    assert github.downloaded == [ARM]


def test_a_start_that_github_never_lists_is_repeated():

    github, race = _race({
        ARM: [LOST, GOOD], INTEL: [NO_RUNNER], INTEL_NEW: [NO_RUNNER],
    })

    assert race.run() is True
    assert github.downloaded == [ARM]


def test_github_not_answering_is_not_a_failed_build():

    github, race = _race({
        ARM: [GOOD], INTEL: [NEVER], INTEL_NEW: [NEVER],
    })

    github.silent_until = 1200

    assert race.run() is True


def test_it_gives_up_before_github_stops_the_job():

    github, race = _race({
        ARM: [NO_RUNNER], INTEL: [NO_RUNNER], INTEL_NEW: [NO_RUNNER],
    })

    assert race.run() is False
    assert github.now < 6 * 3600


#
# --------------------------------------------------
# Die Abläufe selbst
# --------------------------------------------------
#


def _workflow(name):

    return (
        ROOT / ".github" / "workflows" / name
    ).read_text(encoding="utf-8")


def _release_job():

    text = _workflow("build.yml")

    return text[text.index("\n  release:\n"):]


@pytest.mark.parametrize("job", ["linux", "windows", "macos"])
def test_the_release_waits_for_every_system(job):

    needs = _release_job().split("runs-on:")[0]

    assert f"- {job}\n" in needs


@pytest.mark.parametrize("name", [
    "WeintCompanion-Setup.exe",
    "WeintCompanion-x86_64.AppImage",
    "WeintCompanion-macOS.dmg",
])
def test_a_missing_file_stops_the_release(name):

    job = _release_job()

    assert "fail_on_unmatched_files: true" in job
    assert f"/{name}\n" in job
    assert f"/{name}.sha256" in job


def test_the_run_title_is_the_key_the_script_looks_for():

    text = _workflow(mac_build.WORKFLOW)

    assert 'run-name: "${{ inputs.kennung }}"' in text
    assert f"name: {mac_build.ARTIFACT}\n" in text
    assert "scripts/check_macos_app.sh" in text


def test_a_trial_run_publishes_nothing():

    head = _release_job().split("steps:")[0]

    assert "if: ${{ github.event.inputs.probe != 'true' }}" in head
