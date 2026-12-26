from kakao_channel import render


def test_long_text_keeps_every_character():
    text = "가" * 4000
    bubbles, rest = render.split(text)
    assert len(bubbles) == 3 and max(map(len, bubbles)) <= 1000
    assert "".join(bubbles) + rest == text


def test_prefers_line_breaks():
    bubbles, _ = render.split("a" * 800 + "\n" + "b" * 800)
    assert bubbles == ["a" * 800, "b" * 800]


def test_strips_markdown():
    text = "# T\n**b** [x](https://a.b)\n```py\ncode\n```"
    assert render.plain(text) == "T\nb x (https://a.b)\ncode"


def test_quick_replies_are_unique_and_capped():
    buttons = ["a", "a", *map(str, range(20))]
    replies = render.response(["t"], buttons)["template"]["quickReplies"]
    assert len(replies) == 10 and len({r["label"] for r in replies}) == 10


def test_commands_are_shown_exactly():
    command = "echo **x** # note\n[a](https://b.c)"
    assert render.verbatim(f"```\n{command}\n```") == command
