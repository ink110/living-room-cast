import os
import pathlib
import shutil

ffmpeg = next(
    (
        str(p)
        for p in (
            pathlib.Path.home() / ".local/bin/ffmpeg",
            pathlib.Path("/opt/homebrew/bin/ffmpeg"),
            pathlib.Path("/usr/local/bin/ffmpeg"),
        )
        if p.is_file() and os.access(p, os.X_OK)
    ),
    shutil.which("ffmpeg"),
)


def encoder(small=False):
    w, h, bps, limit, buf = (
        (1280, 720, 4800, 3900, 1800) if small else (1920, 1080, 7800, 6500, 3000)
    )
    vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=bicubic,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    metrics = bool(os.getenv("CAST_METRICS"))
    if metrics:
        vf = "showinfo=checksum=0," + vf
    return bps * 125, [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "info" if metrics else "error",
        "-nostats",
        "-stats_period",
        "1",
        "-progress",
        "pipe:2",
        "-analyzeduration",
        "380000",
        "-probesize",
        "1300000",
        "-threads",
        "6",
        "-f",
        "webm",
        "-i",
        "pipe:0",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-vf",
        vf,
        "-pix_fmt",
        "yuv420p",
        "-fps_mode:v",
        "cfr",
        "-r:v",
        "60",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-tune",
        "zerolatency",
        "-threads",
        "6",
        "-crf",
        "18",
        "-profile:v",
        "high",
        "-level:v",
        "3.2" if small else "4.2",
        "-maxrate",
        str(limit) + "k",
        "-bufsize",
        str(buf) + "k",
        "-x264-params",
        "force-cfr=1:nal-hrd=vbr:scenecut=0:open-gop=0",
        "-g",
        "60",
        "-bf",
        "0",
        "-af",
        "aresample=async=1000,asetpts=STARTPTS+N/SR/TB",
        "-ac",
        "2",
        "-ar",
        "48000",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-muxdelay",
        "0.65",
        "-mpegts_flags",
        "+resend_headers",
        "-muxrate",
        str(bps) + "k",
        "-pcr_period",
        "20",
        "-flush_packets",
        "1",
        "-f",
        "mpegts",
        "pipe:1",
    ]
