import pytest

from isekai_dm.bot.places import DIRECTIONS
from isekai_dm.present.map_layout import layout


def place(name, *links, inside=None, kind="settlement"):
    return {"name": name, "kind": kind, "look": "x", "inside": inside, "changes": [],
            "links": [{"to": to, "direction": d, "steps": n} for to, d, n in links]}


def world(**places):
    return places, {k: "been" for k in places}


def at(out):
    return {s.key: (s.x, s.y) for s in out.spots}


def away(out, key, start="a"):
    spots = at(out)
    return spots[key][0] - spots[start][0], spots[key][1] - spots[start][1]


@pytest.mark.parametrize("steps", [1, 2, 3])
@pytest.mark.parametrize("direction", DIRECTIONS)
def test_directions(direction, steps):
    places, known = world(a=place("A"), b=place("B", ("a", direction, steps)))
    x, y = DIRECTIONS[direction]
    assert away(layout(places, known, "a"), "b") == (x * steps, y * steps)
    assert away(layout(places, known, "b"), "b") == (x * steps, y * steps)        # read backwards, the same map


def test_contradiction():
    places, known = world(a=place("A", ("c", "north", 1)), b=place("B", ("a", "north", 1)),
                          c=place("C", ("b", "north", 1)))
    out = layout(places, known, "a")
    assert len(set(at(out).values())) == 3
    assert sorted(out.paths) == [("a", "c", "north", 1), ("b", "a", "north", 1), ("c", "b", "north", 1)]


def test_taken():
    places, known = world(a=place("A"), b=place("B", ("a", "north", 1)), c=place("C", ("a", "north", 1)))
    out = layout(places, known, "a")
    assert away(out, "b") == (0, -1) and away(out, "c") == (0, -2)
    assert layout(places, known, "a") == out


def test_islands():
    places, known = world(a=place("A"), b=place("B", ("a", "east", 1)), c=place("C"), d=place("D", ("c", "west", 2)))
    out = layout(places, known, "a")
    spots = at(out)
    assert min(spots["c"][0], spots["d"][0]) == max(spots["a"][0], spots["b"][0]) + 2


def test_inside():
    places, known = world(a=place("Town"), b=place("Mill", ("a", "north", 1)), inn=place("Inn", inside="a"),
                          forge=place("Forge", ("inn", "east", 1), inside="a"), cellar=place("Cellar", inside="inn"))
    out = layout(places, known, "cellar")
    assert set(at(out)) == {"a", "b"} and [s.key for s in out.spots if s.here] == ["a"]
    town = layout(places, known, "cellar", within="a")
    assert set(at(town)) == {"inn", "forge"} and town.title == "Town"
    assert [s.key for s in town.spots if s.here] == ["inn"]
    assert not any(s.here for s in layout(places, known, "b", within="a").spots)


def test_only_what_they_know():
    places, known = world(a=place("A"), b=place("B", ("a", "east", 1)), c=place("C", ("b", "east", 1)))
    del known["b"]
    out = layout(places, known, "a")
    assert set(at(out)) == {"a", "c"} and out.paths == [] and out.hidden == 0
    places["c"]["inside"] = "b"                             # someone else learned it is inside a place they don't know
    assert set(at(layout(places, known, "a"))) == {"a", "c"}


def test_heard():
    places, _ = world(a=place("A"), b=place("B", ("a", "east", 1)))
    out = layout(places, {"a": "been", "b": "heard"}, "a")
    assert [(s.key, s.heard, s.here) for s in out.spots] == [("a", False, True), ("b", True, False)]


def test_forty_places():
    places = {"p0": place("P0")}
    for n in range(1, 40):
        places[f"p{n}"] = place(f"P{n}", (f"p{n - 1}", "east", 1))
    out = layout(places, {k: "been" for k in places}, "p30")
    assert len(out.spots) == 25 and out.hidden == 15
    assert {"p30", "p31", "p39", "p18"} <= set(at(out))


def test_nothing_yet():
    out = layout({}, {}, None)
    assert out.spots == [] and out.paths == [] and out.hidden == 0
    places, known = world(a=place("A"))
    assert at(layout(places, known, None)) == {"a": (0, 0)}                 # no place now, but a map all the same
    assert layout(places, {**known, "gone": "been"}, "gone").spots[0].key == "a"
