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

### stack
Multi-frame super resolution. The strongest thing in this toolkit, and the one
to reach for when a clip matters.

    python3 media-toolkit/mediakit.py stack clip.mov --frames 24 --scale 2

A handheld clip records the same scene many times, each frame offset by a
fraction of a pixel from hand tremor. The command scores every frame for focus,
keeps the sharpest, measures each one's sub-pixel offset against the sharpest,
scatters every frame's original samples onto a higher-resolution grid at their
measured positions, rejects samples that disagree with the consensus, and then
deconvolves.

All of it is measured signal. No frame is invented and no detail is guessed.

Useful options:

    --frames 24        how many of the sharpest frames to combine
    --scale 2          output size multiplier
    --start / --end    limit to a time window, in seconds
    --deconv 8         deconvolution iterations (default 8, measured optimum 5-10)
    --motion affine    use if the camera rotated or tilted, not just shook
    --min-corr 0.90    drop frames that align worse than this
    --sigma 2.5        outlier rejection threshold

It writes two files: the stacked result, and the single sharpest frame upscaled
the same amount. Compare them. If they look the same, stacking did not help on
that clip and you should say so rather than assume it did.

**When stacking works:** the camera is roughly still, the subject is roughly
still, and the clip runs long enough to supply frames. A phone held up at a
posted notice, a document, a sign, a parked vehicle.

**When it does not:** the camera pans or the subject moves through the frame.
Alignment fails, frames get rejected, and the output is no better than one
frame. The console tells you how many frames actually aligned. Read it.

#### What stacking measurably buys you

Tested against a known ground-truth image put through a simulated handheld
capture: sub-pixel tremor, lens blur, sensor decimation, read noise, and HEVC
compression. Stacked 24 frames versus the single sharpest frame, both upscaled
2x, measured with SSIM against the original:

    deconvolution     single frame    stacked 24    stacking gain
    none                  0.9719        0.9776        +0.0056
    5 iterations          0.9667        0.9791        +0.0124
    10 iterations         0.9625        0.9766        +0.0141
    15 iterations         0.9542        0.9719        +0.0178

Read the columns, not just the last one. The single frame gets *worse* as
deconvolution increases, because deconvolution amplifies its noise. The stacked
image barely degrades. That is the real benefit: stacking does not just add a
little detail directly, it lowers the noise floor enough that you can deblur
hard without the image falling apart.

Be realistic about the size of the win. It is a genuine improvement and on fine
print it is the difference between legible and not, but it is not the tenfold
leap that "AI enhance" marketing implies. Nothing honest is.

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
- `--scale` beyond 2 is rarely worth it. The detail recoverable from the
  recording runs out; past that you are just making the file bigger. Stacking
  at 2x beats upscaling at 4x.
- `stack` reads the clip three times (score, align, combine) so it is the
  slowest command. Narrow it with `--start` and `--end`.
- Frame extraction reads the whole window sequentially when using
  `--sharpest`, which is the slow path on long clips. Narrow it with
  `--start` and `--end`.
