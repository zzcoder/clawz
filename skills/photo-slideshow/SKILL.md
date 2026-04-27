---
name: photo-slideshow
description: >
  Create local photo slideshows, short highlight reels, vertical phone reels, and
  collage posters from a folder of images. Sorts photos by EXIF timestamp when
  available, falls back to file mtime, supports music, transitions, full-image
  framing, smooth motion, 1080p/4K/vertical outputs, and local GPU encoding with ffmpeg.
metadata:
  clawdbot:
    requires:
      bins:
        - ffmpeg
        - ffprobe
        - python3
    os: [linux]
    always: false
---

# Photo Slideshow

Use this skill when the user wants to turn a local photo folder into:

- a full-length slideshow with music
- a short highlight video
- a vertical Reel/Short
- a square or printable collage-style poster

Prefer the bundled scripts instead of rewriting slideshow or poster code.

## Slideshow Tool

```bash
python scripts/photo_slideshow.py --image-dir <photo_folder> --audio-list <audio_list.txt> \
  --title "Event Title" --motion fit --fps 30 --width 1920 --height 1080 \
  --output <output.mp4> --build-dir <build_dir> --encoder h264_nvenc --gpu 0
```

Important options:

| Option | Meaning |
| --- | --- |
| `--image-dir DIR` | Folder of input images. |
| `--audio PATH` | Add one audio file. Repeat for multiple tracks. |
| `--audio-list PATH` | Text file with one audio path per line. |
| `--title TEXT` | Opening title card text. |
| `--motion fit` | Recommended. Shows the full photo, with blurred background and smooth motion. |
| `--motion kenburns` | Cropped full-screen zoom/pan. Use only when cropping is acceptable. |
| `--sample-count N` | Evenly sample N timestamp-sorted photos for highlight cuts. |
| `--max-duration SECONDS` | Cap output duration, useful for highlights/reels. |
| `--width`, `--height` | Output size. Use `1920x1080`, `3840x2160`, or `1080x1920`. |
| `--exclude-pattern GLOB` | Skip generated assets in the source folder, e.g. `*_poster.png`. Repeatable. |
| `--encoder h264_nvenc` | Use NVIDIA GPU encoding when available. |

Examples:

```bash
# 90-second 1080p highlight from photos across the whole event.
python scripts/photo_slideshow.py --image-dir /path/to/photos --audio-list /path/to/audio.txt \
  --title "Earth Day Volunteering 2026 Highlights" --motion fit --fps 30 \
  --width 1920 --height 1080 --sample-count 48 --max-duration 90 \
  --title-duration 4 --transition-duration 0.5 \
  --exclude-pattern "*poster*.png" \
  --output /path/to/highlight_1080p.mp4 --build-dir /tmp/slideshow-highlight \
  --encoder h264_nvenc --gpu 0
```

```bash
# 45-second vertical phone reel.
python scripts/photo_slideshow.py --image-dir /path/to/photos --audio-list /path/to/audio.txt \
  --title "Earth Day Volunteering 2026" --motion fit --fps 30 \
  --width 1080 --height 1920 --sample-count 32 --max-duration 45 \
  --title-duration 2.5 --transition-duration 0.35 \
  --exclude-pattern "*poster*.png" \
  --output /path/to/vertical_reel.mp4 --build-dir /tmp/slideshow-vertical \
  --encoder h264_nvenc --gpu 0
```

```bash
# 4K version. Native 4K composition can be slow; use GPU encoding.
python scripts/photo_slideshow.py --image-dir /path/to/photos --audio-list /path/to/audio.txt \
  --title "Event Title" --motion fit --fps 30 --width 3840 --height 2160 \
  --exclude-pattern "*poster*.png" \
  --output /path/to/slideshow_4k.mp4 --build-dir /tmp/slideshow-4k \
  --encoder h264_nvenc --gpu 0
```

## Poster Tool

```bash
python scripts/photo_collage_poster.py --image-dir <photo_folder> \
  --title "Event Title" --subtitle "Short description" --album-url "<url>" \
  --sample-count 25 --output <poster.png> --pdf-output <poster.pdf> \
  --order-report <poster-image-order.csv>
```

The poster script creates a high-resolution `3300x5100` image by default and a PDF
when `--pdf-output` is provided.

## Workflow

1. Confirm the input photo folder and output location.
2. Use `find` or `rg --files` to count input images. Exclude already-generated PNG
   assets with `--exclude-pattern` when the output folder is also the source folder.
3. Use `--sample-count` and `--max-duration` for highlights and reels.
4. Prefer `--motion fit` when preserving the full image matters.
5. Prefer `h264_nvenc` when available; fall back to `libx264` if NVENC is unavailable.
6. Verify output with `ffprobe` and, when practical, extract 2-3 spot-check frames.
7. Report output path, duration, resolution, selected image count, and any logs/order CSV.

## Notes

- Sorting uses EXIF `DateTimeOriginal`, then other image date tags, then file mtime.
- The slideshow script writes `timestamp-order.csv` and `render-summary.json` in the build directory.
- The scripts run locally and do not upload photos.
