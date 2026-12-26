import pytest

from kakao_channel import payload

URL = "https://bot-api.kakao.com/callback/abc"


def body(**request):
    base = {"user": {"id": "u1"}, "utterance": " hi ", "callbackUrl": URL}
    return {"userRequest": base | request}


def test_parses_a_request():
    skill = payload.parse(body())
    assert (skill.user_id, skill.text, skill.callback_url) == ("u1", "hi", URL)


def test_same_callback_is_the_same_message():
    assert payload.parse(body()).message_id == payload.parse(body()).message_id


@pytest.mark.parametrize("bad", [None, [], {}, {"userRequest": None}, body(user={}),
                                 body(user={"id": 5}), body(utterance=None)])
def test_rejects_malformed_bodies(bad):
    with pytest.raises(ValueError):
        payload.parse(bad)


@pytest.mark.parametrize("url", [
    "http://bot-api.kakao.com/x", "https://evil.com/x", "https://evilkakao.com/x",
    "https://kakao.com.evil.com/x", "https://kakao.com@evil.com/x", "https://a@kakao.com/x",
    "https://bot-api.kakao.com:8443/x", "https://[::1/x", 5,
])
def test_rejects_foreign_callbacks(url):
    with pytest.raises(ValueError):
        payload.parse(body(callbackUrl=url))


PHOTO = "https://talk.kakaocdn.net/dna/a/b/c/d.jpeg?credential=x&expires=1&signature=y"


def test_photo_message():
    skill = payload.parse(body(utterance=PHOTO))
    assert (skill.text, skill.photo_urls) == ("", (PHOTO,))


@pytest.mark.parametrize("text", [f"look {PHOTO}", "https://evil.com/a.jpeg",
                                  "https://talk.kakaocdn.net.evil.com/a.jpeg"])
def test_other_links_stay_text(text):
    skill = payload.parse(body(utterance=text))
    assert (skill.text, skill.photo_urls) == (text, ())
