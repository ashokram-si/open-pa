"""OPA-sec-26, 28: indent keys, blog addresses."""

import pytest

from openpa.undo import classify as c


@pytest.mark.parametrize("keys", ["cmd+[", "cmd+]"])
def test_indent_keys_in_an_editor_are_a_change(keys):
    text = {"role": "AXTextArea", "editor": True}
    assert c.classify("press", {"keys": keys}, c.Facts(**text, captured=True)) == c.UNDOABLE
    assert c.classify("press", {"keys": keys}, c.Facts(**text)) == c.UNSURE
    assert c.classify("press", {"keys": keys}, c.Facts(role="AXTextArea")) == c.NO_EFFECT  # back, in a browser


@pytest.mark.parametrize("path", ["blog/post/3", "post/2026-a-good-year", "post/3?page=2"])
def test_reading_a_blog_post_does_not_ask(path):
    assert c.classify("open", {"text": f"https://example.com/{path}"}) == c.NO_EFFECT


@pytest.mark.parametrize(
    "path",
    [
        "post",
        "post/new",
        "post/3/delete",
        "post/3?action=send",
        "post?text=hi",
        "post/buy-now",
        "order/3",
        "x?to=post/3&submit=1",
    ],
)
def test_an_address_that_may_act_still_asks(path):
    assert c.classify("open", {"text": f"https://example.com/{path}"}) == c.FINAL
