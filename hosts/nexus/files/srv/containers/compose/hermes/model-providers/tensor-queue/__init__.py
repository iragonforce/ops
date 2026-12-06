"""Relay tool-free Hermes analyst briefs to the isolated Tensor worker."""

import hashlib
import json
import re
import socket
import struct
import time
from types import SimpleNamespace
from uuid import UUID, uuid4

from openai.types.chat import ChatCompletion
from providers import register_provider
from providers.base import ProviderProfile
from tools.context import agent_tools_disabled


MODEL = "qwen3.8-27b-iq3"
# Hermes requires an HTTP-shaped route identity. The strict client uses only the fixed socket.
ENDPOINT = "http://127.0.0.1:1/nexus-tensor-handoff"
SOCKET_PATH = "/opt/data/runtime/tensor-handoff/worker.sock"
WORKER_UID = 28081
FRAME_BYTES = 128 * 1024
BRIEF_BYTES = 8192
PENDING_SECONDS = 9
RUNNING_SECONDS = 125
RECOVERY_GOAL = re.compile(r"Recover Tensor job ([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")
SOURCE_PREFIX = "Tensor source v1\n"
STATES = {"pending", "retry", "running", "completed", "failed", "cancelled"}


def _exchange(request):
    frame = json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(7)
        connection.connect(SOCKET_PATH)
        credentials = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        if struct.unpack("3i", credentials)[1] != WORKER_UID:
            raise PermissionError("Unexpected Tensor worker identity")
        connection.sendall(frame)
        with connection.makefile("rb") as stream:
            raw = stream.readline(FRAME_BYTES + 1)
    if len(raw) > FRAME_BYTES or not raw.endswith(b"\n"):
        raise ValueError("Invalid Tensor worker frame")
    response = json.loads(raw)
    if not isinstance(response, dict):
        raise ValueError("Invalid Tensor worker response")
    return response


def _status(job_id, state):
    return f"Tensor job {job_id}: {state}. No model evidence was returned."


def _run(brief, closed):
    recovery = RECOVERY_GOAL.fullmatch(brief)
    job_id = str(UUID(recovery[1])) if recovery else None
    request = {"op": "result", "job_id": job_id}
    if job_id is None and brief.startswith(SOURCE_PREFIX):
        try:
            spec = json.loads(brief[len(SOURCE_PREFIX):])
        except (ValueError, RecursionError):
            return "Tensor source handoff requires a single valid JSON object. No inference submitted."
        request = {"op": "source", "source": spec}
    elif job_id is None:
        # Same model and exact brief are one operation, including after an ambiguous transport failure.
        fingerprint = hashlib.sha256(f"nexus-tensor-analyst-v1\0{MODEL}\0{brief}".encode()).digest()
        request = {"op": "submit", "request_id": str(UUID(bytes=fingerprint[:16], version=4)), "prompt": brief}
    pending_until = time.monotonic() + PENDING_SECONDS
    running_until = time.monotonic() + RUNNING_SECONDS
    while not closed():
        try:
            response = _exchange(request)
            if "error" in response:
                if request["op"] == "source" or job_id:
                    error = response["error"]
                    if isinstance(error, str) and len(error) <= 620:
                        return f"Tensor analyst: {error}. No model evidence was returned."
                return _status(job_id, "unavailable") if job_id else "Tensor analyst unavailable. No model evidence was returned."
            returned_id, state = response["job_id"], response["state"]
            if not isinstance(returned_id, str) or str(UUID(returned_id)) != returned_id:
                raise ValueError("Invalid Tensor job receipt")
            if state not in STATES or (job_id and returned_id != job_id):
                raise ValueError("Unexpected Tensor job status")
        except (OSError, TypeError, ValueError, KeyError):
            return _status(job_id, "unavailable") if job_id else "Tensor analyst unavailable. No model evidence was returned."
        job_id = returned_id
        if state == "completed":
            if request["op"] == "result":
                result = response.get("result")
                return result if isinstance(result, str) and result.strip() else _status(job_id, "empty result")
        elif state in {"failed", "cancelled", "retry"}:
            return _status(job_id, state)
        elif time.monotonic() >= (running_until if state == "running" else pending_until):
            return _status(job_id, state)
        else:
            time.sleep(5 if state == "running" else 2)
        request = {"op": "result", "job_id": job_id}
    return _status(job_id, "interrupted") if job_id else "Tensor analyst interrupted before a receipt was available."


class Client:
    def __init__(self, base_url):
        if str(base_url).rstrip("/") != ENDPOINT:
            raise ValueError("Invalid Tensor analyst route identity")
        self.base_url = ENDPOINT
        self.chat = SimpleNamespace(completions=self)
        self._closed = False

    def close(self):
        self._closed = True

    def is_closed(self):
        return self._closed

    def with_options(self, **options):
        if "base_url" in options and str(options["base_url"]).rstrip("/") != ENDPOINT:
            raise ValueError("Invalid Tensor analyst route identity")
        return self

    def create(self, *, model, messages, tools=None, stream=False, **kwargs):
        if not agent_tools_disabled() or model != MODEL or tools or stream or kwargs.get("functions"):
            raise ValueError("Tensor accepts only tool-free delegated analyst requests")
        if any(message.get("role") not in {"system", "developer", "user"} for message in messages):
            raise ValueError("Tensor accepts one new text brief")
        user = [message.get("content") for message in messages if message.get("role") == "user"]
        if len(user) != 1 or not isinstance(user[0], str) or not 1 <= len(user[0].encode()) <= BRIEF_BYTES:
            raise ValueError("Tensor accepts one text brief of up to 8192 UTF-8 bytes")
        return ChatCompletion.model_validate({
            "id": str(uuid4()), "created": int(time.time()), "model": MODEL, "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": _run(user[0], self.is_closed)},
                         "finish_reason": "stop"}],
        })


class TensorQueueProfile(ProviderProfile):
    def create_client(self, **client_kwargs):
        return Client(client_kwargs.get("base_url"))

    def resolve_api_key_secret(self):
        # The client ignores this registry marker. The kernel authenticates the socket peer.
        return "nexus-tensor-worker-socket", "unix-peer-credentials"

    def get_model_context_length(self, model):
        # Match the live llama.cpp context. The brief limit is enforced separately.
        return 64000 if model == MODEL else None


register_provider(TensorQueueProfile(
    name="tensor-queue",
    display_name="Isolated Tensor analyst",
    base_url=ENDPOINT,
    auth_type="api_key",
    # Hermes mirrors api_key provider profiles only when they declare a variable.
    # The provider returns a non-secret sentinel instead.
    env_vars=("NEXUS_TENSOR_QUEUE_KEY",),
    ambient_credentials=True,
    strict_client=True,
    hidden=True,
    supports_streaming=False,
    supports_health_check=False,
    supports_model_listing=False,
    supports_vision=False,
))
