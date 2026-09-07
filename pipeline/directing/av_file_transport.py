"""Named, byte-identical Storage objects for providers that infer MIME by suffix."""
import hashlib
from urllib.parse import quote, urlsplit

from pipeline.directing.av_profiles import AVAuditError

FORMAT = 'ms.av_file_transport/v1'
SUFFIXES = {'video/mp4': '.mp4', 'audio/wav': '.wav', 'audio/x-wav': '.wav'}


def object_key(item):
    ref = item['reference']
    original = urlsplit(ref['durable_uri'])
    key = original.path[1:]
    transport = item.get('transport')
    if transport is None:
        return key
    suffix = SUFFIXES.get(ref['media_type'])
    if (suffix is None or transport != {'format': FORMAT, 'object_key': key + '/source' + suffix,
            'sha256': ref['sha256'], 'media_type': ref['media_type'], 'byte_size': transport.get('byte_size')}
            or type(transport.get('byte_size')) is not int or not 0 < transport['byte_size'] <= 100_000_000):
        raise AVAuditError('Named audit transport must preserve the exact original media')
    return transport['object_key']


async def stage(client, artifact, raw):
    suffix = SUFFIXES.get(artifact.media_type)
    if suffix is None:
        return None
    key = artifact.object_key + '/source' + suffix
    try:
        await client._request('POST', '/storage/v1/object/' + quote(artifact.bucket, safe='') + '/' + quote(key, safe='/'),
            headers=client._headers({'content-type': artifact.media_type, 'x-upsert': 'false'}), content=raw)
    except Exception:
        # A repeated or uncertain create is safe only when the durable bytes match.
        recovered = await client.download_storage_object(artifact.bucket, key)
        if recovered != raw:
            raise AVAuditError('Named audit transport upload could not be verified') from None
    result = {'format': FORMAT, 'object_key': key, 'sha256': artifact.sha256,
        'media_type': artifact.media_type, 'byte_size': artifact.byte_size}
    await verify(client, {'reference': artifact.reference(), 'transport': result})
    return result


async def verify(client, item):
    transport = item.get('transport')
    if transport is None:
        return
    bucket = urlsplit(item['reference']['durable_uri']).netloc
    raw = await client.download_storage_object(bucket, object_key(item))
    if len(raw) != transport['byte_size'] or hashlib.sha256(raw).hexdigest() != item['reference']['sha256']:
        raise AVAuditError('Named audit transport differs from original cloud media bytes')
