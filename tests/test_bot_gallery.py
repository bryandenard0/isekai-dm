import logging

import pytest

from isekai_dm.bot.gallery import MEMORY, GalleryError, open_gallery

PNG = b"\x89PNG picture"


class FakeS3:
    def __init__(self):
        self.objects, self.gets, self.down = {}, 0, False

    def _check(self):
        if self.down:
            raise ConnectionError("S3 is down")

    def put_object(self, Bucket, Key, Body, **kw):
        self._check()
        assert kw == {"ContentType": "image/png", "ServerSideEncryption": "AES256"}
        self.objects[Bucket, Key] = Body

    def get_object(self, Bucket, Key):
        import io
        self.gets += 1
        self._check()
        return {"Body": io.BytesIO(self.objects[Bucket, Key])}

    def delete_object(self, Bucket, Key):
        self._check()
        self.objects.pop((Bucket, Key), None)


@pytest.fixture(params=["folder", "s3"])
def make(request, tmp_path):
    s3 = FakeS3()
    url = str(tmp_path / "art") if request.param == "folder" else "s3://bucket/portraits/"
    return lambda: open_gallery(url, s3=s3)


def test_round_trip(make):
    g = make()
    g.save("s1", "abc", PNG)
    assert g.load("s1", "abc") == PNG and make().load("s1", "abc") == PNG
    assert make().load("s2", "abc") is None and make().load("s1", "nope") is None


def test_delete_twice(make):
    g = make()
    g.save("s1", "abc", PNG)
    g.delete("s1", "abc")
    g.delete("s1", "abc")
    assert g.load("s1", "abc") is None and make().load("s1", "abc") is None


@pytest.mark.parametrize("bad", ["../x", "a/b", "", ".."])
def test_an_id_cannot_leave_the_folder(make, bad):
    for call in (lambda: make().save("s1", bad, PNG), lambda: make().load("s1", bad), lambda: make().delete(bad, "abc")):
        with pytest.raises(ValueError):
            call()


def test_where_it_goes(tmp_path):
    s3 = FakeS3()
    open_gallery("s3://bucket/portraits/", s3=s3).save("s1", "abc", PNG)
    assert list(s3.objects) == [("bucket", "portraits/s1/abc.png")]
    open_gallery(str(tmp_path)).save("s1", "abc", PNG)
    assert (tmp_path / "s1" / "abc.png").read_bytes() == PNG


def test_s3_is_down(caplog):
    s3, now = FakeS3(), [0.0]
    open_gallery("s3://b/p/", s3=s3).save("s1", "abc", PNG)
    g = open_gallery("s3://b/p/", s3=s3, clock=lambda: now[0])
    s3.down = True
    with caplog.at_level(logging.WARNING):
        assert g.load("s1", "abc") is None and g.load("s1", "other") is None
        now[0] = 599
        assert g.load("s1", "abc") is None
    assert s3.gets == 1 and len(caplog.records) == 1               # down for one picture is down for them all
    with pytest.raises(GalleryError):
        g.save("s1", "new", PNG)
    with pytest.raises(GalleryError):
        g.delete("s1", "abc")
    s3.down, now[0] = False, 601
    assert g.load("s1", "abc") == PNG


def test_loaded_once():
    s3 = FakeS3()
    writer = open_gallery("s3://b/p/", s3=s3)
    for i in range(MEMORY + 1):
        writer.save("s1", f"p{i}", PNG + bytes([i]))
    g = open_gallery("s3://b/p/", s3=s3)
    assert g.load("s1", "p0") == g.load("s1", "p0") == PNG + b"\0"
    assert s3.gets == 1 and MEMORY == 64
    for i in range(1, MEMORY + 1):
        g.load("s1", f"p{i}")
    g.load("s1", "p0")                                              # the oldest was let go
    assert s3.gets == MEMORY + 2


def test_a_missing_picture_is_not_an_outage():
    s3 = FakeS3()
    g = open_gallery("s3://b/p/", s3=s3)
    g.save("s1", "abc", PNG)
    missing = KeyError("NoSuchKey")
    missing.response = {"Error": {"Code": "NoSuchKey"}}
    real = s3.get_object

    def get(Bucket, Key):
        if Key.endswith("gone.png"):
            raise missing
        return real(Bucket, Key)
    s3.get_object = get
    fresh = open_gallery("s3://b/p/", s3=s3)
    assert fresh.load("s1", "gone") is None and fresh.load("s1", "abc") == PNG
