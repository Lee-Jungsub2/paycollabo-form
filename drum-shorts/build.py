"""
드럼 패턴 쇼츠 만들기 — 한 번에 실행

  python3 build.py uk-garage            영상 만들기
  python3 build.py uk-garage --script   대본만 텍스트로 보기
  python3 build.py uk-garage --script-html   장면 캡처가 들어간 대본 확인 화면

1) audio/render_audio.py : 미디 + 원샷 → audio.wav, timeline.json
2) Remotion             : timeline.json → 소리 없는 영상
3) ffmpeg               : 영상 + audio.wav → output/<장르>.mp4 (1080x1920, 30fps, 영상 12Mbps, AAC 320kbps)
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VIDEO = ROOT / "video"

# 클라우드(Claude) 작업 공간에는 브라우저가 미리 설치돼 있음 → 자동으로 사용
if not os.environ.get("REMOTION_BROWSER"):
    import glob
    found = sorted(glob.glob("/opt/pw-browsers/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"))
    if found:
        os.environ["REMOTION_BROWSER"] = found[-1]


def run(cmd, cwd=None):
    print("\n$ " + " ".join(str(c) for c in cmd))
    r = subprocess.run([str(c) for c in cmd], cwd=cwd)
    if r.returncode != 0:
        print("\n[오류] 위 단계에서 실패했어요. 위쪽 메시지를 확인해 주세요.")
        sys.exit(r.returncode)


def make_script_check(genre, gdir, render_dir, out_dir, with_stills=False):
    """대본만 텍스트로 (with_stills=True 면 장면 캡처가 들어간 html)"""
    print("\n시간표 만드는 중…")
    run([sys.executable, ROOT / "audio" / "render_audio.py", gdir, render_dir])
    check = [sys.executable, ROOT / "audio" / "script_check.py", gdir, render_dir / "timeline.json"]
    if not with_stills:
        run(check + [out_dir / f"{genre}_대본.txt"])
        return
    tl = json.loads((render_dir / "timeline.json").read_text(encoding="utf-8"))
    frames = [min(int((sc["start"] + 0.6 * tl["barSec"]) * tl["fps"]), tl["durationInFrames"] - 1)
              for sc in tl["scenes"]]
    stills = out_dir / f".{genre}_stills"
    run(["node", "scripts/stills.mjs", genre, stills, ",".join(map(str, frames))], cwd=VIDEO)
    run(check + [out_dir / f"{genre}_대본확인.html", stills, ",".join(map(str, frames))])
    shutil.rmtree(stills, ignore_errors=True)


def main():
    if len(sys.argv) < 2:
        genres = sorted(p.name for p in (ROOT / "genres").iterdir() if (p / "config.json").exists())
        print("사용법: python3 build.py <장르 폴더 이름>")
        print("가능한 장르: " + ", ".join(genres))
        sys.exit(1)
    genre = sys.argv[1]
    gdir = ROOT / "genres" / genre
    if not (gdir / "config.json").exists():
        print(f"[오류] genres/{genre}/config.json 이 없어요.")
        sys.exit(1)
    if not (VIDEO / "node_modules").exists():
        print("[오류] 처음 한 번 설치가 필요해요:  bash setup.sh")
        sys.exit(1)

    render_dir = VIDEO / "public" / "render" / genre
    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)
    silent = out_dir / f".{genre}_video.mp4"
    final = out_dir / f"{genre}.mp4"

    if "--script" in sys.argv or "--script-html" in sys.argv:
        make_script_check(genre, gdir, render_dir, out_dir, with_stills="--script-html" in sys.argv)
        return

    print("\n[1/3] 오디오 만드는 중…")
    run([sys.executable, ROOT / "audio" / "render_audio.py", gdir, render_dir])

    print("\n[2/3] 화면 만드는 중… (1~3분)")
    # 최종본 규격: 720x1280 설계를 1.5배로 렌더 → 1080x1920, 업로드용 고화질
    cmd = ["npx", "remotion", "render", "DrumShort", silent,
           "--props=" + json.dumps({"genre": genre}), "--muted", "--log=error",
           "--scale=1.5", "--crf=8", "--jpeg-quality=100"]  # 중간본: 거의 무손실
    if os.environ.get("REMOTION_BROWSER"):
        cmd.append("--browser-executable=" + os.environ["REMOTION_BROWSER"])
    run(cmd, cwd=VIDEO)

    print("\n[3/3] 소리와 영상 합치는 중…")
    ffmpeg = ["ffmpeg"] if shutil.which("ffmpeg") else ["npx", "remotion", "ffmpeg"]
    # 업로드용 최종 인코딩: H.264 High, 12Mbps, 표준 색 형식(yuv420p, BT.709), AAC 320kbps
    run(ffmpeg + ["-y", "-v", "error", "-i", silent, "-i", render_dir / "audio.wav",
                  "-map", "0:v", "-map", "1:a",
                  "-vf", "scale=out_range=tv:out_color_matrix=bt709,format=yuv420p",
                  "-c:v", "libx264", "-preset", "slow", "-profile:v", "high",
                  "-b:v", "12M", "-maxrate", "15M", "-bufsize", "24M", "-r", "30", "-g", "60",
                  "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                  "-c:a", "aac", "-b:a", "320k", "-ar", "48000",
                  "-movflags", "+faststart", final], cwd=VIDEO)
    silent.unlink(missing_ok=True)

    print(f"\n완성! → {final}")


if __name__ == "__main__":
    main()
