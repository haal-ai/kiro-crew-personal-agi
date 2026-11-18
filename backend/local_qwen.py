"""Bounded app-only Ollama transport. No inference on import; no runner/store.

The integration must keep its durable claim until a receipt confirms settlement.
An uncertain request permanently fences this process's local lane; restarting
does not reconcile the integration's durable lease.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import threading
import time
from types import MappingProxyType
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiohttp

ENDPOINT = 'http://127.0.0.1:11434/api/chat'
MODEL = 'qwen3.8:27b'
OBSERVED_DIGEST = 'aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813'
USER_AGENT = 'personal-hub/local-qwen (kirocrew-app)'
LIMITS = MappingProxyType({'max_prompt_characters': 4000, 'max_excerpt_characters': 1000,
          'max_request_bytes': 12288, 'max_response_bytes': 32768,
          'num_ctx': 3072, 'num_predict': 384, 'max_timeout_seconds': 60})
_LANE = threading.Lock()
_SEAL = object()


class NotDispatched(RuntimeError):
    """No POST was attempted by this call; existing fences remain unchanged."""


class Unsettled(RuntimeError):
    """POST may have reached Ollama; retain the durable lease, never retry."""
    def __init__(self, reason: str, receipt: dict[str, Any]):
        super().__init__(reason)
        self.reason, self.receipt = reason, receipt


@dataclass(frozen=True)
class NetworkAuthorization:
    manifest_path: Path
    manifest_sha256: str
    _seal: object


def _read_authorization(path: Path) -> NetworkAuthorization:
    # Path must come from trusted installation wiring, NEVER request JSON.
    if not path.is_absolute() or path.name != 'app.json':
        raise NotDispatched('Installed absolute app.json path required')
    try:
        with path.open('rb') as stream:
            raw = stream.read(131073)
        if len(raw) > 131072:
            raise ValueError('manifest too large')
        manifest = json.loads(raw)
        if (manifest.get('name') != 'personal-hub' or
                manifest.get('permissions', {}).get('network') is not True):
            raise ValueError('installed app network permission absent')
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise NotDispatched('Installed Personal AGI network authorization refused') from exc
    return NetworkAuthorization(path, hashlib.sha256(raw).hexdigest(), _SEAL)


async def authorization_from_installed_manifest(path: Path) -> NetworkAuthorization:
    """Read an installation-owned manifest path supplied by trusted backend wiring.

    This is not a signature verifier or an OS sandbox. The integration owns the
    provenance of the path; do not expose this factory or path in an HTTP body.
    The file is rechecked before each dispatch, including permission revocation.
    """
    return await asyncio.to_thread(_read_authorization, Path(path))


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


async def generate(prompt: str, *, authorization: NetworkAuthorization,
                   request_id: str, remaining_seconds: float,
                   stop: asyncio.Event, timeout_seconds: float = 60) -> dict[str, Any]:
    """Return untrusted proposed-only data and an exact completion receipt.

    Stop during POST drains one response and discards raw output. Timeout,
    disconnect, invalid terminal data and task cancellation raise Unsettled;
    the process lane stays fenced. No retry, fallback, unload or global stop.
    """
    began = time.monotonic()
    if stop.is_set():
        raise NotDispatched('Stop requested before dispatch')
    if (not isinstance(authorization, NetworkAuthorization) or
            authorization._seal is not _SEAL):
        raise NotDispatched('Installed manifest authorization required')
    if not isinstance(request_id, str) or not request_id or len(request_id) > 128:
        raise NotDispatched('Bounded request identity required')
    if not isinstance(prompt, str) or not prompt or len(prompt) > LIMITS['max_prompt_characters']:
        raise NotDispatched('Prompt exceeds local capability')
    if (isinstance(remaining_seconds, bool) or isinstance(timeout_seconds, bool) or
            not isinstance(remaining_seconds, (int, float)) or
            not isinstance(timeout_seconds, (int, float)) or
            not math.isfinite(remaining_seconds) or not math.isfinite(timeout_seconds) or
            remaining_seconds <= 0 or timeout_seconds <= 0):
        raise NotDispatched('Finite positive claimed budget and timeout required')
    payload = {'model': MODEL, 'messages': [{'role': 'user', 'content': prompt}],
               'stream': False, 'think': False, 'keep_alive': '30s',
               'options': {'num_ctx': LIMITS['num_ctx'], 'num_predict': LIMITS['num_predict'],
                           'temperature': 0}}
    try:
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    except UnicodeError as exc:
        raise NotDispatched('Prompt must be valid UTF-8') from exc
    if len(body) > LIMITS['max_request_bytes']:
        raise NotDispatched('Serialized request exceeds local capability')
    current = await authorization_from_installed_manifest(authorization.manifest_path)
    if current.manifest_sha256 != authorization.manifest_sha256:
        raise NotDispatched('Installed manifest changed; reacquire authorization')
    timeout = min(timeout_seconds, LIMITS['max_timeout_seconds'],
                  remaining_seconds - (time.monotonic() - began))
    if timeout <= 0 or stop.is_set():
        raise NotDispatched('Stop or claimed budget exhausted before dispatch')
    if not _LANE.acquire(blocking=False):
        raise NotDispatched('Local lane busy or unsettled; no replacement allowed')
    settled = False
    attempted = False
    receipt = {'request_id': request_id, 'endpoint': ENDPOINT, 'requested_model': MODEL,
               'observed_install_digest': OBSERVED_DIGEST, 'digest_verified_this_call': False,
               'started_at': _utc(), 'timeout_seconds': timeout,
               'request_sha256': hashlib.sha256(body).hexdigest(),
               'authorization_manifest_sha256': current.manifest_sha256,
               'confirmed_settled': False, 'terminal_model': None, 'done': False}
    try:
        # No await separates the last Stop check above from lane acquisition.
        async with asyncio.timeout(timeout):
            async with aiohttp.ClientSession(trust_env=False,
                    timeout=aiohttp.ClientTimeout(total=timeout, connect=min(5, timeout)),
                    headers={'User-Agent': USER_AGENT, 'Content-Type': 'application/json'},
                    cookie_jar=aiohttp.DummyCookieJar()) as session:
                if stop.is_set() or time.monotonic() - began >= remaining_seconds:
                    raise NotDispatched('Stop or claimed budget exhausted before POST')
                attempted = True
                async with session.post(ENDPOINT, data=body, allow_redirects=False, proxy=None) as response:
                    if response.status != 200:
                        raise ValueError('Unexpected HTTP status: ' + str(response.status))
                    chunks, size = [], 0
                    async for chunk in response.content.iter_chunked(4096):
                        size += len(chunk)
                        if size > LIMITS['max_response_bytes']:
                            raise ValueError('Response exceeds local capability')
                        chunks.append(chunk)
                    raw = json.loads(b''.join(chunks))
                    if (not isinstance(raw, dict) or raw.get('model') != MODEL or
                            raw.get('done') is not True or raw.get('error') or
                            raw.get('remote_host') or raw.get('remote_model')):
                        raise ValueError('Missing exact local terminal response')
                    message = raw.get('message')
                    if not isinstance(message, dict) or not isinstance(message.get('content'), str):
                        raise ValueError('Malformed message')
                    settled = True
                    stopped = stop.is_set()
                    receipt.update(confirmed_settled=True, terminal_model=raw['model'], done=True,
                                   done_reason=raw.get('done_reason'), stopped=stopped,
                                   discarded=stopped, proposed_only=True,
                                   finished_at=_utc(), elapsed_seconds=time.monotonic() - began,
                                   raw=None if stopped else raw)
                    return receipt
    except NotDispatched:
        raise
    except asyncio.CancelledError as exc:
        if settled:
            return receipt  # A lost cleanup does not revoke a received done=true.
        if not attempted:
            raise NotDispatched('Task cancelled before POST') from exc
        receipt.update(finished_at=_utc(), elapsed_seconds=time.monotonic() - began)
        raise Unsettled('task_cancelled_after_dispatch', receipt) from exc
    except Exception as exc:
        if settled:
            return receipt
        if not attempted:
            raise NotDispatched('Transport setup failed before POST') from exc
        receipt.update(finished_at=_utc(), elapsed_seconds=time.monotonic() - began)
        raise Unsettled(type(exc).__name__ + ': ' + str(exc), receipt) from exc
    finally:
        if settled or not attempted:
            _LANE.release()
