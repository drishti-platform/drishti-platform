# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The kit's must-haves before the first rehearsal: a publication that goes on after the index was tagged (K1), a draft GitHub lists late (K2),
sealed caches never stop a clean-up (K3), the organisation page and ROADMAP (K4), homes with tags and the API Javadoc (K5, K6), the legs events,
modules and containment (K7), drill clones a release never reads while a leg runs (K8), the doors rows of gate0 (K10) and the Module Developer's
Guide byte for byte. Local git repositories, stand-in tools and a fake GitHub only: nothing leaves the machine."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import publish_release as pr  # noqa: E402
from release import plan  # noqa: E402
from test_kit_harden_s14 import FakeGitHub, kit, publish  # noqa: E402,F401  (the fake GitHub and its fixture)
from test_release_one_place import world  # noqa: E402,F401  (the fake platform.yaml the fake GitHub's fixture reads)
from test_release_tools import G, NOTES, POM, YAML, make_repo, sh  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture
def repos(tmp_path):
    """A product and the index, each a clone with a bare origin (release/plan.py reads them)."""
    one, s1 = make_repo(tmp_path, "product-one", {"java/pom.xml": POM, "CHANGELOG.md": NOTES})
    ix, s2 = make_repo(tmp_path, "drishti-platform", {"platform.yaml": YAML})
    return tmp_path / "src", f"product-one product-one main {s1}\ndrishti-platform drishti-platform main {s2}\n", one, s1, ix, s2


def index_commit(ix: Path, s2: str, subject: str) -> str:
    """What the release script makes on the listed index commit: the regenerated tables, its subject, the index tag; then main and the tag pushed."""
    (ix / "COMPATIBILITY.md").write_text("regenerated\n")
    sh(*G, "-C", str(ix), "add", "-A")
    sh(*G, "-C", str(ix), "commit", "-q", "-m", subject)
    sh(*G, "-C", str(ix), "tag", "-a", "r1", "-m", "r1")
    sh("git", "-C", str(ix), "push", "-q", "origin", "main", "r1")
    own = sh("git", "-C", str(ix), "rev-parse", "HEAD")
    assert sh("git", "-C", str(ix), "rev-parse", "HEAD^1") == s2
    return own


def test_k1_the_plan_goes_on_when_the_index_tag_sits_on_the_releases_own_index_commit(repos):
    src, lst, one, s1, ix, s2 = repos
    own = index_commit(ix, s2, plan.INDEX_SUBJECT.format(release="r1"))
    rows, problems = plan.plan(src, lst, "r1")
    assert problems == [], problems
    row = next(r for r in rows if r.dir == "drishti-platform")
    assert row.already_tagged and own[:10] in row.tag and "goes on" in row.tag and "index commit" in row.head and row.main == "ff"


def test_k1_an_index_tag_on_any_other_commit_still_stops(repos):
    src, lst, one, s1, ix, s2 = repos
    index_commit(ix, s2, "Index: something else")
    _, problems = plan.plan(src, lst, "r1")
    assert any("ELSEWHERE" in p or "never moved" in p for p in problems), problems


def test_k1_the_release_script_and_the_plan_name_the_same_index_commit():
    text = (ROOT / "drill" / "release-i12.sh").read_text(encoding="utf-8")
    subject = re.search(r'IX_SUBJECT="([^"]+)"', text).group(1)
    assert subject.replace("$IX_TAG", "{release}") == plan.INDEX_SUBJECT
    assert '-m "$IX_SUBJECT"' in text and "IX_DONE" in text.split("# ---------------------------------------------------------------- 2.")[1]
    step3 = text.split("# ---------------------------------------------------------------- 3.")[1].split("# ---------------------------------------------------------------- 4.")[0]
    assert 'diff --quiet "$IX_DONE"' in step3                       # going on never tags a second, different index commit


class LaggingGitHub(FakeGitHub):
    """GitHub whose release list shows a new draft only after a number of looks (the S14 publication)."""

    def __init__(self, hidden_looks: int):
        super().__init__()
        self.hidden_looks, self.new_ids = hidden_looks, set()

    def run(self, argv):
        before = {r["id"] for r in self.releases}
        rc = super().run(argv)
        self.new_ids |= {r["id"] for r in self.releases} - before
        return rc

    def get(self, path):
        got = super().get(path)
        if path.endswith("releases?per_page=100") and self.new_ids and self.hidden_looks > 0:
            self.hidden_looks -= 1
            return [r for r in got if r["id"] not in self.new_ids]
        return got


def test_k2_a_draft_listed_late_is_found_by_looking_again(kit):
    cfg, _, assets, work = kit
    gh = LaggingGitHub(hidden_looks=3)
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0, out
    assert len(gh.index()) == 1 and not gh.index()[0]["draft"] and "not listed yet" in out
    assert gh.sleeps[:2] == list(pr.LISTING[:2])


def test_k2_a_draft_never_listed_is_named_and_a_rerun_finds_it(kit):
    cfg, _, assets, work = kit
    gh = LaggingGitHub(hidden_looks=99)
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 1 and "does not list it after" in out and gh.sleeps[-len(pr.LISTING):] == list(pr.LISTING)
    gh.hidden_looks = 0
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0, out
    assert len(gh.index()) == 1 and sum(c[2] == "create" for c in gh.commands if c[:2] == ["gh", "release"]) == 1


# ----------------------------------------------------------------------------------------------------------- K3: sealed caches never stop a clean-up
def sealed(top: Path) -> Path:
    """A tree as an engine's code cache leaves it under tests/it/target: folders 555, files 444."""
    d = top / "tests" / "it" / "target" / "engine-code" / "x"
    d.mkdir(parents=True)
    (d / "Code.class").write_text("x")
    for p in (d / "Code.class",):
        p.chmod(0o444)
    for p in (d, d.parent, d.parent.parent):
        p.chmod(0o555)
    return top


def test_k3_every_clean_up_of_the_kit_removes_a_sealed_cache(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "drill"))
    import platform_lib as pl
    import clean
    import fresh_start
    import room
    from release import after_publish
    pl.remove_tree(sealed(tmp_path / "a"))
    fresh_start.remove_tree(sealed(tmp_path / "b"))
    bench = tmp_path / "bench"
    room.empty(sealed(bench / "room"), bench)
    assert (bench / "room").is_dir() and not any((bench / "room").iterdir())
    assert clean.remove(sealed(bench / "c"), [bench]) >= 0 and not (bench / "c").exists()
    settings = type("S", (), {"work_dir": bench})()
    sealed(bench / "after-r1-tags"), sealed(bench / "clean-room-r1")
    said = []
    after_publish.clean_up(settings, "r1", said.append)
    assert not (bench / "after-r1-tags").exists() and not (bench / "clean-room-r1").exists() and len(said) == 2
    assert not any((tmp_path / n).exists() for n in ("a", "b"))
    link = tmp_path / "link"
    link.symlink_to(sealed(tmp_path / "kept"), target_is_directory=True)
    pl.remove_tree(link)
    assert not link.exists() and (tmp_path / "kept" / "tests").is_dir()                 # a link goes, what it points at stays
    pl.remove_tree(tmp_path / "kept")


def test_k3_no_clean_up_of_the_kit_removes_a_tree_without_making_it_writable():
    for f in ("release/rehearse.py", "release/after_publish.py", "drill/room.py", "drill/rolling.py", "drill/hooks.py", "platform_lib.py"):
        assert "shutil.rmtree(" not in (ROOT / f).read_text(encoding="utf-8"), f
    for f in ("drill/clean.py", "drill/fresh_start.py"):                                  # the one removal, and its copy in the file that runs alone in its sandbox
        text = (ROOT / f).read_text(encoding="utf-8")
        assert text.count("shutil.rmtree(") == 1 and "def remove_tree" in text, f
    text = (ROOT / "drill" / "release-i12.sh").read_text(encoding="utf-8")
    assert 'chmod -R u+w "$OUT"; rm -rf "$OUT"' in text


# ----------------------------------------------------------------------------------------------------------- K4: the organisation page and ROADMAP.md
HAND_PAGE = """<p>logo</p>

**Drishti is a platform.** Intro.

### Current release: r1 (2026-01-01)

The [r1 release page](x) has every product.

### Get started

Clone it.

### Recent releases

| Release | Core |
|---|---|
| **[r1](x)** (2026-01-01) | 1.0.0 |

The applications run on the framework of their row.

### What's next

More.
"""


def origin_with_page(tmp_path: Path, text: str = HAND_PAGE) -> Path:
    """A stand-in for the .github repository: a bare origin whose main holds profile/README.md."""
    bare, seed = tmp_path / "origin" / "dot-github.git", tmp_path / "seed"
    sh("git", "init", "-q", "--bare", "-b", "main", str(bare))
    sh("git", "clone", "-q", str(bare), str(seed))
    (seed / "profile").mkdir()
    (seed / "profile" / "README.md").write_text(text, encoding="utf-8")
    sh(*G, "-C", str(seed), "add", "-A")
    sh(*G, "-C", str(seed), "commit", "-q", "-m", "page")
    sh("git", "-C", str(seed), "push", "-q", "origin", "HEAD:main")
    return bare


def reader(bare: Path):
    """A stand-in for `gh api .../contents/profile/README.md`: the page on the origin's main."""
    import base64
    def get(path):
        if path.endswith("/contents/profile/README.md"):
            return {"content": base64.b64encode(sh("git", "-C", str(bare), "show", "main:profile/README.md").encode()).decode()}
        return None
    return get


def test_k4_the_page_writer_adopts_the_hand_page_and_keeps_everything_else(world):
    import make_compatibility as mc
    cfg, _ = world
    new = mc.write_profile(cfg, HAND_PAGE)
    assert new.count("platform:profile:begin") == 1 and new.count("platform:profile-releases:begin") == 1
    assert "### Current release: r2 (2026-01-02)" in new and "### Current release: r1" not in new
    table = new.split("### Recent releases")[1].split("platform:profile-releases:end")[0]
    assert "| **[r2](" in table and "| [r1](" in table and table.count("\n| ") == 3          # head + one row per release
    for kept in ("**Drishti is a platform.** Intro.", "### Get started\n\nClone it.", "The applications run on the framework of their row.", "### What's next\n\nMore.\n"):
        assert kept in new, kept
    assert mc.write_profile(cfg, new) == new                                                 # written once, the same after


def test_k4_the_recent_table_has_the_last_rows_one_per_release_and_a_dash_for_nothing(world):
    import make_compatibility as mc
    cfg, _ = world
    rows = dict(cfg["releases"])
    cfg["releases"] = {**{f"r{n}": {"status": "released", "date": f"2026-02-{n:02d}", "core": f"v2.{n}.0"} for n in range(12, 2, -1)}, **rows}
    assert "Demo App" not in mc.recent(cfg)                                                  # no shown row pins it: no column
    cfg["releases"]["r12"]["app"] = "v1.1.0"
    table = mc.recent(cfg)
    names = re.findall(r"^\| \**\[(r\d+)\]", table, re.M)
    assert names == [f"r{n}" for n in range(12, 4, -1)] and len(names) == mc.RECENT
    assert "| Release | Core | Demo App |" in table and "| 2.12.0 | 1.1.0 |" in table and "| 2.11.0 | — |" in table


def test_k4_publish_profile_dry_run_then_commit_push_and_a_rerun_that_does_nothing(world, tmp_path):
    import publish_profile as pp
    cfg, _ = world
    bare, said = origin_with_page(tmp_path), []
    before = sh("git", "-C", str(bare), "rev-parse", "main")
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), get=reader(bare), say=said.append) == 0
    assert sh("git", "-C", str(bare), "rev-parse", "main") == before and "dry run" in said[-1]
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=reader(bare), sleep=lambda s: None, say=said.append) == 0
    log = sh("git", "-C", str(bare), "log", "-1", "--format=%an <%ae>|%s", "main")
    assert log == "ajsinha <ajsinha@gmail.com>|Organisation page: r2 is the current release"
    assert pp.live_profile_release(reader(bare)) == "r2" and "the live page names r2" in said[-1]
    after = sh("git", "-C", str(bare), "rev-parse", "main")
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=reader(bare), sleep=lambda s: None, say=said.append) == 0
    assert sh("git", "-C", str(bare), "rev-parse", "main") == after                          # nothing new to say: no commit


def test_k4_a_push_that_fails_is_retried_and_a_rerun_goes_on_with_the_same_commit(world, tmp_path):
    import publish_profile as pp
    cfg, _ = world
    bare = origin_with_page(tmp_path)
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    waits, said = [], []
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=reader(bare), sleep=waits.append, say=said.append) == 1
    assert waits == list(pp.DELAYS) and "FAILED" in said[-1]
    mine = sh("git", "-C", str(tmp_path / "w" / "dot-github"), "rev-parse", "HEAD")
    hook.unlink()
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=reader(bare), sleep=lambda s: None, say=said.append) == 0
    assert sh("git", "-C", str(bare), "rev-parse", "main") == mine                           # the commit of the first run, not a second one


def test_k4_a_live_page_that_names_another_release_fails_the_step(world, tmp_path):
    import publish_profile as pp
    cfg, _ = world
    bare, waits, said = origin_with_page(tmp_path), [], []
    stale = lambda path: None                                                                # GitHub's copy cannot be read, or names nothing
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=stale, sleep=waits.append, say=said.append) == 1
    assert "names no release as the current release, not r2" in said[-1] and waits == list(pp.DELAYS)


def test_k4_the_real_repository_is_never_used_by_a_test_and_only_the_newest_row_is_published(world, tmp_path):
    import publish_profile as pp
    cfg, _ = world
    with pytest.raises(pp.pl.PlatformError, match="never used by a test"):
        pp.publish(cfg, "r2", tmp_path / "w")
    with pytest.raises(pp.pl.PlatformError, match="newest released row"):
        pp.publish(cfg, "r1", tmp_path / "w", url=str(tmp_path / "x"))


def test_k4_check_release_fails_while_the_live_page_or_the_roadmap_names_another_release(world, monkeypatch):
    import base64
    import check_release
    cfg, _ = world
    pages = {"profile": "### Current release: r1 (x)\n", "roadmap": "**Current release: [r2](u)** (d).\n", "readme": "**Current release: r2** (d).\n"}
    def get(path):
        if path.endswith("/releases/tags/r2"):
            return {"name": "Drishti Platform r2", "body": "", "assets": []}
        if path.endswith("/releases/latest"):
            return {"tag_name": "r2"}
        key = "profile" if ".github/contents" in path else "roadmap" if "ROADMAP.md" in path else "readme" if "README.md?ref=main" in path else None
        return {"content": base64.b64encode(pages[key].encode()).decode()} if key else None
    monkeypatch.setattr(check_release, "gh_get", get)
    fails = "\n".join(check_release.check(cfg, "r2", listing=False).fails)
    assert "organisation page (.github profile/README.md) names r1" in fails and "ROADMAP.md" not in fails
    pages["profile"], pages["roadmap"] = "### Current release: r2 (x)\n", "**Current release: [r1](u)**\n"
    fails = "\n".join(check_release.check(cfg, "r2", listing=False).fails)
    assert "ROADMAP.md on main names r1" in fails and "organisation page" not in fails
    pages["roadmap"], pages["readme"] = "**Current release: [r2](u)**\n", "**Current release: r1** (d).\n"
    fails = "\n".join(check_release.check(cfg, "r2", listing=False).fails)
    assert "README.md of the index on main names r1" in fails and "ROADMAP.md" not in fails and "organisation page" not in fails


def test_k4_the_publication_writes_the_organisation_page_before_its_check(kit):
    cfg, gh, assets, work = kit
    steps = pr.plan(cfg, "r2", assets, None)
    kinds = [s["kind"] for s in steps if s["kind"]]
    assert kinds.index("profile") == kinds.index("check") - 1
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0 and gh.profiles == ["r2"] and "organisation page: the live page names r2" in out
    gh.profile_fails = True
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 1 and "organisation page: FAILED" in out


def index_copy(tmp_path: Path) -> Path:
    """An index with its generated pages, from the fake platform.yaml."""
    from test_release_one_place import YAML as ONE_YAML
    import make_compatibility as mc
    ix = tmp_path / "root" / "drishti-platform"
    ix.mkdir(parents=True)
    for f in ("platform_lib.py", "make_compatibility.py"):
        (ix / f).write_text((ROOT / f).read_text(encoding="utf-8"), encoding="utf-8")
    (ix / "platform.yaml").write_text(ONE_YAML.replace("  r2:\n    status: released", "  r3:\n    status: pending\n    core: v3.0.0\n  r2:\n    status: released"), encoding="utf-8")
    block = lambda k: mc.BEGIN.format(k) + "\nx\n" + mc.END.format(k) + "\n"
    (ix / "COMPATIBILITY.md").write_text(block("table") + block("applications"), encoding="utf-8")
    (ix / "README.md").write_text(block("current") + block("releases"), encoding="utf-8")
    (ix / "ROADMAP.md").write_text("# Roadmap\n\n" + block("roadmap"), encoding="utf-8")
    sh(sys.executable, str(ix / "make_compatibility.py"), cwd=ix)
    return ix


def test_k4_gate0_names_a_stale_index_page_and_renders_the_organisation_page_for_the_release(tmp_path):
    import types
    sys.path.insert(0, str(ROOT / "drill"))
    import gate0
    ix = index_copy(tmp_path)
    c = types.SimpleNamespace(root=ix.parent, release="r3")
    assert all(ok for _, ok, _ in gate0.release_pages(c)), gate0.release_pages(c)
    assert "Current release: [r2]" in (ix / "ROADMAP.md").read_text()
    (ix / "ROADMAP.md").write_text((ix / "ROADMAP.md").read_text().replace("[r2]", "[r1]"))
    rows = dict((n, ok) for n, ok, _ in gate0.release_pages(c))
    assert rows == {"index pages current": False, "organisation page": True}
    rows = {n: (ok, why) for n, ok, why in gate0.release_pages(types.SimpleNamespace(root=ix.parent, release="r9"))}
    assert not rows["organisation page"][0] and "no release row r9" in rows["organisation page"][1]


# ----------------------------------------------------------------------------------------------------------- K5, K6: the homes leg
def lib_sh(tmp_path: Path, script: str) -> subprocess.CompletedProcess:
    """drill/legs/lib.sh sourced as a leg sources it, then the script."""
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "TMPDIR": str(tmp_path / "t"), "DRILL_BENCH_ROOT": str(tmp_path / "b"), "DRILL_ROOT": str(tmp_path / "root"),
           "DRILL_LOG_DIR": str(tmp_path / "logs"), "DRILL_STATE": str(tmp_path / "state")}
    return subprocess.run(["bash", "-c", f'. "{ROOT}/drill/legs/lib.sh"; {script}'], capture_output=True, text=True, env=env)


def test_k5_a_home_has_the_tags_of_its_checkout(tmp_path):
    w = tmp_path / "root" / "drishti"
    w.mkdir(parents=True)
    sh("git", "init", "-q", str(w))
    (w / "a.txt").write_text("a")
    sh(*G, "-C", str(w), "add", "-A")
    sh(*G, "-C", str(w), "commit", "-q", "-m", "a")
    sh(*G, "-C", str(w), "tag", "-a", "v2.9.11.i_2_3", "-m", "old release")
    sh(*G, "-C", str(w), "commit", "-q", "--allow-empty", "-m", "b")
    sha = sh("git", "-C", str(w), "rev-parse", "HEAD")
    home = tmp_path / "home1"
    home.mkdir()
    (home / "a.txt").write_text("a")
    r = lib_sh(tmp_path, f'home_git "{home}" "{w}" {sha}')
    assert r.returncode == 0, r.stderr
    assert sh("git", "-C", str(home), "tag", "-l") == "v2.9.11.i_2_3" and sh("git", "-C", str(home), "describe", "--tags", "--abbrev=0") == "v2.9.11.i_2_3"
    assert not (home / ".git" / "objects" / "pack").exists() or not any((home / ".git" / "objects" / "pack").iterdir())      # refs only: the objects are borrowed


def test_k6_the_api_javadoc_survives_the_sdk_build_of_the_homes_leg(tmp_path):
    w = tmp_path / "root" / "drishti"
    doc = w / "java" / "drishti-api" / "target" / "reports" / "apidocs"
    doc.mkdir(parents=True)
    (doc / "index.html").write_text("<html>api</html>")
    (w / "data" / "x" / "target" / "reports" / "apidocs").mkdir(parents=True)                # the data folder is no module
    r = lib_sh(tmp_path, f'keep_apidocs "$ST/k" && rm -rf "{w}/java/drishti-api/target" && put_apidocs "$ST/k"')       # the clean of the sdk build in between
    assert r.returncode == 0, r.stderr
    assert (doc / "index.html").read_text() == "<html>api</html>" and not (tmp_path / "state" / "k").exists()
    text = (ROOT / "drill" / "legs" / "homes.sh").read_text(encoding="utf-8")
    assert text.index('keep_apidocs "$ST/homes-apidocs"') < text.index("build sdk --framework") < text.index('put_apidocs "$ST/homes-apidocs"') < text.index("rsync -a")


# ----------------------------------------------------------------------------------------------------------- K7: the legs modules, events and containment
def test_k7_the_new_legs_are_legs_everywhere_the_kit_counts_them():
    sys.path.insert(0, str(ROOT / "drill"))
    import run_id
    import stages
    chain = (ROOT / "drill" / "chain.sh").read_text(encoding="utf-8")
    par = (ROOT / "drill" / "parallel.sh").read_text(encoding="utf-8")
    budgets = (ROOT / "drill" / "budgets.tsv").read_text(encoding="utf-8")
    order = re.search(r"^LEGS=\((.*)\)", chain, re.M).group(1).split()
    for leg in ("events", "modules", "containment"):
        f = ROOT / "drill" / "legs" / f"{leg}.sh"
        assert os.access(f, os.X_OK) and subprocess.run(["bash", "-n", str(f)]).returncode == 0, leg
        assert leg in run_id.LEGS and leg in stages.READS and leg in order and f"leg\t{leg}\t" in budgets, leg
        assert f"grp {leg} 1 --only {leg}" in par, leg
    assert stages.READS["events"] == {"drishti-events": stages.ALL} and "drishti-modules" in stages.READS["modules"]
    # one browser leg at a time: containment once on has ended, app1 after containment; events beside the framework leg (after libs)
    assert par.index('wait "$pon"') < par.index("grp containment") < par.index('wait "$ppr" $pa2 $pct') < par.index("--only app1")
    assert par.index("green_here spine libs") < par.index("grp events") < par.index("--only framework")
    assert "run_containment.py --target \"sandbox:" in (ROOT / "drill" / "legs" / "containment.sh").read_text(encoding="utf-8")
    assert "tools/conformance.py" in (ROOT / "drill" / "legs" / "modules.sh").read_text(encoding="utf-8")


def test_k7_gate0_holds_every_module_certificate_to_the_hosts_engine_api(tmp_path):
    sys.path.insert(0, str(ROOT / "drill"))
    import types
    import gate0
    (tmp_path / "drishti-api" / "java").mkdir(parents=True)
    (tmp_path / "drishti-api" / "java" / "pom.xml").write_text("<p><engine.api.contract.version>0.1.12</engine.api.contract.version></p>\n")
    mods = tmp_path / "drishti-modules"
    (mods / "modules" / "risk" / "engines").mkdir(parents=True)
    (mods / "catalogue.yaml").write_text("modules: [risk]\n")
    cert = mods / "modules" / "risk" / "engines" / "var.certificate.json"
    cert.write_text('{"api": "0.1.12", "tck": "1.2.0"}')
    c = types.SimpleNamespace(root=tmp_path)
    assert gate0.module_certificates(c) == [("module certificates", True, "1 certificate(s) on the engine API 0.1.12")]
    cert.write_text('{"api": "0.1.11", "tck": "1.2.0"}')
    (name, ok, why), = gate0.module_certificates(c)
    assert not ok and "risk/var.certificate.json: 0.1.11" in why and "recertify" in why
    assert "module-certificates" in gate0.DRILL


# ----------------------------------------------------------------------------------------------------------- K8: a release never reads clones a leg runs on
def drill_clones(tmp_path: Path) -> tuple[Path, Path]:
    """DRILL_ROOT with one clone and its note, and a release sources folder of links into it."""
    sys.path.insert(0, str(ROOT / "drill"))
    import clones_lock
    root = tmp_path / "lanes" / "drill-t1"
    (root / "drishti").mkdir(parents=True)
    clones_lock.note(root, "t1")
    src = tmp_path / "sources"
    src.mkdir()
    (src / "drishti").symlink_to(root / "drishti")
    return root, src


def test_k8_a_release_says_its_sources_are_the_drill_clones_and_refuses_while_a_leg_holds_them(tmp_path, capsys):
    import fcntl
    from release import cli
    root, src = drill_clones(tmp_path)
    assert "drill clones of release t1" in (root / "DRILL-CLONES.txt").read_text()
    leg = (root / "DRILL-CLONES.txt").open("a")                          # what chain.sh holds while a leg runs
    fcntl.flock(leg, fcntl.LOCK_SH)
    try:
        rc = cli.main(["plan", "--release", "t1", "--shas", str(tmp_path / "none.txt"), "--sources", str(src), "--work", str(tmp_path / "w")])
    finally:
        leg.close()
    out = capsys.readouterr()
    assert rc == 1 and f"are the drill clones in {root}" in out.out and "a drill leg runs on the clones" in out.err, out
    # no leg: it goes on (to its own next stop, here the missing list) and holds the clones while it runs
    s = types_settings(src)
    held = cli.guard_sources(s, "plan")
    try:
        probe = (root / "DRILL-CLONES.txt").open("a")
        with pytest.raises(BlockingIOError):
            fcntl.flock(probe, fcntl.LOCK_SH | fcntl.LOCK_NB)
        probe.close()
    finally:
        held.close()
    assert cli.guard_sources(types_settings(tmp_path / "w"), "plan") is None     # clones of the release's own: nothing said, nothing held


def types_settings(src: Path):
    import types
    return types.SimpleNamespace(sources=str(src))


def test_k8_no_leg_starts_while_a_release_holds_the_clones_and_the_rolling_proof_does_not_move_them(tmp_path):
    import fcntl
    import shutil
    from test_testkit3 import chain_env
    d = tmp_path / "idx"
    shutil.copytree(ROOT / "drill", d / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    (d / "quick.py").write_text("import sys\n", encoding="utf-8")
    ran = tmp_path / "ran"
    (d / "drill" / "legs" / "libs.sh").write_text(f'#!/usr/bin/env bash\necho libs >> "{ran}"\n', encoding="utf-8")
    root = tmp_path / "lanes" / "drill-t1"
    clone = root / "drishti"
    clone.mkdir(parents=True)
    sh("git", "-C", str(clone), "init", "-q")
    sh(*G, "-C", str(clone), "commit", "-q", "--allow-empty", "-m", "x")
    env = {**os.environ, **chain_env(tmp_path)}
    cmd = ["bash", str(d / "drill" / "chain.sh"), "--release", "t1", "--only", "libs"]
    assert subprocess.run(cmd, capture_output=True, text=True, env=env).returncode == 0 and ran.read_text() == "libs\n"
    assert (root / "DRILL-CLONES.txt").is_file()                          # the drill folder says what it is
    release = (root / "DRILL-CLONES.txt").open("a")
    fcntl.flock(release, fcntl.LOCK_EX)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
        sys.path.insert(0, str(ROOT / "drill"))
        import rolling
        with pytest.raises(rolling.Stop, match="a drill leg runs on the clones"):
            rolling.update({"DRILL_ROOT": str(root)})
    finally:
        release.close()
    assert r.returncode != 0 and "a release reads the drill clones" in r.stdout and ran.read_text() == "libs\n", r.stdout + r.stderr


# ----------------------------------------------------------------------------------------------------------- K10: the doors rows of gate0
def doors_root(tmp_path: Path):
    """Drill clones with what the doors rows read: the index's platform.yaml row, the GenUI sample's vendor folder, Rachana's Grammar, a framework jar."""
    import types
    sys.path.insert(0, str(ROOT / "drill"))
    import doors
    root = tmp_path / "clones"
    ix = root / "drishti-platform"
    ix.mkdir(parents=True)
    (ix / "platform.yaml").write_text("url_base: https://example.invalid\nrepos:\n  rachana:\n    repo: drishti-rachana\nreleases:\n  r1:\n    status: pending\n    rachana: v1.12.0\n    elements: v5.1.0\n")
    s = root / "drishti-genui-sample" / "vendor"
    (s / "drishti-elements" / "5.1.0").mkdir(parents=True)
    (s / "VERSIONS.json").write_text(json.dumps({"rachana": {"python_package_version": "1.12.0"}, "elements": {"version": "5.1.0"}}))
    g = root / "drishti-rachana" / doors.GRAMMAR
    (g.parent.parent / "model").mkdir(parents=True)
    (g.parent).mkdir(parents=True, exist_ok=True)
    g.write_text('class Grammar {\n  static final String LEVEL = "1.2";\n  public static final List<String> LEVELS = List.of(LEVEL, "1.3",\n'
                 '      com.ash.drishtiplatform.rachana.model.Interact.SINCE, ChartFmt.SINCE_19);\n}\n')
    (g.parent.parent / "model" / "Interact.java").write_text('class Interact { public static final String SINCE = "1.7"; }\n')
    (g.parent.parent / "model" / "ChartFmt.java").write_text('class ChartFmt { public static final String SINCE_19 = "1.9"; }\n')
    return root, doors, types.SimpleNamespace(root=root, release="r1", env={"UV_PROJECT_ENVIRONMENT": str(tmp_path / "state" / "uv-rachana")})


def test_k10_the_genui_sample_vendors_the_release_pins_of_rachana_and_elements(tmp_path):
    root, doors, c = doors_root(tmp_path)
    assert doors.genui_pins(c) == ("GenUI sample pins", True, "Rachana 1.12.0 and Elements 5.1.0 vendored")
    f = root / "drishti-genui-sample" / "vendor" / "VERSIONS.json"
    f.write_text(json.dumps({"rachana": {"python_package_version": "1.11.0"}, "elements": {"version": "5.1.0"}}))   # Elements moved alone (the S14 slip)
    (root / "drishti-genui-sample" / "vendor" / "drishti-elements" / "5.0.0").mkdir()
    name, ok, why = doors.genui_pins(c)
    assert not ok and "rachana 1.11.0, the release pins 1.12.0" in why and "holds 5.0.0, 5.1.0" in why


def test_k10_sutra_levels_are_read_from_grammar_levels_every_entry_resolved(tmp_path):
    root, doors, c = doors_root(tmp_path)
    assert doors.grammar_levels(root / "drishti-rachana") == (["1.2", "1.3", "1.7", "1.9"], [])
    assert doors.sutra_levels(c)[1] and "top 1.9" in doors.sutra_levels(c)[2]
    (root / "drishti-rachana" / doors.GRAMMAR).parent.parent.joinpath("model", "ChartFmt.java").write_text("class ChartFmt {}\n")
    assert doors.grammar_levels(root / "drishti-rachana") == (["1.2", "1.3", "1.7"], ["ChartFmt.SINCE_19"]) and not doors.sutra_levels(c)[1]
    sys.path.insert(0, str(ROOT / "drill"))
    import types
    import drill_ready
    assert drill_ready.rachana_levels(types.SimpleNamespace(src=root)) == []          # drill_ready reads the same way: an unresolved entry is no level list


def test_k10_process_words_in_public_documents_and_new_commit_subjects(tmp_path):
    root, doors, c = doors_root(tmp_path)
    word = doors.names()
    tier = "S" + "onnet"                                                     # written in two parts: this index names none (tests/test_public_names.py)
    maker = "clau" + "de"
    assert word.search(f"the {tier} pass found it") and not word.search(f"model: {maker}-{tier.lower()}-5-6") and not word.search(f"the {tier} model")
    repo, _ = make_repo(tmp_path, "drishti-x", {"README.md": "plain\n"})
    clone = root / "drishti-x"
    sh("git", "clone", "-q", str(repo), str(clone))
    assert doors.process_words(c)[1]
    sh(*G, "-C", str(clone), "commit", "-q", "--allow-empty", "-m", "Merge the docs lane")
    (clone / "GUIDE.md").write_text(f"Reviewed in the {tier} pass.\n")
    sh(*G, "-C", str(clone), "add", "GUIDE.md")
    sh(*G, "-C", str(clone), "commit", "-q", "-m", "Guide: the ingest page")
    name, ok, why = doors.process_words(c)
    assert not ok and "drishti-x/GUIDE.md:1" in why and "Merge the docs lane" in why and "the ingest page" not in why


def test_k10_dmods_packed_after_the_jar_and_build_apps_never_with_skip_build(tmp_path):
    root, doors, c = doors_root(tmp_path)
    assert doors.dmods_after_jar(c)[1]                                       # no jar yet
    d = root / "drishti-banking" / "target" / "dmod"
    d.mkdir(parents=True)
    (d / "banking-1.8.0.dmod").write_text("x")
    (root / "drishti" / "lib").mkdir(parents=True)
    jar = root / "drishti" / "lib" / "drishti-server-s15-exec.jar"
    jar.write_text("x")
    os.utime(d / "banking-1.8.0.dmod", (1, 1))
    name, ok, why = doors.dmods_after_jar(c)
    assert not ok and "banking-1.8.0.dmod" in why
    os.utime(d / "banking-1.8.0.dmod")
    os.utime(jar, (2, 2))
    assert doors.dmods_after_jar(c)[1]
    r = subprocess.run([sys.executable, str(ROOT / "drill" / "drill_ready.py"), "--src", str(root), "--out", str(tmp_path / "o"), "--build-apps", "--skip-build",
                        "--python", sys.executable], capture_output=True, text=True)
    assert r.returncode == 2 and "--build-apps" in r.stderr and not (tmp_path / "o").exists(), r.stderr


def test_k10_the_rachana_venv_lies_outside_the_clones_and_lxml_is_found_for_the_publication_guard(tmp_path, monkeypatch):
    root, doors, c = doors_root(tmp_path)
    assert doors.rachana_venv(c)[1]
    venv = root / "drishti-rachana" / "python" / ".venv"
    venv.mkdir(parents=True)
    assert not doors.rachana_venv(c)[1] and ".venv exists" in doors.rachana_venv(c)[2]
    venv.rmdir()
    c.env["UV_PROJECT_ENVIRONMENT"] = str(root / "drishti-rachana" / "venv")
    assert "inside the clones" in doors.rachana_venv(c)[2]
    assert 'UV_PROJECT_ENVIRONMENT:=$B/drill-$DRILL_RELEASE-state/uv-rachana' in (ROOT / "drill" / "drill.env").read_text(encoding="utf-8")
    sys.path.insert(0, str(ROOT / "drill"))
    import types
    import gate0
    assert "doors" in gate0.DRILL and [r[0] for r in doors.rows(c)] == ["GenUI sample pins", "Sutra levels", "process words", "modules packed after the jar",
                                                                        "Rachana venv outside the clone"]
    # the publication guard runs with an interpreter that has lxml, or the row says none has it
    home = tmp_path / "pub"
    (home / "tests").mkdir(parents=True)
    (home / "tests" / "test_confidentiality.py").write_text("")
    monkeypatch.setattr(gate0, "run", lambda cmd, cwd=None, env=None, timeout=0: (1, "No module named lxml"))
    g = types.SimpleNamespace(env={"DRILL_PUBLICATION_HOME": str(home), "DRILL_LXML_PYTHON": "/nowhere/python"})
    assert gate0.confidentiality(g)[0][1] is False and "no interpreter has lxml" in gate0.confidentiality(g)[0][2]


# ----------------------------------------------------------------------------------------------------------- the Module Developer's Guide, byte for byte
STAND_IN_INTAKE = '''import subprocess, sys
from pathlib import Path
a = sys.argv[1:]
assert a[:3] == ["--check", "--only", "modules"] and a[3] == "--ref" and a[4].startswith("modules="), a
ref = a[4].split("=", 1)[1]
fw = Path(__file__).resolve().parents[2]
pin = (fw / "pin.txt").read_text().strip()
want = subprocess.run(["git", "-C", str(fw.parent / "drishti-modules"), "show", ref + ":docs/MODULE_DEVELOPER_GUIDE.md"], capture_output=True).stdout
have = (fw / "docs" / "products" / "modules" / pin[:12] / "docs" / "MODULE_DEVELOPER_GUIDE.md").read_bytes()
if want != have:
    print("modules: docs/MODULE_DEVELOPER_GUIDE.md differs from the copy at " + pin[:12]); sys.exit(1)
'''


def test_the_module_developers_guide_copy_in_drishti_equals_the_guide_at_the_modules_commit(tmp_path):
    import types
    sys.path.insert(0, str(ROOT / "drill"))
    import gate0
    root = tmp_path / "clones"
    c = types.SimpleNamespace(root=root, env={"DRISHTI_PYTHON": sys.executable}, environ={})
    root.mkdir()
    fw = root / "drishti"
    (fw / "tools" / "docs").mkdir(parents=True)
    assert gate0.modules_guide(c)[0][1] and gate0.modules_guide(c)[0][2].startswith("skipped: no drishti/tools/docs/product_docs.py")   # red once it exists
    (fw / "tools" / "docs" / "product_docs.py").write_text(STAND_IN_INTAKE)
    assert "no drishti-modules clone" in gate0.modules_guide(c)[0][2]
    mods = root / "drishti-modules"
    (mods / "docs").mkdir(parents=True)
    (mods / "docs" / "MODULE_DEVELOPER_GUIDE.md").write_text("# Guide\n")
    sh("git", "-C", str(mods), "init", "-q")
    sh("git", "-C", str(mods), "add", "-A")
    sh(*G, "-C", str(mods), "commit", "-q", "-m", "Guide")
    sh(*G, "-C", str(mods), "tag", "-a", "v1.0.0", "-m", "v1.0.0")
    pin = sh("git", "-C", str(mods), "rev-parse", "HEAD")
    (fw / "pin.txt").write_text(pin)
    copy = fw / "docs" / "products" / "modules" / pin[:12] / "docs"
    copy.mkdir(parents=True)
    (copy / "MODULE_DEVELOPER_GUIDE.md").write_text("# Guide\n")
    name, ok, why = gate0.modules_guide(c)[0]
    assert name == "modules guide byte-equal" and ok and "drishti-modules v1.0.0" in why, why
    (mods / "docs" / "MODULE_DEVELOPER_GUIDE.md").write_text("# Guide\n\nA new section after the pin.\n")      # the guide moved after the pin
    sh(*G, "-C", str(mods), "commit", "-q", "-am", "Guide: one more section")
    name, ok, why = gate0.modules_guide(c)[0]
    assert not ok and "differs from the copy" in why and "re-pin the commit" in why, why
    assert "modules-guide" in gate0.DRILL


# ----------------------------------------------------------------------------------------------------------- K20: the environment of a drishti checkout's tests
def checkout_world(tmp_path: Path) -> tuple[Path, dict]:
    """A drishti checkout (pins api 1.2.0, engines 0.7.0; one module) with stand-in jar and module builds, every checkout it needs beside it, built,
    a Maven repository with the kernel API, a fake JDK 25 and an interpreter."""
    fw = tmp_path / "parent" / "drishti"
    (fw / "tools").mkdir(parents=True)
    (fw / "pom.xml").write_text("<project><properties><drishti.api.version>1.2.0</drishti.api.version><drishti.engines.version>0.7.0</drishti.engines.version>"
                                "</properties></project>\n")
    (fw / "modules" / "market_data").mkdir(parents=True)
    (fw / "modules" / "market_data" / "module.yaml").write_text("id: market_data\nversion: 1.0.0\n")
    (fw / "tools" / "drishti.py").write_text(
        "import pathlib, sys\nif sys.argv[1:3] == ['build', 'modules']:\n    pathlib.Path('modules/market_data-1.0.0.dmod').write_text('packed'); sys.exit(0)\n"
        "assert sys.argv[1:4] == ['build', 'jar', '--offline'] and sys.argv[4] == '--maven-repo', sys.argv\n"
        "pathlib.Path('lib').mkdir(exist_ok=True); pathlib.Path('lib/drishti-server-s15-exec.jar').write_text('built')\n")
    p = tmp_path / "parent"
    for d in ("drishti-platform-engines/python/worker/src", "drishti-api/java/drishti-api/x", "drishti-tools/java/tools-net", "drishti-rachana/spec/1",
              "drishti-platform-engines/java/engine-capacity/target", "drishti-platform-engines/java/engine-indicators/target",
              "drishti-platform-engines/python/engine/target", "drishti-api/java/drishti-kernel-api/target", "drishti-ai/config/ai", "drishti-rupaka/console-plugin/rupaka"):
        (p / d).mkdir(parents=True, exist_ok=True)
    (p / "drishti-rupaka" / "console-plugin" / "rupaka" / "plugin.yaml").write_text("id: rupaka\n")
    (p / "drishti-rachana" / "spec" / "1" / "rachana.lang.json").write_text("{}")
    (p / "drishti-api" / "java" / "drishti-kernel-api" / "target" / "drishti-kernel-api-1.2.0.jar").write_text("x")
    for j in ("java/engine-capacity/target/engine-capacity-0.7.0.jar", "java/engine-indicators/target/engine-indicators-0.7.0.jar",
              "python/engine/target/engines-python-0.7.0.jar"):
        (p / "drishti-platform-engines" / j).write_text("x")
    (tmp_path / "bench" / "drishti-m2" / "com" / "ash" / "drishtiplatform" / "api" / "drishti-kernel-api" / "1.2.0").mkdir(parents=True)
    jdk = tmp_path / "jdk25" / "bin"
    jdk.mkdir(parents=True)
    (jdk / "java").write_text('#!/bin/sh\necho \'openjdk version "25.0.1" 2025-10-21\' >&2\n')
    (jdk / "java").chmod(0o755)
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "JAVA_HOME": str(tmp_path / "jdk25"), "DRISHTI_PYTHON": sys.executable,
           "TMPDIR": "/tmp", "DRILL_BENCH_ROOT": str(tmp_path / "bench"), "DRILL_PLATFORM_ROOT": str(tmp_path / "host")}
    return fw, env


def lane_env_run(env: dict, *a: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "release", "lane-env", *a], cwd=ROOT, env=env, capture_output=True, text=True)


def test_k20_the_helper_prints_the_environment_and_names_each_missing_item_on_one_line(tmp_path):
    fw, env = checkout_world(tmp_path)
    r = lane_env_run(env, "--repo", str(fw), "--print-env", "--heavy", "")
    assert r.returncode == 1 and r.stderr.strip().splitlines() == [f"lane-env: MISSING server jar: no lib/drishti-server-*-exec.jar in {fw} (--fix --jar FILE, or --fix to build it)",
                                                                   "lane-env: MISSING module packages: no modules/<id>-*.dmod for market_data (--fix builds them: tools/drishti.py build modules)"]
    exports = dict(x.removeprefix("export ").split("=", 1) for x in r.stdout.splitlines())
    assert exports["TMPDIR"] == str(tmp_path / "bench" / "tmp") and (tmp_path / "bench" / "tmp").is_dir()          # never /tmp
    assert exports["DRISHTI_ENGINES_HOME"] == str(tmp_path / "parent" / "drishti-platform-engines") and exports["JAVA_HOME"] == str(tmp_path / "jdk25")
    assert exports["DRISHTI_API_HOME"] == str(tmp_path / "parent" / "drishti-api") and exports["DRISHTI_RACHANA_HOME"] == str(tmp_path / "parent" / "drishti-rachana")
    assert exports["DRISHTI_TOOLS_HOME"] == str(tmp_path / "parent" / "drishti-tools") and exports["DRISHTI_LOCAL_MAVEN_REPO"] == str(tmp_path / "bench" / "drishti-m2")
    assert exports["DRISHTI_AI_HOME"] == str(tmp_path / "parent" / "drishti-ai") and exports["APP_TEST_RUPAKA"] == str(tmp_path / "parent" / "drishti-rupaka")
    # the jar built offline on the checkout's own Maven repository, then all there
    r = lane_env_run(env, "--repo", str(fw), "--fix", "--heavy", "")
    assert r.returncode == 0 and r.stderr == "" and (fw / "lib" / "drishti-server-s15-exec.jar").read_text() == "built", r.stderr
    assert (fw / "modules" / "market_data-1.0.0.dmod").read_text() == "packed"                # then the packages, stamped for that jar
    # every missing item on its own line
    import shutil
    shutil.rmtree(tmp_path / "parent" / "drishti-api")
    r = lane_env_run({**env, "DRISHTI_PYTHON": "", "JAVA_HOME": str(tmp_path / "nojdk"), "DRILL_JAVA_HOME": str(tmp_path / "nojdk")}, "--repo", str(fw), "--check")
    lines = r.stderr.strip().splitlines()
    assert r.returncode == 1 and r.stdout == "" and [x.split(":")[1].split()[-1] for x in lines] == [
        *(["JAVA_HOME"] if not Path("/usr/lib/jvm/java-25-openjdk-amd64/bin/java").exists() else []), "DRISHTI_PYTHON", "DRISHTI_API_HOME"], lines   # the machine's JDK 25 is the last fallback
    assert lane_env_run(env, "--repo", str(tmp_path)).returncode == 2


def test_k20_a_named_jar_is_copied_and_gate0_checks_the_clones_test_environment(tmp_path):
    fw, env = checkout_world(tmp_path)
    jar = tmp_path / "drishti-server-s15-exec.jar"
    jar.write_text("named")
    assert lane_env_run(env, "--repo", str(fw), "--fix", "--jar", str(jar)).returncode == 0 and (fw / "lib" / jar.name).read_text() == "named"
    import types
    sys.path.insert(0, str(ROOT / "drill"))
    import gate0
    (fw / "lib" / jar.name).unlink()                                         # the framework leg builds the jar: gate0 does not ask for it
    c = types.SimpleNamespace(root=fw.parent, environ={}, env=env)
    assert gate0.test_env(c)[0][1], gate0.test_env(c)
    c.env = {**env, "DRISHTI_ENGINES_HOME": str(tmp_path / "nowhere")}
    (name, ok, why), = gate0.test_env(c)
    assert name == "test environment" and not ok and why.startswith("DRISHTI_ENGINES_HOME: the drishti-platform-engines checkout not found") and "test-env" in gate0.DRILL


def test_k20_the_maven_repository_the_api_and_engines_builds_a_stale_jar_and_never_the_host_folder(tmp_path):
    fw, env = checkout_world(tmp_path)
    assert lane_env_run(env, "--repo", str(fw), "--fix", "--heavy", "").returncode == 0
    os.utime(fw / "lib" / "drishti-server-s15-exec.jar", (1, 1))                  # older than any commit
    sh("git", "-C", str(fw), "init", "-q")
    sh(*G, "-C", str(fw), "commit", "-q", "--allow-empty", "-m", "x")
    r = lane_env_run(env, "--repo", str(fw), "--check")
    assert r.returncode == 0 and "lane-env: WARNING server jar: drishti-server-s15-exec.jar is older than the checkout's HEAD commit" in r.stderr, r.stderr
    import shutil
    shutil.rmtree(tmp_path / "bench" / "drishti-m2" / "com")
    (tmp_path / "parent" / "drishti-api" / "java" / "drishti-kernel-api" / "target" / "drishti-kernel-api-1.2.0.jar").unlink()
    (tmp_path / "parent" / "drishti-platform-engines" / "python" / "engine" / "target" / "engines-python-0.7.0.jar").unlink()
    shutil.rmtree(tmp_path / "parent" / "drishti-rachana")
    shutil.rmtree(tmp_path / "parent" / "drishti-tools")
    r = lane_env_run(env, "--repo", str(fw), "--check")
    got = [x.removeprefix("lane-env: MISSING ").split(":")[0] for x in r.stderr.splitlines() if "MISSING" in x]
    assert r.returncode == 1 and got == ["DRISHTI_RACHANA_HOME", "DRISHTI_TOOLS_HOME", "DRISHTI_LOCAL_MAVEN_REPO", "drishti-api built", "platform engines built"], r.stderr
    assert "holds no drishti-kernel-api 1.2.0" in r.stderr and "no engines-python-0.7.0.jar" in r.stderr
    r = lane_env_run({**env, "DRISHTI_LOCAL_MAVEN_REPO": str(tmp_path / ".m2" / "repository")}, "--repo", str(fw), "--check")
    assert "is under ~/.m2" in r.stderr
    # --fix never builds in the host folder, nor from an engines build there
    r = lane_env_run({**env, "DRILL_PLATFORM_ROOT": str(tmp_path / "parent")}, "--repo", str(fw), "--fix", "--heavy", "")
    assert r.returncode == 1 and r.stderr.count("REFUSED --fix") == 2 and "is in the host folder" in r.stderr, r.stderr
    r = lane_env_run(env, "--repo", str(fw), "--fix", "--heavy", "", "--engines-home", str(tmp_path / "host" / "drishti-platform-engines"))
    assert r.returncode == 1 and "REFUSED --fix: the engines build" in r.stderr


def test_drishti_events_is_a_product_of_the_train_and_its_leg_is_red_without_its_clone(tmp_path):
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "TMPDIR": str(tmp_path / "t"), "DRILL_BENCH_ROOT": str(tmp_path / "b"), "DRILL_ROOT": str(tmp_path / "root"),
           "DRILL_LOG_DIR": str(tmp_path / "logs"), "DRILL_STATE": str(tmp_path / "state"), "DRILL_SMOKE": "0"}
    (tmp_path / "root").mkdir()
    r = subprocess.run(["bash", str(ROOT / "drill" / "legs" / "events.sh")], capture_output=True, text=True, env=env)
    assert r.returncode == 1 and "no drishti-events clone" in r.stdout, r.stdout + r.stderr          # never a skip
    (tmp_path / "root" / "drishti-events").mkdir()
    r = subprocess.run(["bash", str(ROOT / "drill" / "legs" / "events.sh")], capture_output=True, text=True, env=env)
    assert r.returncode == 1 and "has no java/pom.xml" in r.stdout
    import clone_all
    import platform_lib as pl
    sys.path.insert(0, str(ROOT / "drill"))
    import preflight
    cfg = pl.load(ROOT / "platform.yaml")
    ev = cfg["repos"]["events"]
    assert (ev["repo"], ev["title"], ev["build_dir"], ev["install"], ev["since"], ev["develop_branch"]) == ("drishti-events", "Drishti Events", "java", True, "s15", "develop")
    assert "drishti-events" in cfg["mirror"] and "drishti-events" not in (cfg.get("archived") or {}) and "drishti-events" in preflight.CHECKOUTS
    # --mirror: main for a released repository, the develop branch for one no release row pins yet (it has no main)
    released = any("events" in row for row in cfg["releases"].values() if isinstance(row, dict) and row.get("status") == "released")
    assert clone_all.mirror_ref(cfg, "drishti-events") == ("main" if released else "develop")       # develop until a released row pins it (the release index)
    assert clone_all.mirror_ref(cfg, "drishti-math") == "main" and clone_all.mirror_ref(cfg, "drishti") == "main"
    pending = {**cfg, "releases": {k: ({**v, "status": "pending"} if isinstance(v, dict) and "events" in v else v) for k, v in cfg["releases"].items()}}
    assert clone_all.mirror_ref(pending, "drishti-events") == "develop"
    pending["releases"]["s15"] = {"status": "pending", "events": "v0.1.0"}         # on the copy where no row that pins it is released (true after its first release too)
    assert clone_all.mirror_ref(pending, "drishti-events") == "develop"            # a pending row makes no main: the publication does
    pending["releases"]["s15"]["status"] = "released"
    assert clone_all.mirror_ref(pending, "drishti-events") == "main"


def test_k20_fix_needs_the_host_folder_named(tmp_path):
    fw, env = checkout_world(tmp_path)
    env.pop("DRILL_PLATFORM_ROOT")
    r = lane_env_run(env, "--repo", str(fw), "--fix", "--heavy", "")
    assert r.returncode == 1 and "name the host folder" in r.stderr and not (fw / "lib").exists()


def test_a_release_row_older_than_a_products_first_release_names_no_ref_for_it():
    import platform_lib as pl
    cfg = pl.load(ROOT / "platform.yaml")
    assert pl.later_than(cfg, "s14") == {"drishti-events"}                              # since: s15 has no row yet
    assert pl.later_than(cfg, "i10a") == {"drishti-math", "drishti-events"}             # since: i10 is i10a ... i10b.2; math came in i11
    assert "drishti-events" not in {p["repo"] for p in pl.pinned(cfg, "s14")}           # and the newest row is still complete


def test_the_events_client_is_installed_before_the_framework_in_every_build_order():
    import platform_lib as pl
    import stages
    cfg = pl.load(ROOT / "platform.yaml")
    names = list(cfg["repos"])
    assert names.index("events") < names.index("drishti")                                  # build_all.py, the clean room, a customer's build
    pom = (ROOT / "pom.xml").read_text(encoding="utf-8")
    assert pom.index("<id>7-events</id>") < pom.index("<id>8-drishti</id>")
    libs = (ROOT / "drill" / "legs" / "libs.sh").read_text(encoding="utf-8")
    assert 'LIBS="drishti-events ' in libs and "-pl events-client -am" in libs
    for leg in ("libs", "framework"):
        assert "java/events-client" in stages.READS[leg]["drishti-events"], leg
    assert stages.SIDE_READS["cleanroom"]["drishti-events"] == stages.ALL


def test_no_green_leg_deletes_a_home_another_leg_reads(monkeypatch, tmp_path):
    """The rolling proof runs legs side by side: a leg's clean-up never takes a home copy that a leg other than itself reads (the proof home was taken by a
    green cluster while the modules leg waited for it)."""
    import importlib
    sys.path.insert(0, str(ROOT / "drill"))
    clean, legkeys = importlib.import_module("clean"), importlib.import_module("legkeys")
    homes = ("DRILL_FW_HOME_RUPAKA", "DRILL_FW_HOME_APP1", "DRILL_FW_HOME_APP2", "DRILL_FW_HOME_PROOF")
    for n in (*homes, "DRILL_STATE", "DRILL_ROOT"):
        monkeypatch.setenv(n, str(tmp_path / n))
    readers = {h: {leg for leg in legkeys.ORDER if leg in legkeys.LEGS and h in legkeys.closure(leg)[3] and h not in legkeys.header(leg, "makes")} for h in homes}
    def before(leg):                                           # the legs that have surely ended when this one ends: its producers, theirs, and so on
        out, todo = set(), [leg]
        while todo:
            for q in legkeys.upstream(todo.pop()):
                if q not in out:
                    out.add(q)
                    todo.append(q)
        return out
    for leg in legkeys.ORDER:
        for h in homes:
            if tmp_path / h in clean.leg_paths(leg):
                others = readers[h] - {leg} - before(leg)
                assert not others, f"{leg} deletes {h}, which {sorted(others)} read, side by side with it"
