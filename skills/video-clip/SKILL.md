---
name: video-clip
display_name: Video Clip
description: >
  Use when the user wants to trim, cut, or extract a specific segment from a video by
  time range — e.g. "cut from 1:30 to 3:00", "trim the first 2 minutes", "extract the
  intro", "clip this scene". Runs locally with ffmpeg, no API key required, instant results.
  Do not use for AI-powered smart highlight extraction or external video-editing services.
version: 1.0.0
metadata:
  clawdbot:
    requires:
      bins:
        - ffmpeg
    emoji: ✂️
    os: [darwin, linux]
    always: false
---

# Video Clip ✂️

> Trim any video to an exact time range — local, instant, no API key needed.

## Overview

**Use this Skill when** the user says:
- "cut from X to Y", "trim from X to Y"
- "extract the first/last N minutes"
- "clip this segment", "get the part between X and Y"
- "remove the intro/outro"
- "I only need the section from 5:00 to 8:30"

**Do NOT** use ffmpeg directly — use this Skill instead.

---

## Tool: Clip

```bash
bash scripts/clip.sh <input> <start> <end_or_+duration> [output]
```

| Parameter | Required | Description |
|-----------|----------|-------------|
| `input` | Yes | Path to source video |
| `start` | Yes | Start time: `HH:MM:SS`, `MM:SS`, or seconds |
| `end_or_+duration` | Yes | End time (same format) **or** `+N` for N seconds from start |
| `output` | No | Output path (default: `<name>_clip.<ext>`) |

**Examples:**

```bash
# Trim 1:30 → 3:00
bash scripts/clip.sh video.mp4 "1:30" "3:00"

# First 2 minutes (120 seconds from start)
bash scripts/clip.sh video.mp4 "0" "+120"

# Extract a scene with custom output name
bash scripts/clip.sh interview.mp4 "5:00" "7:30" highlight.mp4
```

**Output (stdout):** path to the clipped file
**Speed:** near-instant (stream copy, no re-encoding)

---

## Limits

This skill only clips an exact local time range. If the user asks for smart editing,
highlight extraction, or content-aware selection, ask for an exact start and end time
instead of using external upload/API workflows.

---

## Error Reference

| Error | Cause | Fix |
|-------|-------|-----|
| `ffmpeg: command not found` | ffmpeg not installed | Install ffmpeg with the system package manager |
| Output file is empty | Start/end times out of range | Check video duration with `ffprobe input.mp4` |
