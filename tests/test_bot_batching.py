from isekai_dm.bot.batching import Batcher, placeholder_reply


def test_a_burst_flushes_once_in_order():
    b = Batcher(quiet=4, longest=12)
    b.add("t1", "Kaito", "I check the door", 0.0)
    b.add("t1", "Mira", "I guard his back", 1.0)
    b.add("t1", "Kaito", "and listen", 2.5)
    assert b.due(6.4) == []
    [batch] = b.due(6.5)
    assert batch.thread == "t1"
    assert [(m.author, m.text) for m in batch.messages] == [
        ("Kaito", "I check the door"), ("Mira", "I guard his back"), ("Kaito", "and listen")]
    assert batch.authors == ["Kaito", "Mira"]
    assert b.due(100.0) == []


def test_a_steady_stream_flushes_at_the_longest_wait():
    b = Batcher(quiet=4, longest=12)
    flushed = []
    for t in range(0, 30, 3):
        flushed += b.due(float(t))
        b.add("t1", "Rin", f"line {t}", float(t))
    first = flushed[0]
    assert [m.text for m in first.messages] == ["line 0", "line 3", "line 6", "line 9"]
    assert [m.text for m in flushed[1].messages] == ["line 12", "line 15", "line 18", "line 21"]
    assert b.next_due() == 31.0  # lines 24 and 27 wait: 27 + 4 s of quiet comes before 24 + 12


def test_threads_batch_apart():
    b = Batcher(quiet=4, longest=12)
    b.add("t1", "Kaito", "a", 0.0)
    b.add("t2", "Goro", "b", 2.0)
    assert [x.thread for x in b.due(4.0)] == ["t1"]
    assert [x.thread for x in b.due(6.0)] == ["t2"]
    b.add("t1", "Kaito", "c", 7.0)
    b.drop("t1")
    assert b.due(50.0) == [] and b.next_due() is None


def test_placeholder_names_everyone():
    b = Batcher()
    for who in ("Kaito", "Mira", "Rin", "Mira"):
        b.add("t", who, "x", 0.0)
    [batch] = b.due(10.0)
    assert placeholder_reply(batch) == "🎲 The DM takes in what Kaito, Mira and Rin said… (the AI DM arrives in Plan 6)"
    b.add("t", "Kaito", "x", 20.0)
    assert placeholder_reply(b.due(30.0)[0]).startswith("🎲 The DM takes in what Kaito said…")
