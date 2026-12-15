import httpx
import pytest

from gimi.fetch import FetchError, check_url, fetch

PUBLIC = "93.184.216.34"


def resolver(mapping):
    return lambda host, port: mapping.get(host, [])


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.org/x",
        "file:///etc/passwd",
        "http://user:pw@example.org/",
        "http://example.org:8080/",
        "http:///nohost",
    ],
)
def test_bad_urls_are_refused(url):
    with pytest.raises(FetchError):
        check_url(url, resolver({"example.org": [PUBLIC]}))


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "fd00::1", "0.0.0.0"],
)
def test_private_addresses_are_refused(address):
    with pytest.raises(FetchError, match="private or local"):
        check_url("http://internal.example/", resolver({"internal.example": [address]}))


def test_a_name_with_one_private_address_is_refused():
    with pytest.raises(FetchError):
        check_url("http://mixed.example/", resolver({"mixed.example": [PUBLIC, "10.0.0.1"]}))


def test_fetch_connects_to_the_checked_address():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["host"] = request.headers["host"]
        seen["sni"] = request.extensions.get("sni_hostname")
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<p>hello</p>")

    final, body, ms = fetch(
        "https://news.example/a?b=1",
        resolver=resolver({"news.example": [PUBLIC]}),
        transport=httpx.MockTransport(handler),
    )
    assert body == "<p>hello</p>" and final == "https://news.example/a?b=1" and ms >= 0
    assert seen == {"url": f"https://{PUBLIC}/a?b=1", "host": "news.example", "sni": "news.example"}


def test_a_redirect_to_a_private_address_is_refused():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://metadata.internal/latest"})

    with pytest.raises(FetchError, match="private or local"):
        fetch(
            "https://news.example/",
            resolver=resolver({"news.example": [PUBLIC], "metadata.internal": ["169.254.169.254"]}),
            transport=httpx.MockTransport(handler),
        )


def test_redirect_loops_end():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "/again"})

    with pytest.raises(FetchError, match="too many redirects"):
        fetch(
            "https://news.example/",
            resolver=resolver({"news.example": [PUBLIC]}),
            transport=httpx.MockTransport(handler),
        )


def test_non_html_and_oversized_pages_are_refused(monkeypatch):
    def pdf(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")

    with pytest.raises(FetchError, match="unsupported content type"):
        fetch(
            "https://a.example/",
            resolver=resolver({"a.example": [PUBLIC]}),
            transport=httpx.MockTransport(pdf),
        )

    def huge(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"x" * 3_000_000)

    with pytest.raises(FetchError, match="larger than"):
        fetch(
            "https://a.example/",
            resolver=resolver({"a.example": [PUBLIC]}),
            transport=httpx.MockTransport(huge),
        )
