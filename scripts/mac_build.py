"""
Besorgt die macOS-Fassung für ein Release.

GitHub hat nicht immer einen macOS-Rechner frei. Ein Auftrag wartet
dann 15 Minuten und wird abgebrochen, ohne dass ein Schritt lief - so
geschehen bei fast jedem zweiten Release zwischen v1.6.0 und v1.9.0.
Und ein Release erscheint nur mit allen drei Systemen.

Deshalb hängt der Bau nicht mehr an einer Sorte Rechner. Dieses Skript
läuft in build.yml auf einem gewöhnlichen Linux-Rechner und

- startet `.github/workflows/macos.yml` auf allen Sorten aus RUNNERS
  zugleich (ein Intel-Mac baut dieselbe Fassung für Apple Silicon,
  siehe scripts/macos_arm64_packages.sh),
- nimmt die erste fertige, geprüfte Fassung und bricht den Rest ab,
- startet neu, wer keinen Rechner bekommen hat.

Ein Bau, der wirklich scheitert, wird je Sorte nur MAX_FAILURES-mal
versucht: ein Fehler im Code käme jedes Mal wieder.

    python3 scripts/mac_build.py <commit> <zielordner>
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import subprocess
import sys
import time


WORKFLOW = "macos.yml"
ARTIFACT = "WeintCompanion-macOS"

#
# Zwei getrennte Bestände bei GitHub: Apple Silicon und Intel. Knapp war
# bisher immer nur der erste.
#

RUNNERS = (
    "macos-latest",
    "macos-15-intel",
    "macos-26-intel",
)

MAX_FAILURES = 2

POLL_SECONDS = 20

#
# So lange darf ein angestoßener Lauf brauchen, bis GitHub ihn auflistet.
#

APPEAR_SECONDS = 180

#
# Ein Auftrag darf bei GitHub höchstens sechs Stunden laufen.
#

GIVE_UP_SECONDS = 5 * 3600 + 1800


class GitHubError(Exception):
    pass


class GitHub:
    """
    Die vier Dinge, die das Skript von GitHub braucht.
    """

    def __init__(self):

        self.repo = os.environ["GITHUB_REPOSITORY"]
        self.ref = os.environ["GITHUB_REF_NAME"]

    def _gh(self, *args: str) -> str:

        result = subprocess.run(
            ["gh", *args],
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            raise GitHubError(result.stderr.strip() or "gh ohne Antwort")

        return result.stdout

    def start(self, sha: str, runner: str, key: str):

        self._gh(
            "workflow", "run", WORKFLOW,
            "--repo", self.repo,
            "--ref", self.ref,
            "-f", f"sha={sha}",
            "-f", f"rechner={runner}",
            "-f", f"kennung={key}",
        )

    def runs(self) -> dict[str, dict]:
        """
        Die jüngsten Läufe, nach ihrer Kennung (dem Titel).
        """

        data = json.loads(self._gh(
            "api",
            f"repos/{self.repo}/actions/workflows/{WORKFLOW}/runs"
            "?per_page=100",
        ))

        return {run["display_title"]: run for run in data["workflow_runs"]}

    def had_runner(self, run_id: int) -> bool:

        data = json.loads(self._gh(
            "api", f"repos/{self.repo}/actions/runs/{run_id}/jobs",
        ))

        return any(job.get("runner_name") for job in data["jobs"])

    def download(self, run_id: int, folder: str):

        self._gh(
            "run", "download", str(run_id),
            "--repo", self.repo,
            "--name", ARTIFACT,
            "--dir", folder,
        )

    def cancel(self, run_id: int):

        self._gh(
            "api", "-X", "POST",
            f"repos/{self.repo}/actions/runs/{run_id}/cancel",
        )


@dataclass
class Lane:
    """
    Eine Sorte Rechner und ihr gerade laufender Versuch.
    """

    runner: str
    key: str = ""
    started: float = 0.0
    run_id: int | None = None
    number: int = 0
    failures: int = 0

    @property
    def given_up(self) -> bool:
        return self.failures >= MAX_FAILURES


class Race:

    def __init__(
        self,
        github,
        sha: str,
        folder: str,
        prefix: str,
        clock=time.monotonic,
        sleep=time.sleep,
    ):

        self.github = github
        self.sha = sha
        self.folder = folder
        self.prefix = prefix
        self.clock = clock
        self.sleep = sleep
        self.lanes = [Lane(runner) for runner in RUNNERS]

    # --------------------------------------------------

    def run(self) -> bool:

        deadline = self.clock() + GIVE_UP_SECONDS

        while self.clock() < deadline:

            for lane in self.lanes:

                if not lane.key and not lane.given_up:
                    self._start(lane)

            if all(lane.given_up for lane in self.lanes):
                print("FEHLER: Der Bau scheitert auf jeder Sorte Rechner.")
                return False

            self.sleep(POLL_SECONDS)

            try:
                runs = self.github.runs()
            except GitHubError as error:
                print(f"GitHub antwortet gerade nicht: {error}")
                continue

            for lane in self.lanes:

                if lane.key and self._check(lane, runs.get(lane.key)):
                    self._cancel_others(lane)
                    return True

        print("FEHLER: In fünfeinhalb Stunden war kein macOS-Rechner frei.")

        for lane in self.lanes:
            self._cancel(lane)

        return False

    # --------------------------------------------------

    def _start(self, lane: Lane):

        lane.number += 1

        key = f"{self.prefix} {lane.runner} {lane.number}"

        try:
            self.github.start(self.sha, lane.runner, key)
        except GitHubError as error:
            print(f"{lane.runner}: ließ sich nicht starten: {error}")
            return

        lane.key = key
        lane.started = self.clock()
        lane.run_id = None

        print(f"{lane.runner}: Versuch {lane.number} gestartet.", flush=True)

    def _check(self, lane: Lane, run: dict | None) -> bool:
        """
        Ob dieser Versuch die fertige Fassung geliefert hat.
        """

        if run is None:

            if self.clock() - lane.started > APPEAR_SECONDS:
                print(f"{lane.runner}: GitHub hat den Start verschluckt.")
                lane.key = ""

            return False

        lane.run_id = run["id"]

        if run["status"] != "completed":
            return False

        try:

            if run["conclusion"] == "success":
                self.github.download(lane.run_id, self.folder)
                print(f"{lane.runner}: fertig. {run['html_url']}")
                return True

            had_runner = self.github.had_runner(lane.run_id)

        except GitHubError as error:

            #
            # Der Lauf ist fertig, nur die Antwort fehlt: nächste Runde.
            #

            print(f"{lane.runner}: {error}")
            return False

        if had_runner:
            lane.failures += 1
            print(f"{lane.runner}: gescheitert. {run['html_url']}")
        else:
            print(f"{lane.runner}: kein Rechner frei.")

        lane.key = ""
        lane.run_id = None

        return False

    def _cancel_others(self, winner: Lane):

        for lane in self.lanes:

            if lane is not winner:
                self._cancel(lane)

    def _cancel(self, lane: Lane):

        if not lane.key or lane.run_id is None:
            return

        try:
            self.github.cancel(lane.run_id)
        except GitHubError:
            pass


def main(argv: list[str]) -> int:

    if len(argv) != 2:
        print(__doc__)
        return 2

    prefix = "macOS {}.{}".format(
        os.environ["GITHUB_RUN_ID"],
        os.environ.get("GITHUB_RUN_ATTEMPT", "1"),
    )

    return 0 if Race(GitHub(), argv[0], argv[1], prefix).run() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
