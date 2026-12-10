"""Assemble les images d'un tournage (plan.json) en une video MP4.

    python3 montage.py DOSSIER SORTIE.mp4

Un fichier par plan (fondu depuis le plan precedent), puis assemblage sans
re-encodage. 1280x720, 30 images/s, sans son.
"""
import json
import os
import pathlib
import subprocess
import sys

dossier = pathlib.Path(sys.argv[1])
sortie = pathlib.Path(sys.argv[2]).resolve()
os.chdir(dossier)
plan = json.load(open("plan.json"))
enc = ["-c:v", "libx264", "-crf", "26", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30"]
F = 0.5
fichiers = []
for i, x in enumerate(plan):
    out, tmp, d = f"scene{i:02d}.mp4", f"scene{i:02d}.tmp.mp4", x["duree"]
    if i == 0:
        cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", "30", "-i", x["image"],
               "-vf", f"format=yuv420p,loop=-1:1,trim=duration={d},fade=in:st=0:d=0.6", *enc, tmp]
    else:
        fc = (f"[0]format=yuv420p,loop=-1:1,trim=duration={F},setpts=PTS-STARTPTS[a];"
              f"[1]format=yuv420p,loop=-1:1,trim=duration={d + F},setpts=PTS-STARTPTS[b];"
              f"[a][b]xfade=transition=fade:duration={F}:offset=0"
              + (f",fade=out:st={d - 0.6}:d=0.6" if i == len(plan) - 1 else "") + "[v]")
        cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", "30", "-i", plan[i - 1]["image"],
               "-framerate", "30", "-i", x["image"], "-filter_complex", fc, "-map", "[v]", *enc, tmp]
    subprocess.run(cmd, check=True)
    os.replace(tmp, out)
    fichiers.append(out)
pathlib.Path("liste.txt").write_text("".join(f"file '{f}'\n" for f in fichiers))
tmp = str(sortie) + ".tmp.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "liste.txt",
                "-c", "copy", "-movflags", "+faststart", tmp], check=True)
os.replace(tmp, sortie)
print("video :", sortie)
