# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The release kit's must-haves before the first rehearsal: a publication that goes on after the index was tagged (K1), a draft GitHub lists late (K2).
Local git repositories and a fake GitHub only: nothing leaves the machine."""
import re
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
    for f in ("release/rehearse.py", "release/after_publish.py", "drill/room.py", "drill/clean.py", "drill/rolling.py", "drill/hooks.py"):
        assert "shutil.rmtree(" not in (ROOT / f).read_text(encoding="utf-8"), f
    fs = (ROOT / "drill" / "fresh_start.py").read_text(encoding="utf-8")
    assert fs.count("shutil.rmtree(") == 1 and "def remove_tree" in fs                   # its own copy: it runs alone in its sandbox
    text = (ROOT / "drill" / "release-i12.sh").read_text(encoding="utf-8")
    assert 'chmod -R u+w "$OUT"; rm -rf "$OUT"' in text
