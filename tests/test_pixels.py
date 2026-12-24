import io

from PIL import Image

from isekai_dm.present.pixels import enlarge, pixelate


def painting(size=(1024, 1024)):
    img = Image.linear_gradient("L").resize(size)
    img = Image.merge("RGB", (img, img.transpose(Image.Transpose.ROTATE_90).resize(size), img))
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def opened(png):
    return Image.open(io.BytesIO(png)).convert("RGB")


def test_a_small_patch_keeps_its_color():
    """Green eyes in a face of many warm shades stay green: they mustn't become the grey of the armor."""
    img = Image.new("RGB", (128, 128))
    for x in range(128):
        for y in range(128):
            img.putpixel((x, y), (150 + x // 2 + y % 32, 70 + x // 2 + y % 24, 40 + y // 3) if y < 90 else
                         (60 + x + y % 40, 60 + x + y % 40, 66 + x + y % 40))
    for x in (*range(50, 54), *range(74, 78)):
        for y in (40, 41):
            img.putpixel((x, y), (84, 128, 78))
    out = io.BytesIO()
    img.save(out, format="PNG")
    r, g, b = opened(pixelate(out.getvalue())).convert("RGB").getpixel((51, 40))
    assert g > r + 20 and g > b + 20, (r, g, b)


def test_pixelate():
    png = pixelate(painting())
    img = opened(png)
    assert img.size == (128, 128) and 8 < len(img.getcolors(99999)) <= 128
    assert png == pixelate(painting())
    assert opened(pixelate(painting(), grid=64, colors=16)).size == (64, 64)


def test_a_wide_painting_is_cut_square():
    assert opened(pixelate(painting((1536, 1024)))).size == (128, 128)


def test_enlarge():
    small = pixelate(painting())
    big = opened(enlarge(small))
    assert big.size == (512, 512)
    for x, y in ((0, 0), (200, 312), (508, 508)):
        assert len(big.crop((x, y, x + 4, y + 4)).getcolors()) == 1
    assert big.resize((128, 128), Image.Resampling.NEAREST).tobytes() == opened(small).tobytes()
