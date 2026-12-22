"""Local processing for portrait Android tutorials. Requires FFmpeg, no Python packages."""

import os
from pathlib import Path
import re
import shutil
import subprocess


def ffmpeg():
    if exe := os.getenv("FFMPEG") or shutil.which("ffmpeg"):
        return exe
    for base in (os.getenv("LOCALAPPDATA"), Path.home() / "AppData/Local"):
        if base:
            local = Path(base) / "Programs/quickcutx/resources/resources/ffmpeg.exe"
            if local.is_file():
                return str(local)
    raise FileNotFoundError("Set FFMPEG to a local FFmpeg executable with libx264.")


def _run(args, timeout=150):
    result = subprocess.run([ffmpeg(), "-hide_banner", "-nostats", "-n", *args],
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    log = result.stderr.decode("utf-8", "replace")
    if result.returncode:
        raise ValueError(log[-800:] or "FFmpeg failed")
    return log


def _metadata(log):
    header = log.split("Stream mapping:")[0].split("Output #")[0]
    video = re.search(r"Stream #0:\d+.*?Video: (\w+)(.*)", header)
    length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", header)
    if not video or not length:
        raise ValueError("Video or duration unavailable")
    dimensions = re.search(r"\b([1-9]\d*)x([1-9]\d*)\b", video[2])
    if not dimensions:
        raise ValueError("Unknown video geometry")
    width, height = dimensions.groups()
    rate = re.search(r"([\d.]+) fps", video[2])
    return dict(width=int(width), height=int(height), codec=video[1],
                duration=round(int(length[1])*3600 + int(length[2])*60 + float(length[3]), 3),
                fps=float(rate[1]) if rate else 0, audio="Audio:" in header,
                yuv420p="yuv420p" in video[2], rotated=any(float(a) % 360 for a in
                    re.findall(r"rotation of ([-\d.]+) degrees", header)))


def probe(path):
    return _metadata(_run(["-i", str(path), "-map", "0:v:0", "-c", "copy",
                           "-frames:v", "1", "-f", "null", "-"], timeout=20))


def _faststart(path):
    # Look only at top-level box headers. Encoded pixels may contain the same bytes.
    with path.open("rb") as stream:
        while header := stream.read(8):
            size = int.from_bytes(header[:4], "big")
            if header[4:] in (b"moov", b"mdat"):
                return header[4:] == b"moov"
            extra = 0
            if size == 1:
                size = int.from_bytes(stream.read(8), "big")
                extra = 8
            if size < 8 + extra or size > path.stat().st_size:
                break
            stream.seek(size - 8 - extra, 1)
    return False


def inspect(path):
    """Decode the entire file. Returns technical findings, not a semantic pass."""
    path = Path(path)
    errors, warnings = [], []
    report = dict(width=0, height=0, duration=0, errors=errors, warnings=warnings)
    try:
        log = _run(["-xerror", "-err_detect", "explode", "-i", str(path),
                    "-map", "0:v:0", "-vf",
                    "blackdetect=d=0.10:pic_th=0.97:pix_th=0.10,freezedetect=n=-55dB:d=3,vfrdet",
                    "-f", "null", "-"])
        report.update(_metadata(log), size=path.stat().st_size, faststart=_faststart(path))
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        errors.append(f"Unreadable video: {exc}")
        return report

    frames = re.search(r"frame=\s*(\d+)", log)
    report["frames"] = int(frames[1]) if frames else 0
    if not report["frames"] or report["duration"] <= 0:
        errors.append("No frames")
    if report["rotated"] or report["height"] <= report["width"]:
        errors.append("Expected portrait pixels without a rotation tag")
    if report["codec"] != "h264" or not report["yuv420p"] or report["audio"]:
        errors.append("Expected silent H.264 yuv420p with no audio track")
    if not report["faststart"]:
        errors.append("Missing MP4 faststart")
    if abs(report["fps"] - 30) > 0.01 or re.search(r"VFR:[\d.]+ \([1-9]", log):
        errors.append("Expected constant 30 FPS")
    if abs(report["frames"]/30 - report["duration"]) > 0.10:
        errors.append("Frame count and duration disagree")
    report["black"] = [[float(a), float(b)] for a, b in
                       re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)]
    for start, end in report["black"]:
        errors.append(f"Black frames {start:.2f}-{end:.2f}s")
    report["freezes"] = [float(t) for t in re.findall(r"freeze_start:\s*([-\d.]+)", log)]
    for start in report["freezes"]:
        warnings.append(f"Check static interval from {start:.2f}s against planned pauses")
    if report["size"] > 3_000_000:
        warnings.append("Over 3 MB")
    if not 5 <= report["duration"] <= 20:
        warnings.append("Check pacing outside 5-20s")
    return report


def render(source, target, start, end, width=720):
    """Trim and encode the Android screen pixels alone, with no gesture graphics."""
    if Path(target).exists():
        raise FileExistsError(target)
    src = probe(source)
    if src["rotated"] or src["width"] >= src["height"]:
        raise ValueError("Use an upright portrait capture")
    if not (0 <= start < end <= src["duration"] + 2 and start < src["duration"]):
        raise ValueError(f"Invalid trim interval for {src['duration']}s source")
    if not isinstance(width, int) or width % 2 or not 120 <= width <= 2160:
        raise ValueError("Expected even output width between 120 and 2160")
    height = round(width*src["height"]/src["width"]/2)*2
    # Convert variable-rate captures before trimming so timestamps stay on the source clock.
    filters = ("setpts=PTS-STARTPTS,fps=30,tpad=stop_mode=clone:stop_duration=2,"
               f"trim=start={start}:end={end},setpts=PTS-STARTPTS,"
               f"scale={width}:{height}:flags=lanczos,setsar=1,format=yuv420p")
    _run(["-i", str(source), "-map", "0:v:0", "-vf", filters,
          "-an", "-map_metadata", "-1", "-c:v", "libx264", "-preset", "veryfast",
          "-crf", "19", "-maxrate", "1600k", "-bufsize", "3200k", "-pix_fmt", "yuv420p",
          "-g", "60", "-movflags", "+faststart", "-f", "mp4", str(target)])


def preview(path, target):
    """Produce a 4x3 chronological contact sheet of the encoded video."""
    if Path(target).exists():
        raise FileExistsError(target)
    duration = probe(path)["duration"]
    if duration <= 0:
        raise ValueError("Missing duration")
    _run(["-i", str(path), "-an", "-vf",
          f"fps={12/duration:.8f},scale=230:-2,tile=4x3:padding=3:color=gray",
          "-frames:v", "1", "-q:v", "2", "-update", "1", str(target)])
