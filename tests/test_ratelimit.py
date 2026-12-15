from gimi.ratelimit import SlidingWindow


def test_window_allows_up_to_the_limit_then_recovers():
    window = SlidingWindow()
    assert window.allow("k", 2, now=0.0) == (True, 0)
    assert window.allow("k", 2, now=1.0) == (True, 0)
    allowed, retry = window.allow("k", 2, now=2.0)
    assert not allowed and 58 <= retry <= 60
    # A different key has its own count.
    assert window.allow("other", 2, now=2.0)[0]
    # 60 seconds after the first request, one slot is free again.
    assert window.allow("k", 2, now=60.5)[0]
