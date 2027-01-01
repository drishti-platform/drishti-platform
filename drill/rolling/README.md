# The rolling proof: install

Nothing here is installed by any tool. `drill/rolling.py` says what one run does.

1. A scratch folder and a drill root of its own (never a lane, never an installation): `~/drishti-roll/bench` and `~/drishti-roll/drill`.
   Clone every repository of `platform.yaml` into the drill root with `git clone` (never `git worktree add`); the platform engines go to
   `drishti-engines`, with the link `drishti-platform-engines` beside it. Place the two pinned wheels in `drill/drishti/lib/wheels`.
2. In the scratch folder, link what `drill.env` expects there: the pinned overlay (`i9b-pyoverlay`), `minio`, and, for the side legs,
   `release.ini` (from `release/release.example.ini`) and `stack-snapshot` (made with `drill/stack_snapshot.sh`).
3. Write the site file: `python3 drill/gate0.py --release s15roll --write-site ~/drishti-roll/site.env --bench-root ... --lanes-root ~/drishti-roll --platform-root ... --python ... --owner-dir /the/installation` (or `--owner-dir none`)
   and check that its `DRILL_ROOT` and Maven repository are those of step 1.
4. `~/.config/drishti-rolling/rolling.env`, one `NAME=value` a line, absolute paths:

       ROLL_INDEX=/.../drishti-roll/drill/drishti-platform
       ROLL_LABEL=s15roll
       DRILL_SITE_ENV=/.../drishti-roll/site.env
       DRILL_EVIDENCE=/.../the machine's evidence store (the drill's: <bench>/evidence/legs.tsv)
       DRILL_ROOM_RELEASE=s15
       ROLL_NOT_BEFORE=2027-01-01
       ROLL_M2_SEED=/.../a third-party Maven repository

   Optional: `ROLL_PARALLEL=2` runs up to that many legs at once (default 1, one after the other). A leg starts only when the legs whose artefacts it reads are
   green, and never beside one that `drill/parallel.sh` keeps it apart from; a red `libs` or `homes` stops further starts. `app1` may run beside `stores`, so the
   scratch disk must hold both peaks (`drill/run_id.py`, `PEAK`).
   The legs in flight weigh at most `ROLL_MAX_WEIGHT` (default 3): `framework`, `app1` and the clean room while its rehearsal builds weigh 2
   (1 once the rehearsal writes `install` to `<DRILL_ROOM_DIR>/rehearse.phase`), every other leg 1; so `app1` never runs beside `framework` or the
   clean room's build, and three light legs or one heavy and one light leg run at once.

5. Copy `drishti-rolling.service` and the timer to `~/.config/systemd/user/`. Where the machine has an installation that the proof must not read, name it in the
   site file (`DRILL_OWNER_DIR`, `gate0.py --write-site --owner-dir`; else `none`) and close it in `drishti-rolling.service.d/owner.conf` beside the unit:

       [Service]
       InaccessiblePaths=/the/installation

   Then
   `systemctl --user daemon-reload` and `systemctl --user enable --now drishti-rolling.timer`.
6. Try it by hand once, before the timer: `DRILL_SITE_ENV=... python3 drill/rolling.py --release s15roll --plan` (clones to the heads, the plan by key, gate0; no leg); then `systemctl --user start drishti-rolling.service`; read `<bench>/rolling/status.txt` and `journalctl --user -u drishti-rolling`.

The unit runs every leg but `upgrade`, which starts a copy of a running installation: that one runs by hand (`rolling.py --release s15roll --with-upgrade`, under `systemd-run --user -p InaccessiblePaths=...` where there is an installation) or in a drill.

Remove: `systemctl --user disable --now drishti-rolling.timer` and delete the two files.
