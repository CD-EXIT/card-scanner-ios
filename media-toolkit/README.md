# media-toolkit

Enhancement and analysis for iPhone photos and short video clips, with a
processing record that survives scrutiny.

Reads what an iPhone actually produces: HEIC/HEIF stills and HEVC `.mov` clips,
plus the ordinary JPG/PNG/MP4 cases.

## Setup

Claude session containers are wiped between sessions. One command restores
everything:

    bash media-toolkit/setup.sh

Installs ffmpeg, ImageMagick, exiftool, libheif, and the Python imaging stack.
Takes about a minute.

## The two modes, and why the difference matters

    evidence   Non-generative. Lanczos resampling and unsharp masking only.
               Every output pixel is derived from input pixels by a published,
               deterministic algorithm. No detail is invented.

    clean      Adds denoising and local contrast correction. These REMOVE real
               detail and substitute an estimate of what was probably there.
               The result looks better. It is no longer a faithful record.

Use `clean` for personal photos. Use `evidence` for anything that might be
offered in a proceeding or shown to an opposing party.

Neither mode uses a neural upscaler. Tools that hallucinate plausible detail
into a blurry image (Real-ESRGAN, Topaz, "AI super resolution", the Enhance
button on most phones) produce pixels that were never in the original. On a
license plate, a face, or a document in the background of a frame, that is
fabricated content. This toolkit will not do it.

## Commands

### inspect
Metadata and hashes. Often the most useful command in the set: capture
timestamps, GPS coordinates, device model, codec, and frame count.

    python3 media-toolkit/mediakit.py inspect IMG_4821.HEIC clip.mov

### image
Upscale and sharpen stills.

    python3 media-toolkit/mediakit.py image IMG_*.HEIC --mode evidence --scale 2
    python3 media-toolkit/mediakit.py image photo.jpg --mode clean --scale 3

Output is PNG (lossless, no generation loss). Original EXIF is carried over.

### video
Upscale and sharpen a clip. Audio is copied bit-for-bit, never re-encoded.

    python3 media-toolkit/mediakit.py video clip.mov --mode evidence --scale 2

### frames
Pull stills out of a clip. Usually more useful than upscaling the whole video,
because what matters is normally one moment, not thirty seconds.

    # the 5 sharpest frames in the clip, upscaled 2x
    python3 media-toolkit/mediakit.py frames clip.mov --sharpest 5 --scale 2

    # 2 frames per second between the 8 and 14 second marks
    python3 media-toolkit/mediakit.py frames clip.mov --fps 2 --start 8 --end 14

`--sharpest` scores every frame by focus (variance of the Laplacian) and keeps
the best. On handheld phone video most frames carry motion blur; this finds the
few that do not.

Filenames encode the source frame number and timestamp:
`frame_000104_t003.467.png` is frame 104, at 3.467 seconds.

## The processing record

Every run writes a stamped `MANIFEST_<mode>_<timestamp>.json` next to the
output. Manifests are never overwritten. Each records:

- SHA-256 and byte count of every input and every output
- the exact filter chain applied, in order, with parameters
- `generative_content: true/false`
- versions of ffmpeg, OpenCV, Pillow, and Python used

Originals are never modified or moved.

If you are asked how an image was processed, the manifest is the answer: the
original hash proves the source is unaltered, and the operation list shows
exactly what was done to produce the derivative.

## Limits

- No GPU here, so large video at high scale factors is slow. A 30-second
  720p clip at 2x takes a few minutes. A minute of 4K will take considerably
  longer.
- `--scale` beyond 2 on video is rarely worth the time. Pull frames instead
  and upscale those.
- Frame extraction reads the whole window sequentially when using
  `--sharpest`, which is the slow path on long clips. Narrow it with
  `--start` and `--end`.
