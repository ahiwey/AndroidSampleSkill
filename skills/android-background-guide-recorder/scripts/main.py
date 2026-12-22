"""Local Samsung rehearsal, guarded capture and reviewed export."""
import argparse
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
import json
import os
import shutil
from pathlib import Path
import subprocess as sp
import tempfile
import time

import catalog
import media
from phone import Phone, Stop, Mismatch, environment, restore_environment, save
from samsung import Samsung, TARGET


PROFILE = "screen-only-v1"
OUTPUT = Path("docs") / "android-background-guide-recorder"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


@contextmanager
def exclusive(key):
    lock = Path(tempfile.gettempdir()) / ("qring-guide-"+key+".lock")
    with lock.open("a+b") as fp:
        fp.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fp, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Stop("Another guide recording owns this device") from exc
        yield


def status_noise(path):
    # Sample only the icon lane between the clock and the front camera.
    data = sp.run([media.ffmpeg(), "-v", "error", "-i", str(path), "-vf",
                   "fps=8,crop=200:26:116:18,format=gray", "-f", "rawvideo", "pipe:1"],
                  check=True, timeout=45, capture_output=True).stdout
    if not data:
        raise ValueError("Missing status samples")
    hits = []
    for frame in range(len(data)//5200):
        v = data[frame*5200:(frame+1)*5200]
        if sum(abs(v[i]-v[i-2]) > 55 for i in range(2,len(v)) if i%200 > 1) > 22:
            hits.append(frame/8)
    return hits


def process(folder):
    state = json.loads((folder/"report.json").read_text(encoding="utf-8"))
    feature = state["feature"]
    raw = folder/"raw.mp4"
    candidate = folder/catalog.filename("galaxy10", feature)
    try:
        raw_info = media.probe(raw)
    except (ValueError, sp.TimeoutExpired) as exc:
        raise Mismatch("Damaged or incomplete capture") from exc
    if (raw_info["width"], raw_info["height"]) != (state["device"]["width"], state["device"]["height"]):
        raise Stop("Recording resolution differs from the learned controls")
    events = state["events"]
    end = events[-1]["t"] + 2.25
    if raw_info["duration"] < events[-1]["t"] + .18:
        raise Mismatch("Capture ended before result")
    start = max(0, events[0]["t"]-1.15)
    media.render(raw, candidate, start, min(end, raw_info["duration"]+1.8))
    report = media.inspect(candidate)
    hits = status_noise(candidate)
    report["status_alerts"] = hits
    if any(b-a <= .13 for a,b in zip(hits,hits[1:])):
        report["errors"].append("Unexpected notification in status area")
    if hits:
        report["warnings"].append("Inspect status region near "+str(hits[0]))
    state.update(trim_start=start, video=report, sha256=digest(candidate), reviewed=False,
                 render_profile=PROFILE, raw_sha256=digest(raw))
    save(folder/"report.json", state)
    media.preview(candidate, folder/"preview.jpg")
    print(folder, report, flush=True)
    if report["errors"]:
        raise Mismatch("; ".join(report["errors"]))


def require_capture(state):
    if (needs_recovery(state) or not state.get("confirmed") or not state.get("rehearsal")
            or state["device"]["package"] != catalog.PACKAGE
            or state["reference"] != catalog.reference("galaxy10", state["feature"])
            or state["original"] != state.get("restored_target")):
        raise Stop("Missing capture evidence or incomplete recovery")


def create_run_folder(root, feature):
    folder = root/"runs"/(datetime.now().strftime("%H%M%S-%f")+"-"+feature)
    folder.mkdir(parents=True)
    return folder


def reprocess(root, source):
    """Build an independent candidate from a verified capture, never a prior export."""
    state = json.loads((source/"report.json").read_text(encoding="utf-8"))
    require_capture(state)
    raw = source/"raw.mp4"
    if not raw.is_file() or (state.get("raw_sha256") and state["raw_sha256"] != digest(raw)):
        raise Stop("Original recording missing or changed")
    folder = create_run_folder(root, state["feature"])
    for field in ("video", "sha256", "review", "output", "reviewed", "render_profile"):
        state.pop(field, None)
    state["source_run"] = source.name
    save(folder/"report.json", state)
    shutil.copyfile(raw, folder/"raw.mp4")
    process(folder)
    return folder


def export(project, folder, review):
    if not review.strip():
        raise Stop("Review the actual encoded video before release")
    state = json.loads((folder/"report.json").read_text(encoding="utf-8"))
    feature = state["feature"]
    name = catalog.filename("galaxy10", feature)
    src = folder/name
    require_capture(state)
    if state.get("render_profile") != PROFILE:
        raise Stop("Reprocess the original raw.mp4 before exporting a screen-only video")
    if state["video"]["errors"] or media.inspect(src)["errors"]:
        raise Stop("Candidate failed technical checks")
    output = project/OUTPUT/name
    output.parent.mkdir(parents=True, exist_ok=True)
    data = src.read_bytes()
    if sha256(data).hexdigest() != state["sha256"]:
        raise Stop("Candidate changed")
    with output.open("xb") as fp:
        fp.write(data)
    state.update(reviewed=True, review=review, output=str(output))
    save(folder/"report.json",state)
    save(folder/"experience.json", {k:state[k] for k in ("device","feature","rehearsal","reference","sha256")})
    print(output, flush=True)


def needs_recovery(state):
    return bool(state.get("pending") or state.get("undo_target") or state.get("remote"))


def attempt(p, root, feature, mode, journal):
    folder = create_run_folder(root, feature)
    state = dict(feature=feature, device=p.info, pending={}, undo_target=False,
                 reference=catalog.reference("galaxy10", feature), confirmed=False)

    def flush():
        save(journal,state)
        save(folder/"report.json",state)

    print(mode, feature, folder, flush=True)
    p.track(state, flush)
    ui = Samsung(p,state,flush)
    flush()
    try:
        with environment(p,state,flush):
            try:
                print("Preparing reversible baseline", flush=True)
                ui.prepare(feature)
                print("Rehearsing", flush=True)
                ui.rehearse(feature)
                print("Rehearsal verified", state["rehearsal"], flush=True)
                ui.restore(feature)
                if mode == "record":
                    if state["original"] == TARGET[feature]:
                        ui.prepare(feature)
                    else:
                        # Re-entry has just verified the original demonstration state.
                        p.home()
                    state["second_clear"] = p.clear_notifications()
                    print("Capturing", flush=True)
                    state["events"] = ui.record(feature,folder/"raw.mp4")
                    state["confirmed"] = True
                    flush()
            finally:
                print("Restoring", flush=True)
                ui.restore(feature)
                p.home()
    except Exception as exc:
        state["error"] = str(exc)
        raise
    finally:
        flush()
    if mode == "record":
        process(folder)
    return folder


def device_work(args):
    p = Phone(args.transport)
    print(p.info, flush=True)
    if args.mode == "identify":
        return
    if not args.authorized:
        raise Stop("Explicit recording scope required")
    p.require_profile()
    with exclusive(p.key):
        args.root.mkdir(parents=True,exist_ok=True)
        journal = args.root/(p.key+".json")
        if journal.exists():
            state = json.loads(journal.read_text(encoding="utf-8"))
            if needs_recovery(state):
                if args.mode != "recover" or p.info != state["device"]:
                    raise Stop("Pending restore. Review journal and recover the same device first.")
                def flush():
                    save(journal, state)

                state["recovering"] = True
                p.track(state, flush)
                try:
                    for path in list(state["remote"]):
                        p.release(path)
                    Samsung(p,state,flush).restore(state["feature"])
                finally:
                    restore_environment(p,state,flush)
                print("Recovered")
                return
        if args.mode == "recover":
            print("No recovery pending")
            return
        failures = []
        for feature in (["start","lock"] if args.feature=="all" else [args.feature]):
            for i in range(1+args.retries):
                try:
                    attempt(p,args.root,feature,args.mode,journal)
                    break
                except Mismatch as exc:
                    print("Mismatch:", exc, flush=True)
                    previous = json.loads(journal.read_text(encoding="utf-8"))
                    if needs_recovery(previous):
                        raise Stop("Incomplete recovery") from exc
                    if i == args.retries:
                        failures.append(feature)
                    else:
                        time.sleep(1)
        if failures:
            raise Stop("Review failed attempts: "+", ".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("identify","rehearse","record","recover","reprocess","export"))
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="Android project root")
    parser.add_argument("--root", type=Path, required=True, help="Batch directory for recordings and recovery")
    parser.add_argument("--transport",type=int)
    parser.add_argument("--feature",choices=("start","lock","all"),default="all")
    parser.add_argument("--authorized",action="store_true",help="Only after device and cleanup authorization")
    parser.add_argument("--retries",type=int,choices=(0,1,2),default=2)
    parser.add_argument("--run",type=Path)
    parser.add_argument("--review",default="")
    args=parser.parse_args()
    args.project = args.project.resolve()
    if args.mode in ("export", "reprocess"):
        if not args.run or args.run.resolve().parent != (args.root/"runs").resolve():
            parser.error("Select one reviewed candidate directory under this run root")
        if args.mode == "reprocess":
            reprocess(args.root, args.run)
        else:
            export(args.project, args.run, args.review)
    else:
        device_work(args)


if __name__ == "__main__":
    main()
