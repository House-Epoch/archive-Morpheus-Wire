import httpcore
import httpx
import pytest

from pipeline.directing.higgsfield_video_download import (
    _PinnedBackend,
    _PinnedHTTPTransport,
    fetch_higgsfield_video,
)
from pipeline.directing.paid import PaidDirectorError

HOSTS = ('delivery.example',)
URL = 'https://delivery.example/purchased/output.mp4?signature=opaque'


def public_dns(*addresses):
    async def resolve(host, port):
        assert host == 'delivery.example'
        assert port == 443
        return list(addresses)
    return resolve


@pytest.mark.asyncio
async def test_fetches_mp4_from_exact_authorized_external_cdn_without_credentials():
    requests = []

    async def handler(request):
        requests.append(request)
        return httpx.Response(200, headers={'content-type': 'video/mp4'}, content=b'bounded mp4')

    result = await fetch_higgsfield_video(URL,
        _resolver=public_dns('1.1.1.1'), _transport=httpx.MockTransport(handler))

    assert result == b'bounded mp4'
    assert len(requests) == 1
    assert requests[0].headers['accept'] == 'video/mp4'
    assert 'authorization' not in requests[0].headers
    assert 'cookie' not in requests[0].headers


@pytest.mark.asyncio
@pytest.mark.parametrize('addresses', [
    ('127.0.0.1',), ('10.0.0.4',), ('1.1.1.1', '192.168.1.7'),
])
async def test_rejects_private_or_mixed_dns_before_request(addresses):
    calls = []

    async def handler(request):
        calls.append(request)
        return httpx.Response(200, headers={'content-type': 'video/mp4'}, content=b'x')

    with pytest.raises(PaidDirectorError, match='public IP'):
        await fetch_higgsfield_video(URL, delivery_hosts=HOSTS,
            _resolver=public_dns(*addresses), _transport=httpx.MockTransport(handler))
    assert not calls


@pytest.mark.asyncio
async def test_redirect_to_private_host_is_denied_before_follow_up_request():
    calls = []

    async def resolve(host, port):
        return ['1.1.1.1'] if host == 'delivery.example' else ['127.0.0.1']

    async def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={'location': 'https://delivery.example.attacker.test/x'})

    with pytest.raises(PaidDirectorError, match='exact HTTPS delivery host allowlist'):
        await fetch_higgsfield_video(URL, delivery_hosts=HOSTS, _resolver=resolve,
            _transport=httpx.MockTransport(handler))
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_redirect_re_resolves_and_rejects_private_rebinding():
    resolutions = []
    calls = []

    async def resolve(host, port):
        resolutions.append(host)
        return ['1.1.1.1'] if len(resolutions) == 1 else ['127.0.0.1']

    async def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={'location': '/redirected.mp4'})

    with pytest.raises(PaidDirectorError, match='public IP'):
        await fetch_higgsfield_video(URL, delivery_hosts=HOSTS, _resolver=resolve,
            _transport=httpx.MockTransport(handler))
    assert resolutions == ['delivery.example', 'delivery.example']
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_redirect_limit_is_capped_at_three_and_follows_each_valid_hop():
    calls = []

    async def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={'location': f'/hop-{len(calls)}'})

    with pytest.raises(PaidDirectorError, match='redirect limit'):
        await fetch_higgsfield_video(URL, delivery_hosts=HOSTS, maximum_redirects=3,
            _resolver=public_dns('1.1.1.1'), _transport=httpx.MockTransport(handler))
    assert len(calls) == 4


@pytest.mark.asyncio
async def test_enforces_streamed_byte_cap_even_without_content_length():
    async def handler(request):
        return httpx.Response(200, headers={'content-type': 'video/mp4'}, content=b'12345')

    with pytest.raises(PaidDirectorError, match='byte bound'):
        await fetch_higgsfield_video(URL, delivery_hosts=HOSTS, maximum_bytes=4,
            _resolver=public_dns('1.1.1.1'), _transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_rejects_oversized_content_length_and_non_mp4_mime():
    async def large(request):
        return httpx.Response(200, headers={'content-type': 'video/mp4', 'content-length': '9'}, content=b'x')

    async def wrong_mime(request):
        return httpx.Response(200, headers={'content-type': 'application/octet-stream'}, content=b'x')

    with pytest.raises(PaidDirectorError, match='byte bound'):
        await fetch_higgsfield_video(URL, delivery_hosts=HOSTS, maximum_bytes=4,
            _resolver=public_dns('1.1.1.1'), _transport=httpx.MockTransport(large))
    with pytest.raises(PaidDirectorError, match='not video/mp4'):
        await fetch_higgsfield_video(URL, delivery_hosts=HOSTS,
            _resolver=public_dns('1.1.1.1'), _transport=httpx.MockTransport(wrong_mime))


@pytest.mark.asyncio
@pytest.mark.parametrize('url', [
    'http://delivery.example/out.mp4',
    'https://user:pass@delivery.example/out.mp4',
    'https://127.0.0.1/out.mp4',
    'https://delivery.example/out.mp4#fragment',
])
async def test_rejects_non_https_userinfo_ip_and_fragment(url):
    with pytest.raises(PaidDirectorError, match='exact HTTPS delivery host allowlist'):
        await fetch_higgsfield_video(url, delivery_hosts=HOSTS,
            _resolver=public_dns('1.1.1.1'), _transport=httpx.MockTransport(lambda request: None))


@pytest.mark.asyncio
async def test_optional_allowlist_rejects_wildcards():
    with pytest.raises(PaidDirectorError, match='Exact lowercase'):
        await fetch_higgsfield_video(URL, delivery_hosts=('*.example',),
            _resolver=public_dns('1.1.1.1'))


@pytest.mark.asyncio
async def test_optional_exact_host_set_is_enforced_when_supplied():
    with pytest.raises(PaidDirectorError, match='exact HTTPS delivery host allowlist'):
        await fetch_higgsfield_video(URL, delivery_hosts=('other.example',),
            _resolver=public_dns('1.1.1.1'))


@pytest.mark.asyncio
async def test_backend_dials_only_pinned_numeric_address_and_refuses_host_drift():
    class Backend:
        def __init__(self):
            self.hosts = []

        async def connect_tcp(self, host, port, **kwargs):
            self.hosts.append((host, port))
            return object()

        async def sleep(self, seconds):
            pass

    backend = Backend()
    pinned = _PinnedBackend('delivery.example', ('1.1.1.1', '8.8.8.8'), backend)
    await pinned.connect_tcp('delivery.example', 443)
    assert backend.hosts == [('1.1.1.1', 443)]
    with pytest.raises(OSError, match='unexpected TCP destination'):
        await pinned.connect_tcp('rebound.example', 443)


@pytest.mark.asyncio
async def test_production_httpcore_transport_pins_tcp_ip_and_keeps_url_hostname_for_sni():
    class Stream:
        def __init__(self):
            self.response = b'HTTP/1.1 200 OK\r\nContent-Length: 1\r\nConnection: close\r\n\r\nx'
            self.tls_names = []

        async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
            self.tls_names.append(server_hostname)
            return self

        async def write(self, buffer, timeout=None):
            pass

        async def read(self, max_bytes, timeout=None):
            data, self.response = self.response, b''
            return data

        async def aclose(self):
            pass

        def get_extra_info(self, info):
            return None

    class Backend:
        def __init__(self):
            self.destinations = []
            self.stream = Stream()

        async def connect_tcp(self, host, port, **kwargs):
            self.destinations.append((host, port))
            return self.stream

        async def sleep(self, seconds):
            pass

    backend = Backend()
    transport = _PinnedHTTPTransport('delivery.example', ('1.1.1.1',), backend)
    request = httpcore.Request('GET', 'https://delivery.example/video.mp4',
        headers={'host': 'delivery.example'})
    try:
        response = await transport._pool.handle_async_request(request)
        assert await response.aread() == b'x'
    finally:
        await transport.aclose()
    assert backend.destinations == [('1.1.1.1', 443)]
    assert backend.stream.tls_names == ['delivery.example']
