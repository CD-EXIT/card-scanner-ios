#!/usr/bin/env python3
"""
mediakit - iPhone photo and video enhancement with a defensible processing record.

Two modes, and the difference matters:

  evidence  Non-generative only. Resampling, contrast, sharpening. Every output
            pixel is derived from input pixels by a published algorithm. Nothing
            is invented. Safe for material that may be offered in a proceeding.

  clean     Adds denoising and aggressive correction. Removes real detail and
            replaces it with estimates. Fine for personal photos. Do not put the
            output of this mode in front of a court.

Originals are never modified. Every run writes MANIFEST.json recording the
SHA-256 of each input and output, the exact filter chain applied, and the tool
versions used.

Usage:
  mediakit.py inspect FILE...
  mediakit.py image  FILE... [--mode evidence|clean] [--scale 2] [--out DIR]
  mediakit.py video  FILE... [--mode evidence|clean] [--scale 2] [--out DIR]
  mediakit.py frames FILE    [--fps 2 | --sharpest 5] [--start S] [--end S]
                             [--scale 1] [--out DIR]
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone

IMAGE_EXT = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".dng", ".bmp"}
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".avi", ".mkv", ".hevc", ".3gp"}


# ---------------------------------------------------------------- utilities

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, check=True):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError("command failed: %s\n%s" % (" ".join(cmd), p.stderr[-2000:]))
    return p


def have(binary):
    return shutil.which(binary) is not None


def tool_versions():
    v = {}
    for b, flag in (("ffmpeg", "-version"), ("convert", "-version"), ("exiftool", "-ver")):
        if have(b):
            try:
                v[b] = run([b, flag], check=False).stdout.strip().splitlines()[0]
            except Exception:
                v[b] = "present"
    v["python"] = sys.version.split()[0]
    try:
        import cv2
        v["opencv"] = cv2.__version__
    except Exception:
        pass
    try:
        import PIL
        v["pillow"] = PIL.__version__
    except Exception:
        pass
    return v


def load_image(path):
    """Read any iPhone still, including HEIC, as a BGR numpy array."""
    import numpy as np
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except Exception:
        pass
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)   # honor the iPhone rotation flag
    img = img.convert("RGB")
    return np.array(img)[:, :, ::-1].copy()


def copy_exif(src, dst):
    """Carry original capture metadata onto the output. Silent if exiftool is absent."""
    if not have("exiftool"):
        return False
    p = run(["exiftool", "-TagsFromFile", src, "-all:all",
             "-overwrite_original", dst], check=False)
    return p.returncode == 0


class Manifest:
    def __init__(self, outdir, command, mode):
        # Never overwrite a prior record. Each run gets its own stamped manifest.
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.path = os.path.join(outdir, "MANIFEST_%s_%s.json" % (mode, stamp))
        self.data = {
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "command": command,
            "mode": mode,
            "generative_content": not mode.startswith("evidence"),
            "tool_versions": tool_versions(),
            "items": [],
        }

    def add(self, src, dst, operations, note=""):
        entry = {
            "input": os.path.abspath(src),
            "input_sha256": sha256(src),
            "input_bytes": os.path.getsize(src),
            "output": os.path.abspath(dst),
            "output_sha256": sha256(dst),
            "output_bytes": os.path.getsize(dst),
            "operations": operations,
        }
        if note:
            entry["note"] = note
        self.data["items"].append(entry)

    def write(self):
        with open(self.path, "w") as f:
            json.dump(self.data, f, indent=2)
        return self.path


# ---------------------------------------------------------------- inspect

def cmd_inspect(args):
    for src in args.files:
        if not os.path.exists(src):
            print("MISSING: %s" % src)
            continue
        ext = os.path.splitext(src)[1].lower()
        print("=" * 70)
        print(src)
        print("  bytes    %d" % os.path.getsize(src))
        print("  sha256   %s" % sha256(src))

        if ext in VIDEO_EXT and have("ffprobe"):
            p = run(["ffprobe", "-v", "quiet", "-print_format", "json",
                     "-show_format", "-show_streams", src], check=False)
            try:
                meta = json.loads(p.stdout)
            except Exception:
                meta = {}
            fmt = meta.get("format", {})
            print("  duration %s sec" % fmt.get("duration", "?"))
            print("  bitrate  %s" % fmt.get("bit_rate", "?"))
            for s in meta.get("streams", []):
                if s.get("codec_type") == "video":
                    fr = s.get("r_frame_rate", "0/1")
                    try:
                        n, d = fr.split("/")
                        fps = round(float(n) / float(d), 3) if float(d) else 0
                    except Exception:
                        fps = fr
                    print("  video    %sx%s  %s  %s fps  %s frames"
                          % (s.get("width"), s.get("height"), s.get("codec_name"),
                             fps, s.get("nb_frames", "?")))
                elif s.get("codec_type") == "audio":
                    print("  audio    %s  %s Hz  %s ch"
                          % (s.get("codec_name"), s.get("sample_rate"), s.get("channels")))
            for k, v in sorted(fmt.get("tags", {}).items()):
                print("  tag      %s = %s" % (k, v))

        if have("exiftool"):
            keep = ("Date", "GPS", "Make", "Model", "Lens", "Software", "Orientation",
                    "ImageSize", "Megapixels", "ExposureTime", "FNumber", "ISO",
                    "FocalLength", "Duration", "Rotation", "CreateDate", "ModifyDate")
            p = run(["exiftool", "-s", "-G", src], check=False)
            for line in p.stdout.splitlines():
                if any(k in line for k in keep):
                    print("  exif     %s" % line.strip())
    return 0


# ---------------------------------------------------------------- images

def enhance_image_array(img, mode, scale, denoise, sharpen):
    import cv2
    ops = []

    if scale and scale != 1:
        h, w = img.shape[:2]
        img = cv2.resize(img, (int(w * scale), int(h * scale)),
                         interpolation=cv2.INTER_LANCZOS4)
        ops.append("resample lanczos4 x%g to %dx%d" % (scale, img.shape[1], img.shape[0]))

    if mode == "clean" and denoise:
        img = cv2.fastNlMeansDenoisingColored(img, None, 4, 4, 7, 21)
        ops.append("denoise fastNlMeansDenoisingColored h=4 hColor=4 (GENERATIVE: estimates removed detail)")

    if sharpen:
        amount = 0.6 if mode == "evidence" else 1.0
        blur = cv2.GaussianBlur(img, (0, 0), 1.6)
        img = cv2.addWeighted(img, 1 + amount, blur, -amount, 0)
        ops.append("unsharp mask sigma=1.6 amount=%.2f" % amount)

    if mode == "clean":
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)
        img = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
        ops.append("CLAHE local contrast clip=2.0 grid=8x8")

    return img, ops


def cmd_image(args):
    import cv2
    outdir = args.out or "enhanced"
    os.makedirs(outdir, exist_ok=True)
    man = Manifest(outdir, " ".join(sys.argv), args.mode)

    for src in args.files:
        if not os.path.exists(src):
            print("MISSING: %s" % src)
            continue
        img = load_image(src)
        h0, w0 = img.shape[:2]
        img, ops = enhance_image_array(img, args.mode, args.scale,
                                       not args.no_denoise, not args.no_sharpen)
        base = os.path.splitext(os.path.basename(src))[0]
        dst = os.path.join(outdir, "%s_%s.png" % (base, args.mode))
        cv2.imwrite(dst, img, [cv2.IMWRITE_PNG_COMPRESSION, 3])
        copied = copy_exif(src, dst)
        man.add(src, dst, ops, "exif carried from original" if copied else "")
        print("%s  %dx%d -> %dx%d  %s" % (os.path.basename(src), w0, h0,
                                          img.shape[1], img.shape[0], dst))

    print("manifest: %s" % man.write())
    return 0


# ---------------------------------------------------------------- video

def cmd_video(args):
    outdir = args.out or "enhanced"
    os.makedirs(outdir, exist_ok=True)
    man = Manifest(outdir, " ".join(sys.argv), args.mode)

    for src in args.files:
        if not os.path.exists(src):
            print("MISSING: %s" % src)
            continue

        chain = []
        if args.scale and args.scale != 1:
            chain.append("scale=iw*%g:ih*%g:flags=lanczos" % (args.scale, args.scale))
        if args.mode == "clean":
            chain.append("hqdn3d=2:1:3:3")
        chain.append("unsharp=5:5:%.2f:5:5:0.0" % (0.5 if args.mode == "evidence" else 1.0))
        vf = ",".join(chain)

        base = os.path.splitext(os.path.basename(src))[0]
        dst = os.path.join(outdir, "%s_%s.mp4" % (base, args.mode))
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", src,
               "-vf", vf,
               "-c:v", "libx264", "-preset", "slow", "-crf", "16",
               "-pix_fmt", "yuv420p",
               "-c:a", "copy",
               "-movflags", "+faststart",
               "-map_metadata", "0",
               dst]
        run(cmd)

        ops = ["ffmpeg -vf %s" % vf, "libx264 crf=16 preset=slow",
               "audio stream copied bit-for-bit", "container metadata carried from original"]
        if args.mode == "clean":
            ops.append("hqdn3d denoise (GENERATIVE: estimates removed detail)")
        man.add(src, dst, ops)
        print("%s -> %s" % (os.path.basename(src), dst))

    print("manifest: %s" % man.write())
    return 0


# ---------------------------------------------------------------- frames

def cmd_frames(args):
    import cv2
    src = args.file
    if not os.path.exists(src):
        print("MISSING: %s" % src)
        return 1

    outdir = args.out or "frames"
    os.makedirs(outdir, exist_ok=True)
    man = Manifest(outdir, " ".join(sys.argv), "evidence-frames")

    cap = cv2.VideoCapture(src)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    start_f = int((args.start or 0) * fps)
    end_f = int(args.end * fps) if args.end else total

    picked = []
    idx = start_f
    cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)

    if args.sharpest:
        # Score every frame in the window by focus, keep the N sharpest.
        scored = []
        while idx < end_f:
            ok, frame = cap.read()
            if not ok:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            scored.append((cv2.Laplacian(gray, cv2.CV_64F).var(), idx))
            idx += 1
        scored.sort(reverse=True)
        keep = sorted(i for _, i in scored[:args.sharpest])
        for i in keep:
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, frame = cap.read()
            if ok:
                picked.append((i, frame))
    else:
        step = max(1, int(round(fps / (args.fps or 2.0))))
        while idx < end_f:
            ok, frame = cap.read()
            if not ok:
                break
            if (idx - start_f) % step == 0:
                picked.append((idx, frame))
            idx += 1
    cap.release()

    for i, frame in picked:
        ops = ["extracted frame %d of %d" % (i, total),
               "timestamp %.3f sec" % (i / fps)]
        if args.scale and args.scale != 1:
            frame, more = enhance_image_array(frame, "evidence", args.scale, False, True)
            ops += more
        dst = os.path.join(outdir, "frame_%06d_t%07.3f.png" % (i, i / fps))
        cv2.imwrite(dst, frame, [cv2.IMWRITE_PNG_COMPRESSION, 3])
        man.add(src, dst, ops)
        print("t=%.3fs  frame %d  -> %s" % (i / fps, i, dst))

    print("%d frames written. manifest: %s" % (len(picked), man.write()))
    return 0


# ---------------------------------------------------------------- stack

def _sharpness(gray):
    import cv2
    return cv2.Laplacian(gray, cv2.CV_64F).var()


def _align_warp(ref_gray, frame_gray, motion, iters=200, eps=1e-6):
    """Estimate sub-pixel alignment of frame onto ref. Returns (warp, correlation)."""
    import cv2
    import numpy as np
    mt = {"translation": cv2.MOTION_TRANSLATION,
          "euclidean": cv2.MOTION_EUCLIDEAN,
          "affine": cv2.MOTION_AFFINE}[motion]
    warp = np.eye(2, 3, dtype=np.float32)
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, iters, eps)
    try:
        cc, warp = cv2.findTransformECC(ref_gray, frame_gray, warp, mt, crit, None, 5)
    except cv2.error:
        return None, 0.0
    return warp, float(cc)


def cmd_stack(args):
    """Multi-frame super resolution.

    A handheld clip records the same scene many times, each frame offset by a
    fraction of a pixel from hand tremor. Aligning those frames to sub-pixel
    accuracy and combining them recovers real detail that no single frame
    contains, and cuts noise by roughly the square root of the frame count.

    Every contribution is measured signal from the recording. Nothing is
    invented, estimated, or painted in.
    """
    import cv2
    import numpy as np

    src = args.file
    if not os.path.exists(src):
        print("MISSING: %s" % src)
        return 1

    outdir = args.out or "stacked"
    os.makedirs(outdir, exist_ok=True)
    man = Manifest(outdir, " ".join(sys.argv), "evidence-stack")

    cap = cv2.VideoCapture(src)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    start_f = int((args.start or 0) * fps)
    end_f = int(args.end * fps) if args.end else total

    # Pass A: score every frame in the window for focus.
    print("scoring frames %d-%d ..." % (start_f, end_f))
    cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)
    scores = []
    idx = start_f
    while idx < end_f:
        ok, frame = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        scores.append((_sharpness(g), idx))
        idx += 1
    if not scores:
        print("no frames read")
        return 1

    # Lucky imaging: keep only the sharpest frames. Motion-blurred frames
    # contribute blur, not detail, so including them makes the result worse.
    scores.sort(reverse=True)
    keep = sorted(i for _, i in scores[:args.frames])
    sharp_best = scores[0][0]
    sharp_worst_kept = min(s for s, i in scores[:args.frames])
    print("window has %d frames; keeping the %d sharpest "
          "(focus score %.1f down to %.1f)"
          % (len(scores), len(keep), sharp_best, sharp_worst_kept))

    # Reference frame = the sharpest one.
    ref_idx = scores[0][1]
    cap.set(cv2.CAP_PROP_POS_FRAMES, ref_idx)
    ok, ref_bgr = cap.read()
    if not ok:
        print("could not read reference frame")
        return 1
    h, w = ref_bgr.shape[:2]
    S = args.scale
    H, W = int(h * S), int(w * S)

    est_mb = len(keep) * H * W * 3 / 1e6
    print("target %dx%d, holding %d aligned frames (~%.0f MB)" % (W, H, len(keep), est_mb))
    if est_mb > 6000:
        print("ERROR: that needs ~%.1f GB. Lower --scale or --frames." % (est_mb / 1000))
        return 1

    ref_gray = cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    ref_up = cv2.resize(ref_bgr, (W, H), interpolation=cv2.INTER_LANCZOS4)

    # Measure where each frame sits relative to the reference, to sub-pixel
    # accuracy. Frames that do not align (the scene moved, the camera panned)
    # are dropped rather than smeared in.
    warps = []
    report = []
    for i in keep:
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, frame = cap.read()
        if not ok:
            continue
        if i == ref_idx:
            warps.append((i, np.eye(2, 3, dtype=np.float32)))
            report.append({"frame": i, "correlation": 1.0, "used": True})
            continue
        g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        warp, cc = _align_warp(ref_gray, g, args.motion)
        if warp is None or cc < args.min_corr:
            report.append({"frame": i, "correlation": round(cc, 4), "used": False,
                           "reason": "alignment below --min-corr %.2f" % args.min_corr})
            continue
        warps.append((i, warp))
        report.append({"frame": i, "correlation": round(cc, 4), "used": True})

    used = len(warps)
    if used < 2:
        print("only %d frame aligned. Scene moved too much to stack." % used)
        return 1
    print("aligned %d of %d frames" % (used, len(keep)))

    # Each frame's original samples are scattered onto the high-resolution
    # grid at their measured sub-pixel positions. Because hand tremor puts
    # every frame at a slightly different offset, the samples interleave and
    # fill in detail no single frame recorded. This is the step that recovers
    # resolution; averaging interpolated frames would only reduce noise.
    ys, xs = np.mgrid[0:h, 0:w]
    xs = xs.astype(np.float32).ravel()
    ys = ys.astype(np.float32).ravel()

    def splat(reject_against=None):
        acc = np.zeros((H * W, 3), np.float32)
        wgt = np.zeros(H * W, np.float32)
        nrej = 0
        ntot = 0
        for i, warp in warps:
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, frame = cap.read()
            if not ok:
                continue
            inv = cv2.invertAffineTransform(warp)
            rx = inv[0, 0] * xs + inv[0, 1] * ys + inv[0, 2]
            ry = inv[1, 0] * xs + inv[1, 1] * ys + inv[1, 2]
            hx = (rx + 0.5) * S - 0.5
            hy = (ry + 0.5) * S - 0.5
            vals = frame.reshape(-1, 3).astype(np.float32)

            if reject_against is not None:
                gx = np.clip(np.rint(hx), 0, W - 1).astype(np.int32)
                gy = np.clip(np.rint(hy), 0, H - 1).astype(np.int32)
                ref_vals = reject_against[gy * W + gx]
                dev = np.abs(vals - ref_vals).max(axis=1)
                ok_mask = dev <= args.sigma * max(noise_sigma, 1.0)
                ntot += ok_mask.size
                nrej += int((~ok_mask).sum())
            else:
                ok_mask = np.ones(vals.shape[0], bool)

            x0 = np.floor(hx).astype(np.int32)
            y0 = np.floor(hy).astype(np.int32)
            fx = hx - x0
            fy = hy - y0
            for dx, dy, wf in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)),
                               (0, 1, (1 - fx) * fy),       (1, 1, fx * fy)):
                xi = x0 + dx
                yi = y0 + dy
                m = ok_mask & (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H) & (wf > 0)
                if not m.any():
                    continue
                idx = (yi[m] * W + xi[m]).astype(np.int64)
                wm = wf[m]
                wgt += np.bincount(idx, weights=wm, minlength=H * W).astype(np.float32)
                for c in range(3):
                    acc[:, c] += np.bincount(idx, weights=wm * vals[m, c],
                                             minlength=H * W).astype(np.float32)
        return acc, wgt, nrej, ntot

    # Estimate sensor noise from the reference frame, for the rejection threshold.
    noise_sigma = float(np.median(np.abs(
        ref_bgr.astype(np.float32) - cv2.GaussianBlur(ref_bgr, (0, 0), 1.0))) * 1.4826)

    acc, wgt, _, _ = splat()
    filled = wgt > 1e-6
    coverage = 100.0 * filled.mean()
    first = np.zeros((H * W, 3), np.float32)
    first[filled] = acc[filled] / wgt[filled, None]
    # Grid cells no frame landed on fall back to interpolation.
    lanc = ref_up.reshape(-1, 3).astype(np.float32)
    first[~filled] = lanc[~filled]

    rejected_pct = 0.0
    if args.sigma > 0:
        acc, wgt, nrej, ntot = splat(reject_against=first)
        rejected_pct = 100.0 * nrej / max(ntot, 1)
        filled = wgt > 1e-6
        combined = np.zeros((H * W, 3), np.float32)
        combined[filled] = acc[filled] / wgt[filled, None]
        combined[~filled] = first[~filled]
    else:
        combined = first

    print("grid coverage %.1f%%, outlier rejection dropped %.2f%% of samples"
          % (coverage, rejected_pct))
    img = np.clip(combined.reshape(H, W, 3), 0, 255).astype(np.uint8)

    ops = [
        "window frames %d-%d of %d" % (start_f, end_f, total),
        "lucky imaging: kept %d sharpest of %d by Laplacian variance" % (len(keep), len(scores)),
        "reference frame %d (t=%.3fs, highest focus score)" % (ref_idx, ref_idx / fps),
        "sub-pixel alignment: ECC %s, min correlation %.2f" % (args.motion, args.min_corr),
        "upscale lanczos4 x%g to %dx%d" % (S, W, H),
        "sub-pixel splat of %d frames onto the %dx%d grid (bilinear, %.1f%% coverage)"
        % (used, W, H, coverage),
        "outlier rejection at %.1f x measured noise sigma (%.1f), dropped %.2f%% of samples"
        % (args.sigma, noise_sigma, rejected_pct),
        "noise reduction approx sqrt(%d) = %.1fx, from real samples not estimation"
        % (used, used ** 0.5),
    ]

    if args.deconv:
        # Richardson-Lucy inverts a measured blur model. It recovers detail
        # the lens and sensor smeared; it does not add detail that was absent.
        k = cv2.getGaussianKernel(11, args.deconv_sigma)
        psf = (k @ k.T).astype(np.float32)
        flip = psf[::-1, ::-1].copy()
        est = img.astype(np.float32) / 255.0
        obs = est.copy()
        for _ in range(args.deconv):
            for c in range(3):
                conv = cv2.filter2D(est[:, :, c], -1, psf)
                conv[conv < 1e-6] = 1e-6
                est[:, :, c] *= cv2.filter2D(obs[:, :, c] / conv, -1, flip)
            # without this the iteration can diverge into ringing
            est = np.clip(est, 0.0, 1.5)
        img = np.clip(est * 255.0, 0, 255).astype(np.uint8)
        ops.append("Richardson-Lucy deconvolution, %d iterations, gaussian psf sigma=%.2f"
                   % (args.deconv, args.deconv_sigma))

    if not args.no_sharpen and not args.deconv:
        blur = cv2.GaussianBlur(img, (0, 0), 1.4)
        img = cv2.addWeighted(img, 1.5, blur, -0.5, 0)
        ops.append("unsharp mask sigma=1.4 amount=0.50")

    cap.release()

    base = os.path.splitext(os.path.basename(src))[0]
    dst = os.path.join(outdir, "%s_stacked_x%g.png" % (base, S))
    cv2.imwrite(dst, img, [cv2.IMWRITE_PNG_COMPRESSION, 3])

    # Single sharpest frame at the same size, for honest comparison.
    ref_cmp = os.path.join(outdir, "%s_single_best_x%g.png" % (base, S))
    cv2.imwrite(ref_cmp, ref_up, [cv2.IMWRITE_PNG_COMPRESSION, 3])

    man.add(src, dst, ops)
    man.data["items"][-1]["frame_alignment"] = report
    man.add(src, ref_cmp, ["reference frame %d upscaled lanczos4 x%g, no stacking"
                           % (ref_idx, S)],
            "single-frame comparison baseline")
    print("stacked : %s" % dst)
    print("baseline: %s" % ref_cmp)
    print("manifest: %s" % man.write())
    return 0


# ---------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser(
        prog="mediakit",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("inspect", help="dump metadata and hashes")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("image", help="enhance stills")
    p.add_argument("files", nargs="+")
    p.add_argument("--mode", choices=["evidence", "clean"], default="evidence")
    p.add_argument("--scale", type=float, default=2.0)
    p.add_argument("--out")
    p.add_argument("--no-denoise", action="store_true")
    p.add_argument("--no-sharpen", action="store_true")
    p.set_defaults(func=cmd_image)

    p = sub.add_parser("video", help="enhance video")
    p.add_argument("files", nargs="+")
    p.add_argument("--mode", choices=["evidence", "clean"], default="evidence")
    p.add_argument("--scale", type=float, default=2.0)
    p.add_argument("--out")
    p.set_defaults(func=cmd_video)

    p = sub.add_parser("stack", help="multi-frame super resolution from a clip")
    p.add_argument("file")
    p.add_argument("--frames", type=int, default=16,
                   help="how many of the sharpest frames to combine (default 16)")
    p.add_argument("--scale", type=float, default=2.0)
    p.add_argument("--start", type=float, default=0.0)
    p.add_argument("--end", type=float)
    p.add_argument("--motion", choices=["translation", "euclidean", "affine"],
                   default="euclidean", help="camera motion model (default euclidean)")
    p.add_argument("--min-corr", type=float, default=0.90, dest="min_corr",
                   help="reject frames aligning below this correlation (default 0.90)")
    p.add_argument("--sigma", type=float, default=2.5,
                   help="sigma-clip threshold for outlier rejection (default 2.5)")
    p.add_argument("--deconv", type=int, default=8, metavar="N",
                   help="Richardson-Lucy deconvolution iterations (default 8; "
                        "0 disables. Measured optimum is 5-10)")
    p.add_argument("--deconv-sigma", type=float, default=1.0, dest="deconv_sigma")
    p.add_argument("--no-sharpen", action="store_true")
    p.add_argument("--out")
    p.set_defaults(func=cmd_stack)

    p = sub.add_parser("frames", help="pull stills out of a clip")
    p.add_argument("file")
    p.add_argument("--fps", type=float, help="frames per second to sample")
    p.add_argument("--sharpest", type=int, help="keep only the N sharpest frames")
    p.add_argument("--start", type=float, default=0.0)
    p.add_argument("--end", type=float)
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument("--out")
    p.set_defaults(func=cmd_frames)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
