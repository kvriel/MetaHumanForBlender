"""Headless test of Check for Updates and the update notice (#43). No network, no Epic data.

    blender -b --factory-startup --python-exit-code 1 --python tests/blender_updates_test.py

The release index and zip are local files read through file:// URLs, and downloads go to the test's own temporary
folder: a newer version, the same version, an older one, a version that needs a newer Blender, indexes without the
add-on or with a field missing, a zip whose hash or size is wrong, a zip that is missing, and a download pointed
outside the release. It also checks the gates (no request in the background or with online access off, Install Now
included), the timer (results from before an unregister dropped, a newer release or a failed check after a
download, a notice waiting for a window, timers kept when a file opens), the daily check over several days with a
controlled clock, where Install may put the update (extension, system or missing repository), what the install
notice draws (Blender's own Install button, greyed out during a Pose Editor edit, a bake or a render), and the
pruning of old downloads.
"""
import hashlib
import json
import queue
import sys
from types import SimpleNamespace
import tempfile
import time
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))

import mfb  # noqa: E402
from mfb.blender import menu, rig, updates  # noqa: E402

results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{(' - ' + str(detail)) if detail != '' else ''}")


class Recorder:
    """Stands in for a UILayout: records operators (with the properties set on them), labels and settings."""

    def __init__(self, log):
        object.__setattr__(self, "log", log)

    def __getattr__(self, name):
        def call(*args, **kw):
            if name == "operator":
                op = Recorder({"op": args[0], "text": kw.get("text", "")})
                self.log.setdefault("ops", []).append(op.log)
                op.log["context"] = self.log.get("operator_context")
                op.log["enabled"] = self.log.get("enabled", True)
                return op
            if name == "label":
                self.log.setdefault("labels", []).append(kw.get("text", ""))
                return self
            child = Recorder({})
            child.log.update({k: v for k, v in self.log.items() if k in ("operator_context", "enabled")})
            self.log.setdefault("kids", []).append(child.log)
            return child
        return call

    def __setattr__(self, name, value):
        self.log[name] = value


def all_ops(log):
    out = list(log.get("ops", []))
    for kid in log.get("kids", []):
        out += all_ops(kid)
    return out


def all_labels(log):
    out = list(log.get("labels", []))
    for kid in log.get("kids", []):
        out += all_labels(kid)
    return out


def wait(q: queue.Queue, timeout=10.0):
    end = time.time() + timeout
    while q.empty() and time.time() < end:
        time.sleep(0.02)
    return q.get_nowait()


tmp = Path(tempfile.mkdtemp(prefix="mfb_updates_"))
current = menu.addon_version()
blender = tuple(bpy.app.version)


def release(version, zip_bytes=b"PK\x05\x06" + b"\0" * 18, blender_min="4.2.0", hash_=None, size=None,
            write_zip=True):
    """A local release v<version>: its zip, and an index.json describing it. Returns the index URL and the entry."""
    name = f"MetaHuman-for-Blender-{version}.zip"
    folder = tmp / "rel" / f"v{version}"
    folder.mkdir(parents=True, exist_ok=True)
    if write_zip:
        (folder / name).write_bytes(zip_bytes)
    entry = {"id": "mfb", "version": version, "blender_version_min": blender_min, "archive_url": f"./{name}",
             "archive_size": len(zip_bytes) if size is None else size,
             "archive_hash": hash_ or "sha256:" + hashlib.sha256(zip_bytes).hexdigest()}
    index = tmp / f"index_{version}_{len(list(tmp.glob('index_*')))}.json"
    index.write_text(json.dumps({"version": "v1", "blocklist": [], "data": [entry]}), encoding="utf-8")
    return index.as_uri(), entry


def entry(ver, **over):
    e = {"id": "mfb", "version": ver, "blender_version_min": "4.2.0", "archive_url": "./x.zip",
         "archive_size": 3, "archive_hash": "sha256:" + "ab" * 32}
    e.update(over)
    return {"data": [{k: v for k, v in e.items() if v is not None}]}


def refused(fn, *args):
    try:
        fn(*args)
        return False
    except ValueError:
        return True


def menu_ops():
    log = {}
    menu.MFB_MT_main.draw(type("M", (), {"layout": Recorder(log)})(), bpy.context)
    return all_ops(log)


DOWNLOAD = (tmp / "rel").as_uri() + "/v{version}/"
ROOT = tmp / "downloads"                                       # this test's own download folder
newer = ".".join(str(int(p) + (1 if i == 0 else 0)) for i, p in enumerate(current.split(".")))
later = ".".join(str(int(p) + (2 if i == 0 else 0)) for i, p in enumerate(current.split(".")))

real = {name: getattr(updates, name) for name in ("blocked", "start_check", "_daily_enabled", "_open", "_message",
                                                   "_job_running", "_stamp_path", "_downloads_root", "_repo",
                                                   "lock_reason")}
real_utils = {name: getattr(bpy.utils, name) for name in ("extension_path_user", "user_resource")}
updates._stamp_path = lambda: tmp / "update_check.json"      # not the user's Blender config folder
updates._downloads_root = lambda: ROOT
package = menu.PACKAGE
try:
    mfb.register()

    # --- the index, against the installed version and this Blender
    def status(version, **over):
        return updates.parse_index(entry(version, **over), current, blender)["status"]

    check("a newer version that this Blender runs is offered", status(newer) == "newer")
    check("the installed version is up to date", status(current) == "current")
    check("an older version is not offered", status("0.0.1") == "current")
    check("a newer version needing a newer Blender is reported as such",
          status(newer, blender_version_min="99.0.0") == "needs_blender")
    check("versions compare as numbers (1.0.10 > 1.0.9)",
          updates.parse_index(entry("1.0.10"), "1.0.9", blender)["status"] == "newer")
    for bad in ({}, {"data": []}, {"data": [{"id": "other", "version": "9"}]}, [], {"data": "x"}):
        check(f"an index without the add-on is refused ({json.dumps(bad)})",
              refused(updates.parse_index, bad, current, blender))
    for label, over in (("no Blender minimum", {"blender_version_min": None}), ("no size", {"archive_size": None}),
                        ("a zero size", {"archive_size": 0}), ("a size as text", {"archive_size": "3"}),
                        ("no hash", {"archive_hash": None}), ("an md5 hash", {"archive_hash": "md5:abc"}),
                        ("a short sha256", {"archive_hash": "sha256:ab"}), ("no archive_url", {"archive_url": ""}),
                        ("a version that isn't one", {"version": "2.0-beta"})):
        check(f"an index entry with {label} is refused", refused(updates.parse_index, entry(newer, **over),
                                                                 current, blender))

    # --- where the zip comes from: inside that release only
    r = {"version": "2.0.0", "archive_url": "./MetaHuman-for-Blender-2.0.0.zip"}
    check("the zip's URL is the index's archive_url in the versioned release folder",
          updates.archive_url(r) == f"{updates.RELEASES}/download/v2.0.0/MetaHuman-for-Blender-2.0.0.zip",
          updates.archive_url(r))
    for url in ("../v1.0.0/old.zip", "https://example.com/x.zip", "", "./"):
        check(f"a download outside the release is refused ({url!r})",
              refused(updates.archive_url, {"version": "2.0.0", "archive_url": url}))

    # --- the requests, on file:// fixtures
    q = queue.Queue()
    index_url, _ = release(newer)
    updates.check_worker(7, index_url, current, blender, q)
    gen, kind, result, error = wait(q)
    check("the check reads the index and finds the newer version",
          (gen, kind, error) == (7, "check", None) and result["status"] == "newer" and result["version"] == newer,
          result)
    updates.check_worker(7, (tmp / "missing.json").as_uri(), current, blender, q)
    _, _, value, error = wait(q)
    check("a failed check is reported, not raised", value is None and error.startswith("Could not check"), error)

    updates.download_worker(1, result, DOWNLOAD, ROOT, q)
    _, kind, staged, error = wait(q)
    check("the download gets the zip from the release into the add-on's download folder, and checks it",
          kind == "download" and error is None and Path(staged["path"]).is_file()
          and Path(staged["path"]).parent.parent == ROOT and (staged["version"], staged["hash"])
          == (newer, result["hash"]), error or staged)
    good = Path(staged["path"]).parent

    for label, kw in (("a wrong hash", {"hash_": "sha256:" + "0" * 64}), ("a wrong size", {"size": 999}),
                      ("a missing zip", {"write_zip": False})):
        v = f"{int(newer.split('.')[0]) + 1}.{len(label)}.0"
        idx, _ = release(v, **kw)
        updates.check_worker(1, idx, current, blender, q)
        res = wait(q)[2]
        updates.download_worker(1, res, DOWNLOAD, ROOT, q)
        _, _, value, error = wait(q)
        check(f"a download with {label} is refused and nothing is kept",
              value is None and error and set(ROOT.iterdir()) == {good}, error)
    zip_path = Path(staged["path"])
    check("verify compares the size even when the hash matches",
          "bytes" in (updates.verify(zip_path, zip_path.stat().st_size + 1, result["hash"]) or ""))

    # --- gates
    check("no request in the background", updates.blocked() == "Blender runs in the background")
    check("no request with Allow Online Access off, even in a window",
          updates.blocked(background=False, online=False).startswith("Online access is off")
          and updates.blocked(background=False, online=True) is None)
    check("the daily check isn't set up in the background", not bpy.app.timers.is_registered(updates._daily))
    r = bpy.ops.mfb.check_updates()
    check("Check for Updates refuses in the background, and starts nothing",
          r == {"CANCELLED"} and not updates.state["checking"])

    menu.PACKAGE = "bl_ext.user_default.mfb"
    updates.state["result"] = result
    for why in (None, "Online access is off (Preferences > System > Network)"):
        if why:
            updates.blocked = lambda *a, **k: why
        r = bpy.ops.mfb.update_notice("EXEC_DEFAULT")
        check(f"Install Now from a notice found earlier downloads nothing when "
              f"{'Blender runs in the background' if why is None else 'online access is off'}",
              r == {"CANCELLED"} and not updates.state["downloading"])
    updates.blocked = real["blocked"]

    # --- the timer, on the main thread
    opened, messages = [], []
    updates._open = lambda name: opened.append(name) or True
    updates._message = lambda text, icon: messages.append(text)
    updates.state.update(checking=True, auto=True, result=None)
    updates._results.put((updates.state["gen"], "check", result, None))
    updates._results.put((updates.state["gen"] - 1, "check", None, "stale"))
    again = updates.poll()
    check("the timer takes the check's result and opens the notice; a result from before is dropped",
          updates.state["result"] == result and opened == ["update_notice"] and not messages and again is None
          and updates.state["error"] is None, (opened, messages))
    stamp = updates.last_check()
    check("the check is recorded for the daily check", stamp is not None and abs(stamp - time.time()) < 60, stamp)

    updates.state.update(checking=True, auto=False)
    updates._results.put((updates.state["gen"], "check", dict(result, status="current"), None))
    updates.poll()
    check("a manual check that finds nothing newer says the add-on is up to date",
          messages and "up to date" in messages[-1] and opened == ["update_notice"], messages)
    updates.state["auto"] = True
    updates._results.put((updates.state["gen"], "check", dict(result, status="current"), None))
    n = len(messages)
    updates.poll()
    check("the daily check says nothing when there is nothing newer", len(messages) == n)

    # the download comes back: staged, then what a new check does to it
    updates.state.update(result=result, staged=None, downloading=True)
    updates._results.put((updates.state["gen"], "download", staged, None))
    updates.poll()
    check("a checked download is kept with its version and hash, and the install notice opens",
          updates.state["staged"] == staged and opened[-1] == "update_install")
    ops = menu_ops()
    check("the top-bar menu leads with the downloaded update",
          ops[0]["op"] == "mfb.update_install" and newer in ops[0]["text"], ops[0])

    updates.state.update(checking=True, auto=True)
    updates._results.put((updates.state["gen"], "check", None, "Could not check for updates: offline"))
    updates.poll()
    check("a failed check keeps the update found and the download", updates.state["result"] == result
          and updates.state["staged"] == staged and menu_ops()[0]["op"] == "mfb.update_install")

    later_result = dict(result, version=later, hash="sha256:" + "cd" * 32)
    updates.state.update(checking=True)
    updates._results.put((updates.state["gen"], "check", later_result, None))
    updates.poll()
    ops = menu_ops()
    check("a newer release found later drops the download of the earlier one and offers the newer one",
          updates.state["staged"] is None and not good.exists() and ops[0]["op"] == "mfb.update_notice"
          and later in ops[0]["text"], (updates.state["staged"], ops[0]))

    late = ROOT / "update_late"
    late.mkdir(parents=True)
    (late / f"MetaHuman-for-Blender-{newer}.zip").write_bytes(b"x")
    updates.state.update(downloading=True)
    updates._results.put((updates.state["gen"], "download",
                          {"path": str(late / f"MetaHuman-for-Blender-{newer}.zip"), "version": newer,
                           "hash": result["hash"]}, None))
    n = len(opened)
    updates.poll()
    check("a download that finishes after the release changed is thrown away",
          updates.state["staged"] is None and not late.exists() and len(opened) == n)

    updates.state.update(result=None)
    check("the menu draws with no update known", menu_ops()[0]["op"] == "mfb.open_tool")

    # a notice with no window to open in waits for one
    updates.state["result"] = result
    updates._open = lambda name: False
    updates._deliver("update_notice")
    wait_again = updates.poll()
    updates._open = lambda name: opened.append(name) or True
    done = updates.poll()
    check("a notice with no window waits, then opens when there is one, without checking again",
          wait_again == updates.PENDING_POLL and done is None and opened[-1] == "update_notice"
          and updates.state["pending"] is None and not updates.state["checking"], (wait_again, done))

    updates._open = lambda name: False
    updates._deliver("update_notice")
    updates.state["result"] = dict(result, status="current")
    n = len(opened)
    updates._open = lambda name: opened.append(name) or True
    done = updates.poll()
    check("a waiting notice is dropped once the add-on is up to date", done is None and len(opened) == n
          and updates.state["pending"] is None)
    gone = ROOT / "update_gone"
    gone.mkdir(parents=True, exist_ok=True)
    (gone / f"MetaHuman-for-Blender-{newer}.zip").write_bytes(b"x")
    menu.PACKAGE = "bl_ext.user_default.mfb"
    updates.state.update(result=result, staged={"path": str(gone / f"MetaHuman-for-Blender-{newer}.zip"),
                                                "version": newer, "hash": result["hash"]})
    updates._open = lambda name: False
    updates._deliver("update_install")
    pending = updates.state["pending"]
    import shutil
    shutil.rmtree(gone)
    updates._open = lambda name: opened.append(name) or True
    done = updates.poll()
    check("a waiting install notice is dropped once its download is gone",
          pending == "update_install" and done is None and len(opened) == n and updates.state["pending"] is None)
    updates.state["staged"] = None

    # --- the daily check, with a controlled clock
    now = 1_000_000.0
    check("due: never checked, a day ago or more, or the clock went back; not within a day",
          updates.due(None, now) and updates.due(now - updates.DAY, now) and updates.due(now + 5, now)
          and not updates.due(now - updates.DAY + 60, now))
    started = []
    updates.start_check = lambda auto, index_url=None: started.append(auto) or None
    updates._daily_enabled = lambda: True
    updates.blocked = lambda *a, **k: None
    updates.state["checking"] = False
    (tmp / "update_check.json").unlink(missing_ok=True)
    first = updates.daily_tick(now)
    updates._stamp(now)
    hour = updates.daily_tick(now + 3600)
    day = updates.daily_tick(now + updates.DAY)
    updates._stamp(now + updates.DAY)
    day2 = updates.daily_tick(now + 2 * updates.DAY + 1)
    check("one registration checks again each day it stays open", (first, hour, day, day2) == (True, False, True, True)
          and started == [True, True, True], (first, hour, day, day2))
    updates.blocked = lambda *a, **k: "Online access is off"
    off = updates.daily_tick(now + 5 * updates.DAY)
    updates.blocked = lambda *a, **k: None
    updates._daily_enabled = lambda: False
    pref_off = updates.daily_tick(now + 5 * updates.DAY)
    check("no daily check with online access off or the preference off; the timer keeps looking",
          not off and not pref_off and updates._daily() == updates.DAILY_TICK and len(started) == 3)
    updates._daily_enabled = lambda: True
    updates._stamp_path = lambda: tmp / "no such folder" / "update_check.json"
    started.clear()
    first = updates.daily_tick(now + 10 * updates.DAY)
    updates._stamp(now + 10 * updates.DAY)
    hour = updates.daily_tick(now + 10 * updates.DAY + 3600)
    check("when the time of the check can't be saved, the session still checks once a day, not every hour",
          (first, hour) == (True, False) and started == [True], (first, hour))
    future = tmp / "future.json"
    future.write_text(json.dumps({"time": now + 100 * updates.DAY}), encoding="utf-8")   # saved before the clock went back
    updates._stamp_path = lambda: future
    updates._checked_at[0] = None
    first = updates.daily_tick(now + 20 * updates.DAY)
    updates._checked_at[0] = now + 20 * updates.DAY            # what _stamp records, when it can't overwrite the file
    hour = updates.daily_tick(now + 20 * updates.DAY + 3600)
    check("a saved time from before the clock went back doesn't make the session check every hour",
          (first, hour) == (True, False), (first, hour))
    shared = tmp / "shared.json"
    shared.write_text(json.dumps({"time": now + 30 * updates.DAY - 3600}), encoding="utf-8")  # another Blender, 1 h ago
    updates._stamp_path = lambda: shared
    updates._checked_at[0] = now + 29 * updates.DAY                                         # this session, a day ago
    other = updates.daily_tick(now + 30 * updates.DAY)
    check("a check another Blender made since this session's counts", other is False)
    updates._checked_at[0] = None
    updates._stamp_path = lambda: tmp / "update_check.json"
    for name in ("start_check", "_daily_enabled", "blocked"):
        setattr(updates, name, real[name])

    # the timers survive opening a file
    updates.state["checking"] = False
    updates._poll_soon()
    updates.start_daily()                                       # what register() runs in a window
    blend = tmp / "empty.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), copy=True)
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    check("opening a .blend file keeps the update timers",
          bpy.app.timers.is_registered(updates.poll) and bpy.app.timers.is_registered(updates._daily))
    bpy.app.timers.unregister(updates._daily)

    # --- where Install can put the update
    for pkg, want, why in (("mfb", None, "wasn't installed as an extension"),
                           ("bl_ext.user_default.mfb", "user_default", ""),
                           ("bl_ext.system.mfb", None, "system repository"),
                           ("bl_ext.nowhere.mfb", None, "isn't enabled")):
        menu.PACKAGE = pkg
        repo, reason = updates.install_repo()
        lines = updates.notice_lines(result, current, repo, reason)
        check(f"{pkg}: Install {'into ' + want if want else 'not offered, the release page instead'}",
              repo == want and why in reason and (("release page" in lines[1]) == (want is None))
              and updates.installable(result) == (want is not None), (repo, reason, lines))
    for label, repo in (("no remote URL", SimpleNamespace(enabled=True, use_remote_url=True, remote_url="",
                                                          source="USER", directory="C:/x", name="Remote")),
                        ("no directory", SimpleNamespace(enabled=True, use_remote_url=False, remote_url="",
                                                         source="USER", directory="", name="Local"))):
        menu.PACKAGE = "bl_ext.other.mfb"
        updates._repo = lambda module, repo=repo: repo
        got, reason = updates.install_repo()
        check(f"a repository with {label} isn't offered (Blender's Install from Disk leaves it out)",
              got is None and "no directory or no URL" in reason, reason)
    updates._repo = real["_repo"]
    menu.PACKAGE = "bl_ext.user_default.mfb"
    check("a version needing a newer Blender is not offered, and says which",
          not updates.installable(dict(result, status="needs_blender"))
          and "Blender 99.0.0" in updates.notice_lines(dict(result, status="needs_blender", blender_min="99.0.0"),
                                                       current, "x")[1])

    # --- the install notice, into a stand-in repository in this test's folder (nothing written to the user's own)
    repo_dir = tmp / "repo"
    repo_dir.mkdir()
    menu.PACKAGE = "bl_ext.testrepo.mfb"
    updates._repo = lambda module: SimpleNamespace(enabled=True, use_remote_url=False, remote_url="", source="USER",
                                                   directory=str(repo_dir), name="Test") if module else None
    ROOT.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="update_", dir=ROOT))
    zip_file = stage / f"MetaHuman-for-Blender-{newer}.zip"
    zip_file.write_bytes(b"x")
    updates.state.update(result=result, staged={"path": str(zip_file), "version": newer, "hash": result["hash"]})

    def install_button():
        log = {}
        updates.draw_install(Recorder(log))
        return next((o for o in all_ops(log) if o["op"] == "extensions.package_install_files"), None), all_labels(log)

    install, _ = install_button()
    check("the install notice offers Blender's own Install from Disk, run at once on the downloaded zip",
          install is not None and install.get("context") == "EXEC_DEFAULT" and install.get("enabled")
          and install.get("filepath") == str(zip_file) and install.get("repo") == "testrepo"
          and install.get("enable_on_install") is True, install)
    arm = bpy.data.objects.new("Rig", bpy.data.armatures.new("Rig"))
    arm[rig.PROP_EDITING] = "head"
    install, labels = install_button()
    check("Install is greyed out while the Pose Editor holds a rig, and says why",
          install.get("enabled") is False and any("Pose Editor" in t for t in labels), labels)
    bpy.data.objects.remove(arm)
    for job, word in (("OBJECT_BAKE", "bake"), ("RENDER", "render")):
        updates._job_running = lambda j, job=job: j == job
        install, labels = install_button()
        check(f"Install is greyed out during a {word}, and says why",
              install.get("enabled") is False and any(word in t for t in labels), labels)
    updates._job_running = real["_job_running"]
    updates.lock_reason = lambda directory: "Blender is busy with the extension repository"
    install, labels = install_button()
    check("Install is greyed out while the repository is locked, and says why",
          install.get("enabled") is False and any("busy" in t for t in labels), labels)
    updates.lock_reason = real["lock_reason"]
    lock = repo_dir / ".blender_ext" / "index.lock"
    free = updates.lock_reason(str(repo_dir))
    lock.write_text(str(tmp), encoding="utf-8")                 # its owner exists: held
    held = updates.lock_reason(str(repo_dir))
    lock.write_text(str(tmp / "gone"), encoding="utf-8")        # its owner is gone: stale, Blender takes it
    stale_lock = updates.lock_reason(str(repo_dir))
    check("the repository lock: none, held by a live session, stale",
          free is None and held and "busy" in held and stale_lock is None, (free, held, stale_lock))
    lock.write_bytes(b"\xff\xfe\xfa not utf-8")
    try:
        install, labels = install_button()
        ok = install.get("enabled") is False and any("can't read" in t for t in labels)
    except Exception as exc:
        ok, labels = False, repr(exc)
    check("a lock Blender can't read greys Install out, and the notice still draws", ok, labels)
    lock.unlink()

    updates._writable.clear()
    check("a repository Blender can write its lock in is fine", updates.write_reason(str(repo_dir)) is None
          and not list((repo_dir / ".blender_ext").glob("mfb_write_test*")))
    cache_dir = tmp / "cache_repo"
    cache_dir.mkdir()
    fine = updates.write_reason(str(cache_dir), now=1000.0)
    (cache_dir / ".blender_ext" / "mfb_write_test.tmp").mkdir()     # now the probe can't be written
    soon = updates.write_reason(str(cache_dir), now=1003.0)
    later = updates.write_reason(str(cache_dir), now=1006.0)
    check("the write check is kept five seconds by the monotonic clock, then tried again",
          fine is None and soon is None and later and "can't write" in later, (fine, soon, later))
    blocked_dir = tmp / "readonly_repo"
    blocked_dir.mkdir()
    (blocked_dir / ".blender_ext").write_bytes(b"")                 # a file where Blender's folder goes
    why = updates.write_reason(str(blocked_dir))
    check("a repository Blender can't write its lock in is reported", why and "can't write" in why, why)
    updates._repo = lambda module: SimpleNamespace(enabled=True, use_remote_url=False, remote_url="", source="USER",
                                                   directory=str(blocked_dir), name="Test") if module else None
    install, labels = install_button()
    log = {}
    updates.draw_install(Recorder(log))
    check("Install is greyed out there, says why and offers the release page",
          install.get("enabled") is False and any("can't write" in t for t in labels)
          and any(o["op"] == "wm.url_open" for o in all_ops(log)), labels)
    updates._repo = lambda module: SimpleNamespace(enabled=True, use_remote_url=False, remote_url="", source="USER",
                                                   directory=str(repo_dir), name="Test") if module else None
    zip_file.unlink()
    install, labels = install_button()
    check("a download that was removed offers no Install", install is None and "gone" in labels[0], labels)
    updates._repo = real["_repo"]

    # --- where downloads and the check time go, and what is cleared
    import os
    root = real["_downloads_root"]()
    getpid = os.getpid
    try:
        os.getpid = lambda: 101
        first_root = real["_downloads_root"]()
        os.getpid = lambda: 202
        second_root = real["_downloads_root"]()
    finally:
        os.getpid = getpid
    check("downloads go to this Blender session's own temp folder, named for the process",
          root.is_absolute() and str(root).startswith(str(Path(bpy.app.tempdir)))
          and root.name == f"mfb_updates_{getpid()}" and first_root != second_root, (root, first_root, second_root))
    check("a folder path Blender couldn't make (empty) or a relative one is not used",
          updates._absolute("") is None and updates._absolute("downloads") is None and updates._absolute(None) is None)
    bpy.utils.extension_path_user = lambda *a, **k: ""
    bpy.utils.user_resource = lambda *a, **k: ""
    none = real["_stamp_path"]()
    bpy.utils.user_resource = lambda *a, **k: str(tmp / "config")
    config = real["_stamp_path"]()
    for name, fn in real_utils.items():
        setattr(bpy.utils, name, fn)
    check("the check time goes to the config folder when the extension folder can't be made, or nowhere",
          none is None and config == tmp / "config" / "update_check.json", (none, config))

    def folder(name, *files):
        f = ROOT / name
        f.mkdir(parents=True, exist_ok=True)
        for n in files:
            (f / n).write_bytes(b"x")
        return f

    installed = folder("update_installed", f"MetaHuman-for-Blender-{current}.zip")
    older = folder("update_older", "MetaHuman-for-Blender-0.0.1.zip")
    young = folder("update_newer", f"MetaHuman-for-Blender-{newer}.zip")
    starting = folder("update_starting")
    other = folder("update_other", f"MetaHuman-for-Blender-{current}.zip", "unrelated.txt")
    not_a_zip = folder("update_dir")
    (not_a_zip / f"MetaHuman-for-Blender-{current}.zip").mkdir()
    (not_a_zip / f"MetaHuman-for-Blender-{current}.zip" / "keep.txt").write_bytes(b"x")
    updates.prune_downloads(ROOT, current)
    check("pruning removes downloads of this version or older, and keeps a newer one, one being downloaded, "
          "a folder holding anything else, and a folder named like a zip",
          not installed.exists() and not older.exists() and young.exists() and starting.exists() and other.exists()
          and (not_a_zip / f"MetaHuman-for-Blender-{current}.zip" / "keep.txt").exists(),
          sorted(p.name for p in ROOT.iterdir()))

    menu.PACKAGE = package
    mfb.unregister()
    check("unregister forgets the result and stops the timers",
          updates.state["result"] is None and not bpy.app.timers.is_registered(updates.poll)
          and not bpy.app.timers.is_registered(updates._daily))
except Exception:
    import traceback
    traceback.print_exc()
    results.append(False)
finally:
    menu.PACKAGE = package
    for name, fn in real.items():
        setattr(updates, name, fn)
    for name, fn in real_utils.items():
        setattr(bpy.utils, name, fn)
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)                     # this test's files only

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
