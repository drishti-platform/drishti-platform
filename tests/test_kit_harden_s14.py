# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The release kit hardened: the publisher retries, resumes a half-done publication (a draft index release, missing assets), verifies every
asset by size and SHA-256, writes the Known limitations block on every run and never erases one, and ends with one summary; the drill preflight
names a missing pinned wheel in a FAIL row instead of a traceback. GitHub is a fake here: nothing leaves the machine."""
import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "drill"))
import preflight  # noqa: E402
import publish_release as pr  # noqa: E402
from test_release_one_place import world  # noqa: E402,F401  (the fake platform.yaml with releases r2 and r1)

ORG = "drishti-platform"
KL = "## Known limitations\n\n- The first answer can take longer on a loaded machine.\n"


class FakeGitHub:
    """GitHub in memory: tags, the index releases (drafts too) with assets, and failures to inject per command kind."""

    def __init__(self, digests: bool = True):
        self.tags = {("drishti-platform", "r2")}
        self.releases = [{"id": 1, "tag_name": "r1", "draft": False, "name": "Drishti Platform r1", "body": "# Old page", "assets": []}]
        self.fail: dict[str, int] = {}          # kind -> how many of the next commands of that kind fail
        self.land_then_fail: set[str] = set()   # kinds whose next command does its work, then answers rc 1 (a lost answer)
        self.cut_upload: set[str] = set()       # asset names whose upload breaks half way: the asset stays in state "starter"
        self.digests = digests
        self.commands: list[list[str]] = []
        self.sleeps: list[float] = []
        self.next_id = 10

    # the reads (gh api GET)
    def get(self, path: str):
        parts = path.split("/")
        if "/git/ref/tags/" in path:
            return {"ref": path} if (parts[2], parts[-1]) in self.tags else None
        if path.endswith("/commits/main"):
            return {"sha": "a" * 40}
        if path == f"repos/{ORG}/drishti-platform/releases?per_page=100":
            return [dict(r, assets=[dict(a) for a in r["assets"]]) for r in self.releases]
        if "/releases/tags/" in path:
            if parts[2] != "drishti-platform":
                return None
            return next((dict(r) for r in self.releases if r["tag_name"] == parts[-1] and not r["draft"]), None)
        return None

    def sleep(self, s):
        self.sleeps.append(s)

    def profile(self, cfg, release, work, say=print):
        """The organisation page step (publish_profile.py has its own tests with a stand-in origin): recorded, green unless profile_fails."""
        self.profiles = getattr(self, "profiles", []) + [release]
        return not getattr(self, "profile_fails", False)

    def _rel(self, tag):
        mine = [r for r in self.releases if r["tag_name"] == tag]
        return sorted(mine, key=lambda r: (not r["draft"], r["id"]))[-1] if mine else None

    def run(self, argv):
        pr.refuse_unsafe(argv)
        self.commands.append(argv)
        kind = argv[2] if argv[:2] == ["gh", "release"] else "tag"
        if self.fail.get(kind):
            self.fail[kind] -= 1
            return 1
        opt = lambda name: argv[argv.index(name) + 1] if name in argv else None
        if kind == "tag":
            self.tags.add((argv[4].split("/")[2], opt("-f").split("refs/tags/")[1]))
        elif kind == "create":
            assert "--draft" in argv and "--latest" not in argv
            self.releases.append({"id": self.next_id, "tag_name": argv[3], "draft": True, "name": opt("--title"), "body": Path(opt("--notes-file")).read_text(), "assets": []})
            self.next_id += 1
        elif kind == "edit":
            r = self._rel(argv[3])
            if opt("--notes-file"):
                r["body"] = Path(opt("--notes-file")).read_text()
            if opt("--title"):
                r["name"] = opt("--title")
            if "--draft=false" in argv:
                r["draft"] = False
        elif kind == "upload":
            r, f = self._rel(argv[3]), Path(argv[-1])
            if any(a["name"] == f.name for a in r["assets"]):
                return 1                                                     # GitHub: already_exists
            data = f.read_bytes()
            a = {"name": f.name, "size": len(data), "state": "uploaded"}
            if self.digests:
                a["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
            if f.name in self.cut_upload:
                self.cut_upload.discard(f.name)
                r["assets"].append({**a, "state": "starter", "size": 0})
                return 1
            r["assets"].append(a)
        if kind in self.land_then_fail:
            self.land_then_fail.discard(kind)
            return 1
        return 0

    def index(self, tag="r2"):
        return [r for r in self.releases if r["tag_name"] == tag]


@pytest.fixture
def kit(world, tmp_path, monkeypatch):
    cfg, _ = world
    gh = FakeGitHub()
    monkeypatch.setattr(pr, "gh_get", gh.get)
    monkeypatch.setattr(pr.page, "remote_docs", lambda items: {})
    monkeypatch.setattr(pr.pl, "load", lambda: cfg)
    real_run = subprocess.run
    def run(argv, *a, **k):
        if argv[:2] == [sys.executable, "check_release.py"]:
            return subprocess.CompletedProcess(argv, 0)
        if argv and argv[0] == "gh":
            pytest.fail("a real gh command: " + " ".join(argv))
        return real_run(argv, *a, **k)
    monkeypatch.setattr(pr.subprocess, "run", run)
    rel = tmp_path / "release-r2"
    assets = rel / "work" / "bundles"
    assets.mkdir(parents=True)
    with zipfile.ZipFile(assets / "drishti-everything-r2-source.zip", "w") as z:
        z.writestr("RELEASE.yaml", "release: r2\n")
        z.writestr("r-core/a.txt", "a" * 1000)
    (assets / "r-app-1.0.0-source.zip").write_bytes(b"app" * 100)
    (rel / "known-limitations.md").write_text(KL, encoding="utf-8")
    return cfg, gh, assets, rel / "work" / "publish"


def publish(cfg, gh, assets, work, known="auto"):
    """One --execute run, as main() does it, with the fake GitHub and no waiting."""
    kl = pr.known_limitations_file("r2", None, work, assets) if known == "auto" else known
    lines: list[str] = []
    rc = pr.execute(pr.plan(cfg, "r2", assets, kl), cfg, "r2", assets, work, gh=gh, say=lines.append)
    return rc, "\n".join(lines)


def test_a_first_publication_creates_a_draft_uploads_verifies_then_publishes(kit):
    cfg, gh, assets, work = kit
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0, out
    [rel] = gh.index()
    assert not rel["draft"] and rel["body"].rstrip().endswith(KL.rstrip()) and rel["body"].startswith("# Drishti Platform r2")
    assert sorted(a["name"] for a in rel["assets"]) == ["RELEASE.yaml", "SHA256SUMS.txt", "drishti-everything-r2-source.zip", "r-app-1.0.0-source.zip"]
    assert rel["assets"][-1]["name"] == "SHA256SUMS.txt"                     # the sums last
    kinds = [c[2] for c in gh.commands if c[:2] == ["gh", "release"]]
    assert kinds.index("create") < kinds.index("upload") and [c for c in gh.commands if "--draft=false" in c][0][-1] == "--latest"
    assert gh.releases[0]["body"].startswith("Superseded by [r2]")             # the previous page, after the publication
    assert "RESULT: r2 published, every asset verified" in out and "4 expected: 0 already there, 4 uploaded, 0 missing, 0 wrong" in out
    assert "Known limitations from" in out and "check_release: OK" in out and not gh.sleeps


def test_a_failed_upload_leaves_a_draft_and_a_rerun_uploads_only_what_is_missing(kit):
    cfg, gh, assets, work = kit
    gh.fail["upload"] = 99                                                    # the network goes away after the create (the S13 case)
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 1 and "INCOMPLETE" in out and "MISSING drishti-everything-r2-source.zip" in out
    [rel] = gh.index()
    assert rel["draft"] and KL.strip() in rel["body"]                         # never visible half-done; the block is there whatever the rc
    assert gh.sleeps[:3] == list(pr.DELAYS) and "draft, not published" in out
    assert "previous release page: not written" in out and gh.releases[0]["body"] == "# Old page"
    gh.fail.clear()
    gh.releases[1]["assets"].append({"name": "RELEASE.yaml", "size": len(b"release: r2\n"), "state": "uploaded",
                                     "digest": "sha256:" + hashlib.sha256(b"release: r2\n").hexdigest()})       # one made it before the cut
    gh.commands.clear()
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0, out
    assert [c[2] for c in gh.commands if c[:2] == ["gh", "release"]].count("create") == 0 and len(gh.index()) == 1
    assert sorted(Path(c[-1]).name for c in gh.commands if c[2] == "upload") == ["SHA256SUMS.txt", "drishti-everything-r2-source.zip", "r-app-1.0.0-source.zip"]
    assert "1 already there, 3 uploaded, 0 missing" in out and not gh.index()[0]["draft"] and KL.strip() in gh.index()[0]["body"]


def test_writes_are_retried_with_back_off_and_a_write_that_landed_is_not_repeated(kit):
    cfg, gh, assets, work = kit
    gh.fail["create"] = 2
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0 and gh.sleeps == [10, 30] and "attempt 2 failed" in out
    gh2 = FakeGitHub()
    gh2.land_then_fail = {"create", "upload"}                                # the answer is lost, the work is done
    rc, out = publish(cfg, gh2, assets, work)
    assert rc == 0, out
    assert len(gh2.index()) == 1 and sum(c[2] == "create" for c in gh2.commands if c[0] == "gh" and c[1] == "release") == 1
    assert "found done on GitHub" in out


def test_a_create_that_never_works_is_named_and_nothing_else_runs(kit):
    cfg, gh, assets, work = kit
    gh.fail["create"] = 99
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 1 and "create failed after 4 attempts" in out and "4 missing" in out and not gh.index()
    assert not any(c[2] == "upload" for c in gh.commands if c[:2] == ["gh", "release"])


def test_a_rerun_never_erases_a_known_limitations_block(kit):
    cfg, gh, assets, work = kit
    assert publish(cfg, gh, assets, work)[0] == 0
    hand = "## Known limitations\n\n- Added by hand on the page.\n"
    rel = gh.index()[0]
    rel["body"] = rel["body"].split("## Known limitations")[0] + hand
    rc, out = publish(cfg, gh, assets, work, known=None)                      # no file: the page's block is kept
    assert rc == 0 and hand.strip() in gh.index()[0]["body"] and "kept from the page" in out
    assert "4 already there, 0 uploaded" in out
    rc, out = publish(cfg, gh, assets, work)                                  # the file wins
    assert rc == 0 and KL.strip() in gh.index()[0]["body"] and "Added by hand" not in gh.index()[0]["body"]
    assert gh.index()[0]["body"].count("## Known limitations") == 1


def test_compose_body_keeps_the_superseded_line_and_adds_a_heading_to_a_bare_file():
    body, src = pr.compose_body("# Page\n\n## Checksums\nx\n", "- one\n", "Superseded by [r3](u)\n\n# Page\n")
    assert src == "file" and body.startswith("Superseded by [r3](u)\n\n# Page") and body.rstrip().endswith("## Known limitations\n\n- one")
    body, src = pr.compose_body("# Page\n", None, "# Page\n\n## Known limitations\n- a\n\n## Later\nz\n")
    assert src == "kept from the page" and "## Known limitations\n- a" in body and "## Later" not in body
    assert pr.compose_body("# Page\n", None, None) == ("# Page\n", "none")


def test_a_wrong_or_broken_asset_is_named_never_replaced(kit):
    cfg, gh, assets, work = kit
    gh.cut_upload = {"r-app-1.0.0-source.zip"}
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 1 and "WRONG r-app-1.0.0-source.zip: a broken upload on the page (state starter)" in out and gh.index()[0]["draft"]
    gh2 = FakeGitHub()
    gh2.releases.append({"id": 5, "tag_name": "r2", "draft": False, "name": "x", "body": "", "assets": [
        {"name": "drishti-everything-r2-source.zip", "size": 1, "state": "uploaded"},
        {"name": "r-app-1.0.0-source.zip", "size": 300, "state": "uploaded", "digest": "sha256:" + "0" * 64}]})
    rc, out = publish(cfg, gh2, assets, work)
    assert rc == 1 and "WRONG drishti-everything-r2-source.zip: size 1 on the page" in out and "WRONG r-app-1.0.0-source.zip: SHA-256 on the page differs" in out
    assert not any(c[2] == "upload" and Path(c[-1]).name.endswith("source.zip") for c in gh2.commands if c[:2] == ["gh", "release"])
    assert not any(f in " ".join(c) for c in gh.commands + gh2.commands for f in pr.FORBIDDEN)


def test_without_a_digest_from_github_the_size_is_checked_and_the_summary_says_so(kit):
    cfg, _, assets, work = kit
    gh = FakeGitHub(digests=False)
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0 and "SHA-256 not reported by GitHub" in out


def test_other_drafts_of_the_tag_are_named_and_left(kit):
    cfg, gh, assets, work = kit
    gh.releases += [{"id": 3, "tag_name": "r2", "draft": True, "name": "x", "body": "", "assets": []},
                    {"id": 4, "tag_name": "r2", "draft": True, "name": "x", "body": "", "assets": []}]
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0 and "other drafts of r2 on GitHub (left as they are): ids 3" in out
    assert [r["draft"] for r in gh.index()] == [True, False]                  # the newest draft was used and published


def test_the_known_limitations_file_is_found_in_the_release_folder(tmp_path):
    rel = tmp_path / "release-s9"
    (rel / "work" / "x" / "publish").mkdir(parents=True)
    assert pr.known_limitations_file("s9", None, rel / "work" / "x" / "publish") is None
    (rel / "known-limitations.md").write_text(KL)
    assert pr.known_limitations_file("s9", None, None, rel / "work" / "x" / "publish") == rel / "known-limitations.md"
    assert pr.known_limitations_file("s8", None, rel / "work") is None        # another release's folder is not used
    with pytest.raises(pr.pl.PlatformError):
        pr.known_limitations_file("s9", tmp_path / "nope.md")


def test_a_dry_run_names_the_known_limitations_source_and_the_draft(kit, capsys):
    cfg, gh, assets, work = kit
    assert pr.main(["--release", "r2", "--assets", str(assets), "--work", str(work)]) == 0
    out = capsys.readouterr().out
    assert "create as a draft" in out and "Known limitations from" in out and "--draft=false --latest" in out and not gh.commands


# ---- the drill preflight: a missing pinned wheel is a FAIL row, never a traceback

def test_the_console_row_names_a_missing_pinned_wheel(tmp_path, monkeypatch):
    fw = tmp_path / "drishti"
    (fw / "lib" / "wheels").mkdir(parents=True)
    (fw / "drishti-console").mkdir()
    (fw / "lib" / "api-wheel.pin").write_text("version=1.1.0\nsha256=00\n")
    (fw / "lib" / "lake-wheel.pin").write_text("version=0.1.0\nsha256=00\n")
    monkeypatch.setattr(preflight.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="/x/drishti_sdk/__init__.py\n\nnone\n", stderr=""))
    name, ok, why = preflight.console_row({"DRISHTI_PYTHON": sys.executable}, tmp_path)
    assert not ok and "drishti_client-1.1.0-py3-none-any.whl is missing" in why


def test_a_check_that_breaks_is_one_fail_row_and_the_others_still_run(monkeypatch, capsys):
    monkeypatch.setattr(preflight, "load_env", lambda release, environ=None: ({"DRILL_ROOT": "/nowhere", "DRILL_SITE_ENV": "site.env"}, ""))
    def boom(*a):
        raise FileNotFoundError("lib/wheels/drishti_client-1.1.0-py3-none-any.whl")
    for f in ("env_rows", "python_rows", "installed_rows", "version_rows", "m2_rows", "machine_rows"):
        monkeypatch.setattr(preflight, f, lambda *a, n=f: [(n, True, "fine")])
    monkeypatch.setattr(preflight, "console_row", boom)
    assert preflight.main(["--release", "t"]) == 1
    out = capsys.readouterr().out
    assert "FAIL our packages in a console process: not judged: FileNotFoundError" in out and "OK   machine_rows" in out and "Traceback" not in out
    assert "1 line(s) to settle first" in out


def test_release_publish_hands_the_known_limitations_file_to_the_publisher_whatever_the_rc(tmp_path, monkeypatch):
    from release import settings, steps
    s = settings.Settings(sources=str(tmp_path), work=str(tmp_path / "release-s9" / "work"), java_home="/j")
    (tmp_path / "release-s9").mkdir()
    (tmp_path / "release-s9" / "known-limitations.md").write_text(KL)
    seen = {}
    monkeypatch.setattr(steps, "last_green", lambda *a: True)
    monkeypatch.setattr(steps, "run_plan", lambda *a, **k: ([], []))
    monkeypatch.setattr(steps, "docs_problems", lambda *a, **k: [])
    def script(*a):
        seen["extra"] = a[-1]
        a[-2].parent.mkdir(parents=True, exist_ok=True)
        a[-2].write_text("STOP: failed: publish_release.py\n")
        return 1
    monkeypatch.setattr(steps, "release_script", script)
    shas = tmp_path / "shas.txt"
    shas.write_text("x\n")
    assert steps.publish(s, str(shas), None, "s9", list(steps.GATES), None, say=lambda *_: None) == 1
    assert seen["extra"] == {"KNOWN_LIMITATIONS": str(tmp_path / "release-s9" / "known-limitations.md")}
    with pytest.raises(settings.ReleaseError):
        steps.publish(s, str(shas), None, "s9", list(steps.GATES), str(tmp_path / "nope.md"), say=lambda *_: None)
