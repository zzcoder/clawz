---
name: highlight-video
display_name: Highlight Video
description: >
  Build a local highlight reel from a folder of videos. Finds visually strong moments,
  selects or downloads music, trims selected clips to the music or target duration,
  and renders a final MP4 with ffmpeg. Uses local heuristics by default; no cloud API key.
version: 1.0.0
metadata:
  clawdbot:
    requires:
      bins:
        - ffmpeg
        - ffprobe
    emoji: 🎞️
    os: [linux]
    always: false
---

# Highlight Video

Use this skill when the user wants to create a highlight reel from one or more local
videos, especially a folder of phone/camera clips.

Examples:

```bash
python scripts/highlight_video.py /mnt/synology-drive/upload/trip \
  --planner openclaw \
  --music-search "upbeat travel montage music" \
  --title "Weekend Trip" \
  --output /mnt/synology-drive/upload/trip-highlight.mp4
```

```bash
python scripts/highlight_video.py /home/zhihongz/Videos/game-clips \
  --music-file /home/zhihongz/Music/song.mp3 \
  --target-duration 45 \
  --aspect 16:9
```

```bash
python scripts/highlight_video.py /path/to/videos \
  --music-url "https://example.com/music-or-video-url" \
  --recursive \
  --clip-length 4 \
  --target-duration 60
```

## Tool

```bash
python scripts/highlight_video.py <video_folder> [options]
```

Important options:

| Option | Meaning |
| --- | --- |
| `--music-search QUERY` | Use yt-dlp search and download the first audio result. |
| `--music-url URL` | Download audio from a provided URL with yt-dlp. |
| `--music-file PATH` | Use a local music file. |
| `--music-dir PATH` | Pick a local music file, preferring duration near `--target-duration`. |
| `--target-duration SECONDS` | Desired output length. If omitted and music is present, use music length. |
| `--aspect 9:16|16:9|1:1` | Output crop/aspect. Default is vertical `9:16`. |
| `--title TEXT` | Add an opening title card before the highlights. |
| `--title-duration SECONDS` | Title card duration. Default `2.5`. |
| `--planner openclaw` | Ask OpenClaw's configured ChatGPT/Codex backend to select cuts/title/music from candidate metadata. |
| `--planner-model PROVIDER/MODEL` | Optional model override for the OpenClaw planner. |
| `--recursive` | Search subfolders. |
| `--work-dir PATH` | Keep intermediate clips and downloaded music there. |

## Behavior

The script:

- Scans video files in the folder.
- Scores candidate windows using motion, sharpness, exposure, saturation, and faces.
- Selects non-overlapping clips until it reaches the target/music duration.
- With `--planner openclaw`, sends candidate metadata to OpenClaw's configured backend
  so ChatGPT/Codex can choose cuts, title, and a music search phrase. This uses the
  existing OpenClaw model connection, not `OPENAI_API_KEY`.
- Optionally renders an opening title card.
- Re-encodes clips to a common resolution and concatenates them.
- Adds downloaded or local music, fading the end.
- Writes a JSON manifest next to the output for review.

Do not synthesize fallback "music" with FFmpeg tone/noise sources such as `sine`,
`aevalsrc`, `anoisesrc`, or `anullsrc`. If no real music is available, either use
`--music-dir`, `--music-file`, `--music-search`, or produce a silent reel.

## Notes

This is local visual scoring, not full semantic understanding. It works well for obvious
motion/action/people clips. For dialogue-aware highlights, combine it with a transcript
or use the installed `/home/zhihongz/video-analysis/analyze-video.sh` utility to inspect
the generated reel or source clips.

`--planner openclaw` currently sends only candidate metadata, not full video frames, to
the backend. The local scoring pass still does the heavy media analysis.
