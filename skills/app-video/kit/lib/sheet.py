"""A contact sheet, every picture with its frame and its beat: sheet.py <out.jpg> <columns> <width> <frames per beat> <video | -> <frames or png files ...>"""
import sys, os, subprocess
from PIL import Image, ImageDraw, ImageFont
out, cols, w, per, video = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
h = w * 9 // 16
if video == '-':
    pics = [(int(os.path.basename(p)[:5]), Image.open(p).convert('RGB').resize((w, h), Image.LANCZOS)) for p in sys.argv[6:]]
else:
    want = sorted({int(a) for a in sys.argv[6:]}); pics = []
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', video, '-vf', 'scale=%d:%d:flags=area' % (w, h), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-frames:v', str(want[-1] + 1), '-'], stdout=subprocess.PIPE)
    for f in range(want[-1] + 1):
        b = p.stdout.read(w * h * 3)
        if len(b) < w * h * 3: break
        if f in want: pics.append((f, Image.frombytes('RGB', (w, h), b)))
    p.stdout.close(); p.terminate()
if not pics: sys.exit('no pictures in ' + video)
rows = -(-len(pics) // cols); top = 18; S = Image.new('RGB', (cols * (w + 4), rows * (h + top + 4)), (46, 46, 52)); d = ImageDraw.Draw(S); font = ImageFont.load_default(13)
for i, (f, im) in enumerate(pics):
    x, y = i % cols * (w + 4), i // cols * (h + top + 4); d.text((x + 4, y + 1), 'frame %d   beat %.2f' % (f, f / per), font=font, fill=(255, 230, 80)); S.paste(im, (x, y + top))
S.save(out, quality=92); print(out)
