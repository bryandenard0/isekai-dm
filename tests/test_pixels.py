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


def test_pixelate():
    png = pixelate(painting())
    img = opened(png)
    assert img.size == (128, 128) and 8 < len(img.getcolors(99999)) <= 64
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
