"""Queue Git-backed memory requests from the default Hermes profile."""
from collections import OrderedDict
import logging
import os
from pathlib import Path
import sys
from threading import Lock

from hermes_constants import get_hermes_home

HOME = Path('/opt/data')
MARKER = HOME / 'state/qdrant-memory/session-close-trigger'
SCRIPTS = HOME / 'workspace/ops/shared/scripts'
SEARCH_TOOL = 'mcp__qdrant_memory__knowledge_search'
PLATFORMS = frozenset({'cli', 'tui', 'photon'})
COMPACTION_PLATFORMS = PLATFORMS | {'local'}
MAX_TURN_QUERIES = 128
MAX_QUERY_CHARS = 256
CURRENT_ORIGINS = ('ops', 'hermes_atomic')
logger = logging.getLogger(__name__)
_queries = OrderedDict()
_query_lock = Lock()


def _default_profile():
    return Path(get_hermes_home()).resolve() == HOME


def _wake_reconciler():
    if not MARKER.is_file() or MARKER.is_symlink():
        return
    # PathChanged observes close-after-write; utime() alone is metadata-only
    # and need not wake systemd.path. Keep a single byte, never a transcript.
    fd = os.open(MARKER, os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0))
    try:
        os.write(fd, b'1')
    finally:
        os.close(fd)


def _atomic_memory():
    scripts = str(SCRIPTS)
    if scripts not in sys.path:
        sys.path.append(scripts)
    import hermes_atomic_memory
    return hermes_atomic_memory


def _enqueue(messages, *, trigger, query=None):
    try:
        if _atomic_memory().enqueue_from_messages(messages, trigger=trigger, query=query):
            _wake_reconciler()
    except Exception as exc:
        logger.warning('Qdrant memory lifecycle capture failed (%s)', type(exc).__name__)


def on_session_finalize(**kwargs):
    if kwargs.get('session_id') and _default_profile():
        _wake_reconciler()


def on_post_tool_call(*, tool_name=None, session_id=None, turn_id=None, status=None, args=None):
    if (tool_name != SEARCH_TOOL or status not in ('ok', 'error') or not session_id or not turn_id
            or not _default_profile()):
        return
    if not isinstance(args, dict) or args.get('current', True) is not True:
        return
    origins = args.get('origins')
    if origins is not None and (
        not isinstance(origins, list) or not origins or any(origin not in CURRENT_ORIGINS for origin in origins)
    ):
        return
    query = args.get('query')
    if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS:
        return
    try:
        query = _atomic_memory().safe_query(query)
    except (ImportError, OSError):
        return
    if query is None:
        return
    with _query_lock:
        _queries.setdefault(turn_id, query)
        if len(_queries) > MAX_TURN_QUERIES:
            _queries.popitem(last=False)


def on_pre_compaction(*, session_id=None, turn_id=None, platform=None, messages=()):
    if session_id and platform in COMPACTION_PLATFORMS and _default_profile():
        with _query_lock:
            query = _queries.get(turn_id)
        _enqueue(messages, trigger='pre_compaction', query=query)


def on_post_llm_call(*, session_id=None, turn_id=None, platform=None, completed=False,
                     user_message=None, assistant_response=None):
    if not session_id or not turn_id or platform not in PLATFORMS or not _default_profile():
        return
    with _query_lock:
        query = _queries.pop(turn_id, None)
    if completed is not True or query is None:
        return
    if isinstance(assistant_response, str):
        from agent.agent_runtime_helpers import strip_think_blocks
        assistant_response = strip_think_blocks(None, assistant_response)
    messages = [
        {'role': role, 'content': content}
        for role, content in (('user', user_message), ('assistant', assistant_response))
        if isinstance(content, str) and content.strip()
    ]
    if messages:
        _enqueue(messages, trigger='investigation', query=query)


def register(ctx):
    ctx.register_hook('on_session_finalize', on_session_finalize)
    ctx.register_hook('post_tool_call', on_post_tool_call)
    ctx.register_hook('post_llm_call', on_post_llm_call)
    ctx.register_hook('pre_compaction', on_pre_compaction)
