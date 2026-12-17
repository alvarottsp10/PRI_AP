"""Demo video: burn English subtitles into the screen recording (~/Desktop/video_pri.mov),
cut at 3:25, and write Milestones/milestone3/video-76.mp4 and .srt.

  .venv/bin/python report/slides/demo_video.py

This replaces the slide-based video made by video.py.
"""
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

SRC = Path.home() / "Desktop/video_pri.mov"
OUT = Path("/Users/alvarottsp_10/Desktop/FEUP/PRI/PRI2026/Milestones/milestone3")
SUBS = Path(__file__).parent / ".frames" / "subs"
W, H, END = 1920, 1246, 205

LINES = [
    (0, 8, "GameFinder: search Steam games by describing the experience you want."),
    (8, 20, "IN1, relaxing games without combat. Query: “relaxing cozy peaceful no combat”."),
    (20, 25, "Method: the final system, Solr (simple setup) and MiniLM semantic search fused with RRF."),
    (25, 33, "Top results: Relaxing Simulator, COZY MOVING DAY, Cozy Home, all relevant."),
    (33, 44, "Under each game: the part of the description closest to the query, so the match can be checked."),
    (44, 52, "Same query with the boosted Solr setup (more fields, name weight ×3)."),
    (52, 68, "Cozy Desktop, Peace, Death! and Kingdom Of Peace rise: their names share one query word."),
    (68, 88, "IN2, cooperative survival. Query: “co-op survival crafting base building friends”."),
    (88, 95, "Method: semantic search on description passages (each game scored by its best passage)."),
    (95, 106, "Eden Crafters is first: its passage about online co-op matches the need."),
    (106, 111, "Back to the final system (simple + dense fusion)."),
    (111, 120, "Base Craft, Rem Survival, DeadPoly: survival games with online co-op."),
    (120, 143, "IN3, games set in feudal Japan. Query: “samurai feudal japan shogun ninja”."),
    (143, 152, "Ninja Village, Sengoku, Sword of the Samurai: all set in feudal Japan."),
    (152, 172, "IN4, good horror games for Linux. Query: “psychological horror atmosphere fear”."),
    (172, 180, "Without filters, all 142,127 games are searched."),
    (180, 191, "Filters: Linux, at least 100 reviews and 85% positive, for both Solr and semantic search."),
    (191, 205, "2,250 games pass the filters: Fear the Spotlight, Layers of Fear (2016), IMMURE, Alien: Isolation."),
]

font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 38)
SUBS.mkdir(parents=True, exist_ok=True)
inputs, chain = [], []
for i, (start, end, text) in enumerate(LINES):
    box = font.getbbox(text)
    tw, th = box[2] - box[0], box[3] - box[1]
    img = Image.new("RGBA", (tw + 56, th + 36), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, img.width - 1, img.height - 1), 12, fill=(20, 26, 44, 225))
    ImageDraw.Draw(img).text((28, 18 - box[1]), text, font=font, fill="white")
    path = SUBS / f"s{i:02d}.png"
    img.save(path)
    inputs += ["-i", str(path)]
    src = "[base]" if i == 0 else f"[v{i - 1}]"
    chain.append(f"{src}[{i + 1}:v]overlay=x=(W-w)/2:y=H-h-40:enable='between(t,{start},{end - 0.01})'[v{i}]")

graph = f"[0:v]fps=30,scale={W}:{H}:flags=lanczos,setsar=1[base];" + ";".join(chain)
subprocess.run(["ffmpeg", "-y", "-v", "error", "-t", str(END), "-i", str(SRC), *inputs,
                "-filter_complex", graph, "-map", f"[v{len(LINES) - 1}]", "-an",
                "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(OUT / "video-76.mp4")], check=True)

def stamp(seconds):
    return f"00:{seconds // 60:02d}:{seconds % 60:02d},000"
(OUT / "video-76.srt").write_text("\n".join(
    f"{i + 1}\n{stamp(s)} --> {stamp(e)}\n{t}\n" for i, (s, e, t) in enumerate(LINES)), encoding="utf-8")
print("done")
