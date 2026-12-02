"""Render the shared GA 130 cover layout from one YAML manifest.

Optional dependencies: Pillow, reportlab, PyYAML. Requires Philosopher fonts.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
from tempfile import TemporaryDirectory


FORMATS = {
    "a5_print": ("a5-print.pdf", (1748, 2480)),
    "a5_png": ("a5-300dpi.png", (1748, 2480)),
    "amazon_kdp": ("kindle-1600x2560.jpg", (1600, 2560)),
    "scribe_fullscreen": ("scribe-1860x2480.jpg", (1860, 2480)),
    "sixteen_level_thumbnail": ("16-gray-thumbnail.png", (1860, 2480)),
}


def read_manifest(path):
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("expected a cover manifest with schema_version: 1")
    work = data["work"]
    ga = str(work["ga"]).strip().lower()
    match = re.fullmatch(r"(\d+)([a-z]*)", ga)
    if not match:
        raise ValueError("work.ga must be a number with an optional letter suffix")
    title, author = (work[key].strip() for key in ("title", "author"))
    if not title or not author:
        raise ValueError("work.title and work.author cannot be empty")
    design = data.get("design", {})
    if design.get("font_family", "Philosopher") != "Philosopher":
        raise ValueError("the GA 130 layout requires Philosopher")
    lines = design.get("title_lines")
    if lines is None:
        words = title.upper().split()
        if len(words) == 1:
            lines = words
        else:
            split = min(range(1, len(words)),
                        key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
            lines = [" ".join(words[:split]), " ".join(words[split:])]
        if work.get("subtitle"):
            lines.append(str(work["subtitle"]).strip())
    if not isinstance(lines, list) or not 1 <= len(lines) <= 4 or not all(
            isinstance(line, str) and line.strip() for line in lines):
        raise ValueError("design.title_lines must contain one to four nonempty strings")
    stem = "rudolf-steiner-ga" + match[1].zfill(3) + match[2] + "-" + re.sub(
        r"[^a-z0-9]+", "-", title.lower()).strip("-")
    artwork = data["artwork"]
    source = path.parent / artwork["source_file"]
    if not source.is_file():
        raise ValueError(f"artwork not found: {source}")
    tone = float(design.get("art_gamma", 1.06))
    if not .5 <= tone <= 2:
        raise ValueError("design.art_gamma must be between 0.5 and 2")
    names = {k: data.get("outputs", {}).get(k) or f"{stem}-{suffix}"
             for k, (suffix, _) in FORMATS.items()}
    if len(set(names.values())) != len(names) or any(
        not isinstance(name, str) or Path(name).name != name
        or Path(name).suffix.lower() != Path(FORMATS[key][0]).suffix
        for key, name in names.items()
    ):
        raise ValueError("outputs must be distinct filenames (not paths) with the correct extensions")
    if any((path.parent / name).resolve() in {source.resolve(), path.resolve()}
           for name in names.values()):
        raise ValueError("an output cannot replace a manifest or its artwork")
    return data, source, names, lines, f"{int(match[1])}{match[2]}", tone


def compose(art, size, digital, lines, work, ga, tone, fonts):
    from PIL import Image, ImageDraw, ImageOps

    w, h = size
    ground = 245 if digital else 255
    page = Image.new("L", size, ground)
    draw = ImageDraw.Draw(page)

    def fit(s, px, bold):
        while px > 0:
            font = fonts(px, bold)
            if draw.textlength(s, font=font) <= .88*w:
                return px
            px -= 1
        raise ValueError(f"could not fit {s!r} within the cover")

    def label(s, y, scale, bold=False, fill=14, px=None):
        font = fonts(px or fit(s, round(scale*w), bold), bold)
        xy = (w/2, h*y)
        left, top, right, bottom = draw.textbbox(xy, s, font=font, anchor="mm")
        if not (.055*w <= left < right <= .945*w and .055*h <= top < bottom <= .973*h):
            raise ValueError(f"cover text exceeds its safe area: {s}")
        draw.text(xy, s, font=font, fill=fill, anchor="mm")
        return top, bottom

    def rule(at, rose_cross):
        x, y = w//2, round(h*at)
        gap, diamond = (22, 9) if rose_cross else (round(.0126*w), round(.005*w))
        draw.line((round(.26*w), y, x-gap, y), fill=110, width=2)
        draw.line((x+gap, y, round(.74*w), y), fill=110, width=2)
        draw.polygon([(x-diamond,y),(x,y-6),(x+diamond,y),(x,y+6)], fill=72)

    # Four title lines use the original GA 130 hierarchy: two title lines,
    # then two smaller supporting lines. Shorter titles use the series layout.
    rose_cross = len(lines) == 4
    if rose_cross:
        plan = ((.158, .117 if digital else .105, True),
                (.221, .105 if digital else .094, True),
                (.279, .052 if digital else .047, True),
                (.321, .052 if digital else .047, True))
    else:
        plan = {
            1: ((.236, .125, True),),
            2: ((.193, .116, True), (.277, .112, True)),
            3: ((.187, .111, True), (.241, .063, False), (.299, .103, True)),
        }[len(lines)]
        if work.get("subtitle") and lines[-1] == work["subtitle"] and len(lines) in (2, 3):
            plan = (((.199,.113,True),(.289,.056,True)) if len(lines) == 2 else
                    ((.171,.106,True),(.241,.106,True),(.318,.056,True)))
        if digital:
            plan = [(y, scale*1.06, bold) for y, scale, bold in plan]

    if digital:
        draw.rectangle((2, 2, w-3, h-3), outline=130, width=4)
    boxes = [label(s,y,scale,bold) for s,(y,scale,bold) in zip(lines,plan)]
    if any(a[1] >= b[0] for a,b in zip(boxes,boxes[1:])) or boxes[-1][1] >= .372*h:
        raise ValueError("title lines overlap; use shorter lines or change the line breaks")
    rule(.372, rose_cross)

    if rose_cross:
        gray = art.point(lambda p: ground if p >= 247 else
                         round(ground*(1-((247-p)/247)**(.96 if digital else 1.08))))
    else:
        gray = art.point(lambda p: ground if p >= 246 else round(ground*(p/246)**tone))
    gray = ImageOps.contain(gray, (round(.84*w),round((.40 if rose_cross else .395)*h)),
                            Image.Resampling.LANCZOS)
    y = (round(.590*h-gray.height/2) if rose_cross else round(.591*h-gray.height/2))
    page.paste(gray, ((w-gray.width)//2,y))
    rule(.813, rose_cross)

    dates = str(work.get("dates") or "").strip()
    metadata = "  ·  ".join(filter(None, (f"GA {ga}", dates)))
    if rose_cross:
        label(metadata,.856,.048 if digital else .041,True)
        foot, second_y, ink = (.033 if digital else .031), .911, 48
    else:
        label(metadata,.855,.052 if digital else .044,True)
        foot, second_y, ink = (.039 if digital else .033), .907, 41
    secondary = str(work.get("secondary_metadata") or "").strip()
    author = work["author"].upper()
    px = min(fit(s,round(foot*w),False) for s in (author,secondary) if s)
    second_box = label(secondary,second_y,foot,fill=ink,px=px) if secondary else None
    author_box = label(author,.950,foot,fill=ink,px=px)
    if second_box and second_box[1] >= author_box[0]:
        raise ValueError("footer lines overlap")
    return page


def render(manifest, out_dir, font_dir, formats=None, *, replace=False):
    from functools import lru_cache
    from PIL import Image, ImageFont
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    data, source, names, lines, ga, tone = read_manifest(manifest)
    keys = tuple(dict.fromkeys(formats or FORMATS))
    out_dir = out_dir or manifest.parent
    targets = {key: out_dir/names[key] for key in keys}
    for target in targets.values():
        if target.resolve() in {source.resolve(), manifest.resolve()} or target.is_symlink():
            raise ValueError(f"refusing to write to a source file or symlink: {target}")
        if target.exists() and (not replace or not target.is_file()):
            raise ValueError(f"output already exists: {target} (use --out-dir or --replace)")

    @lru_cache(maxsize=None)
    def fonts(px, bold):
        return ImageFont.truetype(str(font_dir/f"Philosopher-{'Bold' if bold else 'Regular'}.ttf"), px)

    with Image.open(source) as image:
        art = image.convert("L")
    trim = data["artwork"].get("trim")
    if trim:
        cutoff, pad = int(trim.get("threshold", 228)), int(trim.get("padding", 24))
        if not 1 <= cutoff <= 255 or pad < 0:
            raise ValueError("artwork.trim requires a threshold of 1–255 and nonnegative padding")
        bounds = art.point(lambda p: 255 if p < cutoff else 0).getbbox()
        if bounds is None:
            raise ValueError("no artwork visible below the chosen trim threshold")
        art = art.crop(tuple(max(0, v-pad) if i < 2 else min(art.size[i-2], v+pad)
                             for i, v in enumerate(bounds)))

    out_dir.mkdir(parents=True, exist_ok=True)
    work = data["work"]
    with TemporaryDirectory(prefix=".cover-render-", dir=out_dir) as stage:
        stage = Path(stage)
        images = {}
        for key, target in targets.items():
            size = FORMATS[key][1]
            digital = not key.startswith("a5_")
            if size not in images:
                images[size] = compose(art,size,digital,lines,work,ga,tone,fonts)
            im = images[size]
            output = stage/target.name
            if key == "a5_print":
                pdf = Canvas(str(output), pagesize=(148*mm,210*mm), invariant=1)
                pdf.setTitle(f"{work['title']} - GA {ga}")
                pdf.setAuthor(work["author"])
                pdf.drawImage(ImageReader(im), 0, 0, 148*mm, 210*mm)
                pdf.showPage()
                pdf.save()
            elif key == "a5_png":
                im.save(output,dpi=(300,300),optimize=True)
            elif key == "sixteen_level_thumbnail":
                im.resize((144,192),Image.Resampling.LANCZOS).point(lambda p: round(p/17)*17).save(output)
            else:
                im.convert("RGB").save(output,quality=95,subsampling=0,dpi=(300,300))
        for target in targets.values():
            candidate = stage/target.name
            if replace:
                candidate.replace(target)
            else:
                target.hardlink_to(candidate)  # fail instead of overwriting if a file appeared during rendering
    return list(targets.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out-dir", type=Path, help="defaults to the manifest folder")
    parser.add_argument("--font-dir", type=Path, default=Path.home()/"Library/Fonts")
    parser.add_argument("--format", choices=FORMATS, action="append", help="repeat to choose outputs; default: all")
    parser.add_argument("--replace", action="store_true", help="allow replacing existing cover outputs")
    args = parser.parse_args()
    try:
        for path in render(args.manifest, args.out_dir, args.font_dir, args.format, replace=args.replace):
            print(path)
    except (ImportError, KeyError, TypeError, ValueError, OSError) as error:
        parser.exit(2, f"Cover generation failed: {error}\n")


if __name__ == "__main__":
    main()
