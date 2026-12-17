"""Build the ~2 minute demo video with burned-in subtitles (and a .srt file).

  .venv/bin/python report/slides/video.py

Uses the interface screenshots in img/ and pages of Milestones/milestone3/demo-76.pdf
(rendered with PyMuPDF if available, else the pages already in img/). Needs ffmpeg.
"""

import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "Milestones/milestone3"
IMG = HERE / "img"
FONT = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 40)
SLIDES = {"slide_title": 0, "slide_results": 7, "slide_ablation": 10, "slide_final": 11, "slide_conclusions": 12}

SEGMENTS = [
    ("slide_title", 6, "GameFinder: search Steam games by the experience you describe."),
    ("home", 6, "Type what you want to play, choose a retrieval method and optional filters."),
    ("in1_final", 8, "IN1 “relaxing cozy peaceful no combat” with the final system: Solr and MiniLM rankings fused with RRF."),
    ("in1_final", 7, "Under each result: the description passage closest to the query, so the match can be checked."),
    ("in1_boosted", 10, "Same query, boosted lexical setup: titles with “peace” (Peace, Death!, Kingdom Of Peace) rise."),
    ("in2_passages", 10, "IN2 with passage retrieval: games whose online co-op passage matches the query rank high."),
    ("in2_final", 9, "IN2 with the final system: survival games with online co-op at the top."),
    ("in3_final", 8, "IN3: games set in feudal Japan, found from the store text."),
    ("in4_final", 10, "IN4: Linux, 100+ reviews and 85% positive — the same filters apply to lexical and semantic search."),
    ("slide_results", 11, "Evaluation on 277 judged pairs: fusing simple Solr with the dense ranking gives P@5 1.000 and MAP@10 0.911."),
    ("slide_ablation", 11, "Ablation: the ×3 title weight, not stemming or the phrase boost, explains the boosted losses."),
    ("slide_final", 7, "The interface uses the final fusion by default; every method stays selectable."),
    ("slide_conclusions", 8, "Lexical and semantic rankings make different mistakes, so fusing them works best."),
]


def render_slides():
    try:
        import pymupdf
    except ImportError:
        return
    document = pymupdf.open(OUT / "demo-76.pdf")
    for name, page_number in SLIDES.items():
        page = document[page_number]
        zoom = 1920 / page.rect.width
        page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).save(IMG / f"{name}.png")


def wrap(draw, text, width):
    lines, line = [], ""
    for word in text.split():
        test = (line + " " + word).strip()
        if draw.textlength(test, font=FONT) > width:
            lines.append(line)
            line = word
        else:
            line = test
    return lines + [line]


def frame(image, caption, path):
    img = Image.open(IMG / f"{image}.png").convert("RGB").resize((1920, 1080))
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    lines = wrap(draw, caption, 1700)
    height = 30 + 52 * len(lines)
    draw.rectangle([0, 1080 - height - 30, 1920, 1080], fill=(20, 26, 44, 215))
    for i, line in enumerate(lines):
        width = draw.textlength(line, font=FONT)
        draw.text(((1920 - width) / 2, 1080 - height - 10 + 52 * i), line, font=FONT, fill=(255, 255, 255, 255))
    Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB").save(path)


def stamp(seconds):
    return f"00:{int(seconds) // 60:02d}:{int(seconds) % 60:02d},000"


def main():
    render_slides()
    frames = HERE / ".frames"
    frames.mkdir(exist_ok=True)
    concat, srt, start = [], [], 0
    for n, (image, duration, caption) in enumerate(SEGMENTS, 1):
        path = frames / f"{n:02d}.png"
        frame(image, caption, path)
        concat.append(f"file '{path}'\nduration {duration}\n")
        srt.append(f"{n}\n{stamp(start)} --> {stamp(start + duration)}\n{caption}\n")
        start += duration
    concat.append(f"file '{path}'\n")
    (frames / "concat.txt").write_text("".join(concat))
    (OUT / "video-76.srt").write_text("\n".join(srt))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(frames / "concat.txt"), "-vf", "fps=30,format=yuv420p",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", str(OUT / "video-76.mp4")],
                   check=True)
    print(f"Saved {OUT / 'video-76.mp4'} ({start} s)")


if __name__ == "__main__":
    main()
