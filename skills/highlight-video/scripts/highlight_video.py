#!/usr/bin/env python3
import argparse
import json
import math
import os
import random
import re
import shlex
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2


VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm"}
AUDIO_EXTS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus"}
OPENCLAW_BIN = "/home/zhihongz/.openclaw/bin/openclaw"


@dataclass
class Candidate:
    path: str
    start: float
    duration: float
    score: float
    motion: float
    sharpness: float
    exposure: float
    saturation: float
    faces: float


def run(cmd: list[str], *, capture: bool = False) -> subprocess.CompletedProcess:
    if cmd and Path(cmd[0]).name == "ffmpeg" and "-hide_banner" not in cmd:
        cmd = [cmd[0], "-hide_banner", "-loglevel", "warning", *cmd[1:]]
    return subprocess.run(
        cmd,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )


def probe_duration(path: Path) -> float:
    result = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        capture=True,
    )
    try:
        return max(0.0, float(result.stdout.strip()))
    except ValueError:
        return 0.0


def format_ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    total = int(round(seconds))
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def discover_files(folder: Path, exts: set[str], recursive: bool) -> list[Path]:
    iterator = folder.rglob("*") if recursive else folder.iterdir()
    return sorted(p for p in iterator if p.is_file() and p.suffix.lower() in exts)


def face_detector():
    cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    if cascade_path.exists():
        return cv2.CascadeClassifier(str(cascade_path))
    return None


def score_window(cap: cv2.VideoCapture, fps: float, start: float, duration: float, detector) -> Candidate | None:
    path = str(Path())
    sample_count = 6
    times = [start + (duration * (i + 0.5) / sample_count) for i in range(sample_count)]
    prev_gray = None
    motion_values: list[float] = []
    sharpness_values: list[float] = []
    exposure_values: list[float] = []
    saturation_values: list[float] = []
    face_values: list[float] = []

    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        small = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)

        sharpness_values.append(min(1.0, cv2.Laplacian(gray, cv2.CV_64F).var() / 900.0))
        mean_luma = gray.mean() / 255.0
        exposure_values.append(max(0.0, 1.0 - abs(mean_luma - 0.5) * 2.0))
        saturation_values.append(min(1.0, hsv[:, :, 1].mean() / 128.0))

        if prev_gray is not None:
            diff = cv2.absdiff(gray, prev_gray).mean() / 255.0
            motion_values.append(min(1.0, diff * 8.0))
        prev_gray = gray

        if detector is not None:
            faces = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(24, 24))
            face_values.append(min(1.0, len(faces) / 3.0))

    if not sharpness_values:
        return None

    motion = sum(motion_values) / max(1, len(motion_values))
    sharpness = sum(sharpness_values) / len(sharpness_values)
    exposure = sum(exposure_values) / len(exposure_values)
    saturation = sum(saturation_values) / len(saturation_values)
    faces = sum(face_values) / max(1, len(face_values)) if face_values else 0.0

    score = (
        motion * 0.35
        + sharpness * 0.25
        + exposure * 0.15
        + saturation * 0.15
        + faces * 0.10
    )
    return Candidate(path, start, duration, score, motion, sharpness, exposure, saturation, faces)


def find_candidates(video: Path, clip_length: float, step: float, max_per_video: int, detector) -> list[Candidate]:
    duration = probe_duration(video)
    if duration <= 0:
        return []
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return []
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    window = min(clip_length, duration)
    starts: list[float] = []
    t = 0.0
    while t + max(1.0, min(window, duration)) <= duration:
        starts.append(t)
        t += step
    if not starts:
        starts = [0.0]

    candidates: list[Candidate] = []
    for start in starts:
        cand = score_window(cap, fps, start, min(window, duration - start), detector)
        if cand is not None:
            cand.path = str(video)
            candidates.append(cand)
    cap.release()

    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates[:max_per_video]


def overlaps(a: Candidate, b: Candidate) -> bool:
    if a.path != b.path:
        return False
    a0, a1 = a.start, a.start + a.duration
    b0, b1 = b.start, b.start + b.duration
    return max(a0, b0) < min(a1, b1)


def select_candidates(candidates: list[Candidate], target_duration: float, clip_length: float) -> list[Candidate]:
    selected: list[Candidate] = []
    total = 0.0
    for cand in sorted(candidates, key=lambda c: c.score, reverse=True):
        if any(overlaps(cand, existing) for existing in selected):
            continue
        remaining = target_duration - total
        if remaining <= 0.25:
            break
        cand.duration = min(cand.duration, clip_length, remaining)
        if cand.duration < 0.75:
            continue
        selected.append(cand)
        total += cand.duration
    selected.sort(key=lambda c: (c.path, c.start))
    return selected


def enforce_duration_budget(candidates: list[Candidate], budget: float) -> list[Candidate]:
    kept: list[Candidate] = []
    total = 0.0
    for cand in candidates:
        remaining = budget - total
        if remaining <= 0.25:
            break
        chosen = Candidate(**asdict(cand))
        chosen.duration = min(chosen.duration, remaining)
        if chosen.duration >= 0.75:
            kept.append(chosen)
            total += chosen.duration
    return kept


def extract_json_object(text: str) -> dict:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def openclaw_model_run(prompt: str, model: str | None, timeout: float) -> str:
    cmd = [
        OPENCLAW_BIN if Path(OPENCLAW_BIN).exists() else "openclaw",
        "infer",
        "model",
        "run",
        "--gateway",
        "--json",
        "--prompt",
        prompt,
    ]
    if model:
        cmd.extend(["--model", model])
    env = os.environ.copy()
    env.setdefault("HOME", "/home/zhihongz")
    env["PATH"] = f"/home/zhihongz/.openclaw/bin:{env.get('PATH', '')}"
    result = subprocess.run(
        cmd,
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        env=env,
    )
    payload = json.loads(result.stdout)
    outputs = payload.get("outputs") or []
    if not outputs or not outputs[0].get("text"):
        raise RuntimeError(f"OpenClaw planner returned no text: {result.stdout}")
    return outputs[0]["text"]


def plan_with_openclaw(
    candidates: list[Candidate],
    args: argparse.Namespace,
    clip_budget: float,
) -> tuple[list[Candidate], str, str | None, dict]:
    ranked = sorted(candidates, key=lambda c: c.score, reverse=True)[: args.planner_candidates]
    indexed = []
    for idx, cand in enumerate(ranked):
        indexed.append(
            {
                "id": idx,
                "file": Path(cand.path).name,
                "path": cand.path,
                "start_seconds": round(cand.start, 3),
                "timestamp": format_ts(cand.start),
                "duration_seconds": round(cand.duration, 3),
                "score": round(cand.score, 4),
                "motion": round(cand.motion, 4),
                "sharpness": round(cand.sharpness, 4),
                "exposure": round(cand.exposure, 4),
                "saturation": round(cand.saturation, 4),
                "faces": round(cand.faces, 4),
            }
        )

    prompt = f"""
You are planning a personal highlight reel from local video candidate segments.
Choose the best cuts and a music search query. Use only the provided candidate ids.

Constraints:
- Target total clip duration excluding title: about {clip_budget:.1f} seconds.
- Desired final aspect: {args.aspect}.
- Default clip length: {args.clip_length:.1f} seconds.
- User title if provided: {args.title or "(none)"}.
- Prefer variety across files, strong motion, sharp frames, good exposure/saturation, and faces.
- Do not choose overlapping moments from the same file if avoidable.
- Keep the output JSON compact and valid. No markdown.

Return this exact JSON shape:
{{
  "title": "short title to use, or empty string",
  "music_search": "short search phrase for yt-dlp, or empty string",
  "cuts": [
    {{"id": 0, "duration": 4.0, "reason": "why this moment is useful"}}
  ],
  "notes": "one sentence"
}}

Candidates:
{json.dumps(indexed, indent=2)}
""".strip()

    raw = openclaw_model_run(prompt, args.planner_model, args.planner_timeout)
    plan = extract_json_object(raw)
    by_id = {idx: cand for idx, cand in enumerate(ranked)}
    selected: list[Candidate] = []
    total = 0.0

    for item in plan.get("cuts", []):
        try:
            cand_id = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        if cand_id not in by_id:
            continue
        source = by_id[cand_id]
        if any(overlaps(source, existing) for existing in selected):
            continue
        remaining = clip_budget - total
        if remaining <= 0.25:
            break
        duration = item.get("duration", source.duration)
        try:
            duration = float(duration)
        except (TypeError, ValueError):
            duration = source.duration
        chosen = Candidate(**asdict(source))
        chosen.duration = min(max(0.75, duration), args.clip_length, source.duration, remaining)
        selected.append(chosen)
        total += chosen.duration

    if not selected:
        selected = select_candidates(ranked, clip_budget, args.clip_length)

    title = str(plan.get("title") or args.title or "").strip()
    music_search = str(plan.get("music_search") or "").strip() or None
    return selected, title, music_search, {"raw": raw, "parsed": plan}


def output_size(aspect: str) -> tuple[int, int]:
    if aspect == "16:9":
        return 1920, 1080
    if aspect == "1:1":
        return 1080, 1080
    return 1080, 1920


def video_filter(width: int, height: int) -> str:
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,fps=30"
    )


def render_title(title: str, output: Path, duration: float, width: int, height: int) -> None:
    safe_title = title.replace(":", "\\:").replace("'", "\\'")
    font_size = max(42, min(96, width // 12))
    subtitle_size = max(22, font_size // 3)
    vf = (
        "format=yuv420p,"
        f"drawtext=text='{safe_title}':fontcolor=white:fontsize={font_size}:"
        "x=(w-text_w)/2:y=(h-text_h)/2:"
        "box=1:boxcolor=black@0.35:boxborderw=28,"
        f"drawtext=text='Generated highlight reel':fontcolor=white@0.78:fontsize={subtitle_size}:"
        "x=(w-text_w)/2:y=(h*0.62)"
    )
    run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=#111827:s={width}x{height}:d={duration}",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-t",
            str(duration),
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(output),
        ]
    )


def render_clip(candidate: Candidate, output: Path, width: int, height: int) -> None:
    run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{candidate.start:.3f}",
            "-t",
            f"{candidate.duration:.3f}",
            "-i",
            candidate.path,
            "-vf",
            video_filter(width, height),
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            str(output),
        ]
    )


def concat_clips(clips: list[Path], output: Path) -> None:
    list_file = output.with_suffix(".txt")
    with list_file.open("w", encoding="utf-8") as f:
        for clip in clips:
            f.write(f"file {shlex.quote(str(clip))}\n")
    run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(output),
        ]
    )


def choose_music_file(music_dir: Path, target_duration: float) -> Path | None:
    files = discover_files(music_dir, AUDIO_EXTS | VIDEO_EXTS, recursive=True)
    if not files:
        return None
    scored = []
    for path in files:
        duration = probe_duration(path)
        penalty = abs(duration - target_duration) if duration > 0 and target_duration > 0 else random.random()
        scored.append((penalty, path))
    scored.sort(key=lambda x: x[0])
    return scored[0][1]


def download_music(query_or_url: str, output_dir: Path, is_search: bool) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "%(title).180B.%(ext)s"
    src = f"ytsearch1:{query_or_url}" if is_search else query_or_url
    run(
        [
            sys.executable,
            "-m",
            "yt_dlp",
            "-x",
            "--audio-format",
            "mp3",
            "--audio-quality",
            "0",
            "-o",
            str(target),
            src,
        ]
    )
    audio_files = sorted(output_dir.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not audio_files:
        raise RuntimeError("yt-dlp finished but no mp3 was produced")
    return audio_files[0]


def mux_music(video: Path, music: Path | None, output: Path, duration: float) -> None:
    if music is None:
        run(["ffmpeg", "-y", "-i", str(video), "-c", "copy", str(output)])
        return
    fade_start = max(0.0, duration - 2.0)
    run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video),
            "-stream_loop",
            "-1",
            "-i",
            str(music),
            "-t",
            f"{duration:.3f}",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-filter:a",
            f"volume=0.85,afade=t=out:st={fade_start:.3f}:d=2",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            str(output),
        ]
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a local highlight video from a folder.")
    parser.add_argument("folder", help="Folder containing videos")
    parser.add_argument("--output", default="highlight.mp4", help="Output MP4 path")
    parser.add_argument("--recursive", action="store_true", help="Search subfolders")
    parser.add_argument("--target-duration", type=float, default=45.0, help="Final target duration in seconds")
    parser.add_argument("--clip-length", type=float, default=4.0, help="Seconds per selected source clip")
    parser.add_argument("--step", type=float, default=2.0, help="Candidate scan step in seconds")
    parser.add_argument("--max-per-video", type=int, default=8, help="Max candidates retained per source video")
    parser.add_argument("--aspect", choices=["9:16", "16:9", "1:1"], default="9:16")
    parser.add_argument("--title", default="", help="Opening title card text")
    parser.add_argument("--title-duration", type=float, default=2.5)
    parser.add_argument("--music-file", help="Local music/audio file")
    parser.add_argument("--music-dir", help="Directory of local music files to choose from")
    parser.add_argument("--music-url", help="Music URL to download with yt-dlp")
    parser.add_argument("--music-search", help="Search query for yt-dlp, e.g. upbeat travel montage music")
    parser.add_argument(
        "--planner",
        choices=["local", "openclaw"],
        default="local",
        help="Use local heuristic selection or ask OpenClaw's configured ChatGPT/Codex backend to pick cuts/music.",
    )
    parser.add_argument("--planner-model", help="Optional OpenClaw model override, e.g. codex/gpt-5.4-mini")
    parser.add_argument("--planner-candidates", type=int, default=30, help="Top candidates sent to the OpenClaw planner")
    parser.add_argument("--planner-timeout", type=float, default=180.0, help="Seconds to wait for OpenClaw planner")
    parser.add_argument("--work-dir", help="Directory for intermediates; defaults to a temp dir")
    parser.add_argument("--keep-work", action="store_true", help="Do not delete temporary/intermediate files")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    folder = Path(args.folder).expanduser().resolve()
    if not folder.is_dir():
        raise FileNotFoundError(f"Video folder not found: {folder}")

    videos = discover_files(folder, VIDEO_EXTS, args.recursive)
    if not videos:
        raise RuntimeError(f"No video files found in {folder}")

    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    work_root = Path(args.work_dir).expanduser().resolve() if args.work_dir else Path(tempfile.mkdtemp(prefix="highlight-video-"))
    work_root.mkdir(parents=True, exist_ok=True)

    width, height = output_size(args.aspect)
    detector = face_detector()
    all_candidates: list[Candidate] = []
    for video in videos:
        print(f"Scanning {video}", file=sys.stderr)
        all_candidates.extend(find_candidates(video, args.clip_length, args.step, args.max_per_video, detector))
    if not all_candidates:
        raise RuntimeError("No usable candidate clips found")

    title_budget = max(0.0, args.title_duration if args.title else 0.0)
    clip_budget = max(args.clip_length, args.target_duration - title_budget)
    planner_details: dict | None = None
    planner_music_search: str | None = None
    if args.planner == "openclaw":
        print("Planning cuts/music with OpenClaw backend", file=sys.stderr)
        try:
            selected, planned_title, planner_music_search, planner_details = plan_with_openclaw(
                all_candidates, args, clip_budget
            )
            if planned_title and not args.title:
                args.title = planned_title
                title_budget = max(0.0, args.title_duration)
                clip_budget = max(args.clip_length, args.target_duration - title_budget)
                selected = enforce_duration_budget(selected, clip_budget)
        except Exception as exc:
            print(f"OpenClaw planner failed, falling back to local heuristics: {exc}", file=sys.stderr)
            selected = select_candidates(all_candidates, clip_budget, args.clip_length)
    else:
        selected = select_candidates(all_candidates, clip_budget, args.clip_length)
    if not selected:
        raise RuntimeError("No clips selected")

    rendered: list[Path] = []
    if args.title:
        title_path = work_root / "000_title.mp4"
        print(f"Rendering title: {args.title}", file=sys.stderr)
        render_title(args.title, title_path, args.title_duration, width, height)
        rendered.append(title_path)

    for idx, candidate in enumerate(selected, start=1):
        clip_path = work_root / f"{idx:03d}_clip.mp4"
        print(
            f"Rendering {Path(candidate.path).name} {format_ts(candidate.start)} + {candidate.duration:.1f}s "
            f"score={candidate.score:.3f}",
            file=sys.stderr,
        )
        render_clip(candidate, clip_path, width, height)
        rendered.append(clip_path)

    montage = work_root / "montage_no_music.mp4"
    concat_clips(rendered, montage)
    montage_duration = probe_duration(montage)

    music: Path | None = None
    if args.music_file:
        music = Path(args.music_file).expanduser().resolve()
    elif args.music_url:
        music = download_music(args.music_url, work_root / "music", is_search=False)
    elif args.music_search:
        music = download_music(args.music_search, work_root / "music", is_search=True)
    elif planner_music_search:
        music = download_music(planner_music_search, work_root / "music", is_search=True)
    elif args.music_dir:
        music = choose_music_file(Path(args.music_dir).expanduser().resolve(), montage_duration)
    if music is not None and not music.exists():
        raise FileNotFoundError(f"Music file not found: {music}")

    mux_music(montage, music, output, montage_duration)

    manifest = {
        "output": str(output),
        "folder": str(folder),
        "title": args.title,
        "target_duration": args.target_duration,
        "actual_duration": montage_duration,
        "aspect": args.aspect,
        "music": str(music) if music else None,
        "planner": args.planner,
        "planner_details": planner_details,
        "clips": [asdict(c) for c in selected],
        "work_dir": str(work_root),
    }
    manifest_path = output.with_suffix(".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(str(output))
    print(f"Manifest: {manifest_path}", file=sys.stderr)
    if args.keep_work or args.work_dir:
        print(f"Work dir: {work_root}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
