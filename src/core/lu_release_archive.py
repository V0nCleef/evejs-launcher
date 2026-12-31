"""Public numbered LU releases. Never authenticate against an Authors repository."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import re
import threading
from . import public_lu_release as feed


@dataclass(frozen=True)
class LUReleaseAsset:
    name: str
    version: str
    commit: str
    url: str
    size: int
    digest: str

    def check_offer(self):
        feed.require(self.name == f"LU-{self.version}.tar.zst" and
                     re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", self.version) and
                     re.fullmatch("[a-f0-9]{40}", self.commit) and
                     self.url == feed.WEB + "/releases/download/v" + self.version + "/" + self.name
                     and type(self.size) is int and 0 < self.size <= feed.MAX and
                     re.fullmatch("sha256:[a-f0-9]{64}", self.digest))

    def check_contents(self, candidate, receipt):
        self.check_offer()
        if (not receipt.package_sha256_verified or receipt.package_name != self.name
                or "sha256:" + receipt.archive_sha256 != self.digest
                or candidate.lu != self.version or not candidate.commit
                or not candidate.commit.startswith(self.commit)):
            raise ValueError("This archive does not match the Living Universe version offered on GitHub. "
                             "Check for updates again. Your installed world was kept.")

    def is_newer_than(self, version, commit):
        if commit and commit.startswith(self.commit):
            return False
        # Asset names have no bundle. Leave mixed-format comparison to
        # manual archive review, where both stamps are available.
        if version and version.count(".") != self.version.count("."):
            return False
        return not version or tuple(map(int, self.version.split("."))) > tuple(map(int, version.split(".")))


def latest_lu_offer(progress, *, for_update=False):
    progress("Checking the latest public Living Universe release…")
    r = feed.update_target() if for_update else feed.latest()
    return LUReleaseAsset(r.name, r.version, r.commit, r.url, r.size, "sha256:"+r.digest)


def download_lu_release(directory, *, progress, offer=None, accept_offer=None, transfer=None):
    current = latest_lu_offer(progress)
    feed.require(offer is None or offer == current, "A new release appeared. Check again before installing.")
    current.check_offer()
    if accept_offer is not None and not accept_offer(current):
        return None
    archive = directory / current.name
    release = feed.Release(current.version, current.name, current.commit, current.digest[7:], current.size, current.url)
    feed.download(release, archive, progress, threading.Event(), transfer=transfer)
    archive.with_name(archive.name+".sha256").write_text(release.digest+"  "+current.name+"\n",encoding="ascii")
    return archive
