"""
Der veröffentlichte wowsims-Server: laden, prüfen, starten, fragen.

* **Feste Fassung, feste Prüfsumme.** `WOWSIMS_VERSION` und die SHA-256
  je Archiv stehen hier im Code (aus `checksums.txt` des Releases). Eine
  `checksums.txt` vom selben Server mitzuladen bewiese nur, dass nichts
  unterwegs kaputtging - nicht, dass es das Archiv ist, gegen das die
  Vorlagen (resources/wowsims) erzeugt wurden. Ein neuer wowsims-Stand
  kommt deshalb nur mit einem Update der Companion, zusammen mit neuen
  Vorlagen.
* **Nur 127.0.0.1, nur solange gerechnet wird.** `-launch=false` (kein
  Browser), `-nvc` (keine Versionsprüfung im Netz). Den Endpunkt
  `/update` des Servers ruft die Companion nie auf.
* **Protobuf, nicht JSON.** Der Server versteht nur Protobuf
  (sim/web/main.go); die Klassen liegen in core/sim/pb (erzeugt).
"""

from __future__ import annotations

import os
import platform
import socket
import stat
import subprocess
import time
import uuid
import zipfile
from pathlib import Path

import httpx

from core.paths import Paths


WOWSIMS_VERSION = "v1.0.74"

RELEASE_URL = "https://github.com/wowsims/forever/releases/download/{version}/{asset}"

# sha256 aus checksums.txt des Releases v1.0.74
CHECKSUMS = {
    "wowsimforever_darwin_amd64.zip": "6d35ce0ea40a549b96edaa4fcdcf7e7ec4950c5c2c779f4bdfce29c7c804172b",
    "wowsimforever_darwin_arm64.zip": "9f25192f77cb8cc4b696dd529e1dba718ea097964ed61b4e86da360fafb7e9bf",
    "wowsimforever_linux_amd64.zip": "8c6345800f04e91e84faf850903fa41fa16a224397021fd961a463831fe5eeeb",
    "wowsimforever_linux_arm64.zip": "144ab7b8592526a88b04450f939e0247782da77638a2e503ef61b8d18abedd58",
    "wowsimforever_windows_amd64.zip": "27509639173aa6e917019ecc6763173180e5781b20dc08002cc5aa53cd8acee3",
    "wowsimforever_windows_arm64.zip": "66be456dcf35061c93ca2616e5cbce125a07dac7e15238bbc8bd8734a99963b5",
}


class SimError(Exception):
    """Ein Fehler, den die Seite dem Spieler so zeigen kann."""


def asset_name(system: str | None = None, machine: str | None = None) -> str | None:
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    os_name = {"linux": "linux", "windows": "windows", "darwin": "darwin"}.get(system)
    arch = {"x86_64": "amd64", "amd64": "amd64", "arm64": "arm64", "aarch64": "arm64"}.get(machine)
    if not (os_name and arch):
        return None
    name = f"wowsimforever_{os_name}_{arch}.zip"
    return name if name in CHECKSUMS else None


def supported() -> bool:
    return asset_name() is not None


def install_dir() -> Path:
    return Paths.base() / "wowsims" / WOWSIMS_VERSION


def binary_path() -> Path:
    name = "wowsimforever.exe" if platform.system() == "Windows" else "wowsimforever"
    return install_dir() / name


def installed() -> bool:
    return binary_path().is_file()


def install(progress=None) -> Path:
    """Lädt das Archiv, prüft die Summe, entpackt nur das Programm."""

    asset = asset_name()
    if asset is None:
        raise SimError(f"wowsims gibt es für {platform.system()} {platform.machine()} nicht.")
    target = binary_path()
    if target.is_file():
        return target

    from core.downloader import ChecksumError, Downloader

    folder = install_dir()
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / asset
    if progress:
        progress(f"Lade wowsims {WOWSIMS_VERSION} …")
    try:
        Downloader().download(RELEASE_URL.format(version=WOWSIMS_VERSION, asset=asset), archive, CHECKSUMS[asset])
    except ChecksumError as exc:
        raise SimError(f"Prüfsumme von wowsims stimmt nicht - nicht verwendet. ({exc})") from exc
    except httpx.HTTPError as exc:
        raise SimError(f"wowsims ließ sich nicht laden: {exc}") from exc

    try:
        with zipfile.ZipFile(archive) as zf:
            member = next((m for m in zf.namelist() if Path(m).name == target.name and not m.endswith("/")), None)
            if member is None:
                raise SimError("Im Archiv von wowsims fehlt das Programm.")
            temporary = target.with_suffix(".part")
            with zf.open(member) as src, open(temporary, "wb") as dst:
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    dst.write(chunk)
            os.replace(temporary, target)
    finally:
        archive.unlink(missing_ok=True)

    if platform.system() != "Windows":
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return target


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """Ein laufender Server für die Dauer eines Sims (`with Server() as s:`)."""

    def __init__(self, binary: Path | None = None, port: int | None = None):
        self.binary = Path(binary or binary_path())
        self.port = port or _free_port()
        self.process = None
        self.base = f"http://127.0.0.1:{self.port}"
        self.client = httpx.Client(timeout=60, trust_env=False)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()

    def start(self, timeout: float = 20.0):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if platform.system() == "Windows" else 0
        self.process = subprocess.Popen(
            [str(self.binary), f"-host=127.0.0.1:{self.port}", "-launch=false", "-nvc"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=flags, cwd=str(self.binary.parent),
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise SimError(f"wowsims hat sich sofort beendet (Code {self.process.returncode}).")
            try:
                r = self.client.get(self.base + "/version", timeout=1.0)
                if r.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        self.stop()
        raise SimError("wowsims antwortet nicht.")

    def stop(self):
        try:
            self.client.close()
        except Exception:
            pass
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None

    # --------------------------------------------------

    def get_json(self, path: str) -> dict:
        r = self.client.get(self.base + path)
        if r.status_code != 200:
            raise SimError(f"wowsims: {path} antwortet mit {r.status_code}.")
        return r.json()

    def post(self, path: str, message, answer):
        r = self.client.post(self.base + path, content=message.SerializeToString(),
                             headers={"Content-Type": "application/x-protobuf"})
        if r.status_code != 200:
            raise SimError(f"wowsims: {path} antwortet mit {r.status_code}.")
        answer.ParseFromString(r.content)
        return answer

    def stat_weights(self, request, on_progress=None, cancelled=None, poll: float = 0.5):
        """Rechnet über die asynchrone Schnittstelle; gibt StatWeightsResult zurück."""

        return self._run_async("/statWeightsAsync", "final_weight_result", request, on_progress, cancelled, poll)

    def compute_stats(self, request):
        """Werte des Charakters (1.0.15, Charakteransicht); gibt ComputeStatsResult zurück."""

        from core.sim.pb import api_pb2

        result = self.post("/computeStats", request, api_pb2.ComputeStatsResult())
        if (result.error_result or "").strip():
            raise SimError("wowsims meldet: " + result.error_result.strip().splitlines()[0])
        return result

    def raid_sim(self, request, on_progress=None, cancelled=None, poll: float = 0.5):
        """Einfacher Sim (1.0.14: Durchschnittswerte im Verlauf); gibt RaidSimResult zurück."""

        return self._run_async("/raidSimAsync", "final_raid_result", request, on_progress, cancelled, poll)

    def bulk_sim(self, request, on_progress=None, cancelled=None, poll: float = 0.5):
        """Bulk-Sim (Phase 4): Kandidaten gegen die Grundausrüstung; gibt BulkSimResult zurück."""

        return self._run_async("/bulkSimAsync", "final_bulk_sim_result", request, on_progress, cancelled, poll)

    def _run_async(self, path, final, request, on_progress, cancelled, poll):
        from core.sim.pb import api_pb2

        request_id = uuid.uuid4().hex
        started = self.post(f"{path}?requestId={request_id}", request, api_pb2.AsyncAPIResult())
        while True:
            time.sleep(poll)
            if cancelled and cancelled():
                try:
                    self.post("/abortById", api_pb2.AbortRequest(request_id=request_id), api_pb2.AbortResponse())
                except Exception:
                    pass
                raise SimError("Abgebrochen.")
            progress = self.post("/asyncProgress", started, api_pb2.ProgressMetrics())
            if progress.HasField(final):
                result = getattr(progress, final)
                if result.HasField("error") and (result.error.message or "").strip():
                    first = result.error.message.strip().splitlines()[0]
                    raise SimError(f"wowsims meldet: {first}")
                return result
            if on_progress:
                if progress.total_sims:
                    on_progress(progress.completed_sims, progress.total_sims)
                elif progress.total_iterations:
                    on_progress(progress.completed_iterations, progress.total_iterations)
