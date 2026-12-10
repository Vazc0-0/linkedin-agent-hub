import httpx

from app.linkedin.client import LinkedInClient, to_little_text


def test_little_text_escapes_reserved_chars_and_keeps_hashtags():
    text = "Built (and shipped) an API_v2 @ scale #Python #FDE"
    out = to_little_text(text)
    assert out == (
        r"Built \(and shipped\) an API\_v2 \@ scale "
        r"{hashtag|\#|Python} {hashtag|\#|FDE}"
    )


def test_hash_inside_word_is_escaped_not_a_hashtag():
    assert to_little_text("C# rocks") == r"C\# rocks"


def test_create_post_sends_versioned_request():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = request.headers
        seen["body"] = request.read()
        return httpx.Response(201, headers={"x-restli-id": "urn:li:share:42"})

    client = LinkedInClient(
        "id",
        "secret",
        "http://x/cb",
        "202611",
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    urn = client.create_post("tok", "urn:li:person:me", "hi")
    assert urn == "urn:li:share:42"
    assert seen["headers"]["linkedin-version"] == "202611"
    assert seen["headers"]["authorization"] == "Bearer tok"
    assert b'"author":"urn:li:person:me"' in seen["body"].replace(b" ", b"")


def test_authorization_url_requests_posting_scope():
    url = LinkedInClient("id", "s", "http://x/cb", "202611").authorization_url("st")
    assert "w_member_social" in url and "state=st" in url
