"""`isekai-dm art`: paint the pictures every game shares, once. The owner runs it; it's the only command that spends."""
from __future__ import annotations

import argparse
import sys

from isekai_dm.ai.client import Usage
from isekai_dm.ai.painter import Painter, PainterError
from isekai_dm.ai.pricing import IMAGE_TOKENS, image_cents
from isekai_dm.bot.config import Settings
from isekai_dm.bot.senpai import Senpai
from isekai_dm.present import house_art
from isekai_dm.present.house_art import Picture, house, pictures
from isekai_dm.srd import Srd

PROMPT = 200                 # tokens of text in a usual prompt
LIMIT = 3.0
IN_A_ROW = 3                 # this many failures one after another: something is wrong, so stop


def art(argv: list[str], srd: Srd, cast: tuple[Senpai, ...], settings: Settings, painter: Painter | None = None) -> int:
    parser = argparse.ArgumentParser(prog="isekai-dm art", description="The pictures every game shares.")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="Every picture, and whether it's painted.")
    paint = sub.add_parser("paint", help="Paint what's missing. Without --yes it only prints the cost.")
    paint.add_argument("--only", default="", metavar="PREFIX", help="Only keys that start with this, such as senpai/.")
    paint.add_argument("--redo", default=None, metavar="KEY", help="Paint this one again, and nothing else.")
    paint.add_argument("--limit", type=float, default=LIMIT, metavar="USD", help=f"Stop before this much (${LIMIT:.2f}).")
    paint.add_argument("--yes", action="store_true", help="Really paint: this costs money.")
    sheet = sub.add_parser("sheet", help="One picture with all of them, to look them over.")
    sheet.add_argument("file")
    args = parser.parse_args(argv)
    every = pictures(srd, cast)
    if args.action == "list":
        done = [p for p in every if house(p.key)]
        print("\n".join(f"{'✔' if p in done else '·'} {p.key}" for p in every))
        print(f"{len(done)} of {len(every)} painted.")
        return 0
    if args.action == "sheet":
        _sheet(every, args.file)
        print(f"Wrote {args.file}.")
        return 0
    if args.redo and args.redo not in {p.key for p in every}:
        print(f"There's no picture called {args.redo}: see isekai-dm art list.", file=sys.stderr)
        return 2
    todo = [p for p in every if (p.key == args.redo if args.redo else p.key.startswith(args.only) and not house(p.key))]
    return _paint(todo, args.limit, args.yes, settings, painter)


def _paint(todo: list[Picture], limit: float, yes: bool, settings: Settings, painter: Painter | None) -> int:
    from isekai_dm.present.pixels import pixelate
    if not todo:
        print("Nothing to paint.")
        return 0
    model, each = settings.image_model, IMAGE_TOKENS[settings.image_model][settings.image_quality]
    n = len(todo)
    print(f"{n} picture{'s' if n != 1 else ''} to paint, about "
          f"${image_cents(model, Usage(n * PROMPT, n * each)) / 100:.2f} with {model}.")
    if not yes:
        print("Add --yes to paint them.")
        return 0
    if painter is None:
        print("Set OPENAI_API_KEY to paint, and install the `art` extra.", file=sys.stderr)
        return 2
    text = image = failed = row = 0
    for i, p in enumerate(todo, 1):
        if image_cents(model, Usage(text + 2 * PROMPT, image + each)) > limit * 100:
            print(f"Stopped at the limit of ${limit:.2f}, with {n - i + 1} left.")
            failed += 1
            break
        try:
            painting = painter.paint(p.prompt)
            text, image = text + painting.usage.input_tokens, image + painting.usage.output_tokens
            path = house_art.FOLDER / f"{p.key}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(pixelate(painting.png, p.grid))
            print(f"✔ {i}/{n} {p.key}")
            row = 0
        except (PainterError, OSError) as e:
            print(f"✘ {i}/{n} {p.key}: {e}")
            failed, row = failed + 1, row + 1
            if row == IN_A_ROW:
                print("Stopped: three in a row failed.")
                break
    house.cache_clear()
    print(f"Spent about ${image_cents(model, Usage(text, image)) / 100:.2f}." + (f" {failed} failed or left." if failed else ""))
    return 1 if failed else 0


def _sheet(every: tuple[Picture, ...], file: str, across: int = 12, side: int = 128) -> None:
    import io

    from PIL import Image, ImageDraw, ImageFont
    high = side + 18
    rows = -(-len(every) // across)
    img = Image.new("RGB", (across * (side + 8) + 8, rows * (high + 8) + 8), (30, 31, 34))
    draw, font = ImageDraw.Draw(img), ImageFont.load_default(11)
    for i, p in enumerate(every):
        x, y = 8 + i % across * (side + 8), 8 + i // across * (high + 8)
        png = house(p.key)
        if png:
            img.paste(Image.open(io.BytesIO(png)).convert("RGB").resize((side, side), Image.Resampling.NEAREST), (x, y))
        else:
            draw.rectangle((x, y, x + side - 1, y + side - 1), outline=(80, 82, 88))
        draw.text((x, y + side + 2), p.key[:24], fill=(220, 221, 222), font=font)
    img.save(file)


def art_command(argv: list[str]) -> int:
    from isekai_dm.bot.config import SettingsError, load_settings
    from isekai_dm.bot.core import make_painter
    from isekai_dm.bot.senpai import SenpaiError, load_cast
    from isekai_dm.srd import load_srd
    try:
        settings, srd = load_settings(), load_srd()
        cast = load_cast(settings.senpai_file, srd)
    except (SettingsError, SenpaiError) as e:
        print(e, file=sys.stderr)
        return 2
    return art(argv, srd, cast, settings, make_painter(settings))
