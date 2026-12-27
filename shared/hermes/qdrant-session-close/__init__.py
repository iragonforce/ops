"""Queue Git-backed requests and observe retrieval in the default Hermes profile."""
from collections import OrderedDict
import json
import logging
import os
from pathlib import Path
import re
import sys
from threading import Lock
from uuid import uuid4

from hermes_constants import get_hermes_home

HOME = Path('/opt/data')
MARKER = HOME / 'state/qdrant-memory/session-close-trigger'
SCRIPTS = HOME / 'workspace/ops/shared/scripts'
SEARCH_TOOL = 'mcp__qdrant_memory__knowledge_search'
DISCOVERY_TOOLS = frozenset({'terminal', 'read_file', 'search_files', 'execute_code',
                             'browser_exec', 'web_extract', 'local_intelligence'})
PLATFORMS = frozenset({'cli', 'tui', 'photon'})
COMPACTION_PLATFORMS = PLATFORMS | {'local'}
COMPLETION_PLATFORMS = COMPACTION_PLATFORMS | {'desktop'}
MAX_TURN_QUERIES = 128
MAX_QUERY_CHARS = 256
FOLLOWUP_TURNS = 3
FOLLOWUP_ROWS = 160
CURRENT_ORIGINS = ('ops', 'hermes_atomic')
GIT_PUSH = re.compile(r'\bgit\b[^\r\n;|&]*\bpush\b')
GIT_PUSH_UPDATE = re.compile(r'(?m)^To [^\r\n]+\r?\n[ +*]+[^\r\n]+ -> \S+')
logger = logging.getLogger(__name__)
_queries = OrderedDict()
_lookups = OrderedDict()
_followups = OrderedDict()
_query_lock = Lock()


def _default_profile():
    return Path(get_hermes_home()).resolve() == HOME


def _wake_reconciler():
    if not MARKER.is_file() or MARKER.is_symlink():
        return False
    # The path unit observes close-after-write, not a metadata-only utime.
    fd = os.open(MARKER, os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0))
    try:
        os.write(fd, b'1')
    finally:
        os.close(fd)
    return True


def _publication_hint(args, status, result):
    """Recognize a positive Git update; the writer still verifies published refs."""
    command = args.get('command') if isinstance(args, dict) else None
    if status != 'ok' or not isinstance(command, str) or '--dry-run' in command:
        return False
    if not GIT_PUSH.search(command):
        return False
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            return False
    if not isinstance(result, dict) or type(result.get('exit_code')) is not int or result['exit_code'] != 0:
        return False
    output = result.get('output')
    return isinstance(output, str) and bool(GIT_PUSH_UPDATE.search(output))


def _request_discovery(trace):
    if trace and trace.get('woken'):
        return
    try:
        if _wake_reconciler():
            if trace:
                trace['woken'] = True
            _audit().emit('INFO', 'Publication', 'DISCOVERY_REQUESTED',
                          lookup_id=trace['id'] if trace else None)
    except (ImportError, OSError) as exc:
        logger.warning('Qdrant memory discovery wake failed (%s)', type(exc).__name__)


def _atomic_memory():
    scripts = str(SCRIPTS)
    if scripts not in sys.path:
        sys.path.append(scripts)
    import hermes_atomic_memory
    return hermes_atomic_memory


def _audit():
    _atomic_memory()  # uses the managed scripts directory, not ambient cwd
    import memory_pipeline_log
    return memory_pipeline_log


def _enqueue(messages, *, trigger, query=None, lookup_id=None):
    try:
        memory = _atomic_memory()
        requests = memory.enqueue_from_messages(messages, trigger=trigger, query=query)
        if requests:
            _wake_reconciler()
        if lookup_id:
            # The gateway may already hold the old atomic module after a plugin
            # reload. Link its compatible request receipts without reloading it.
            audit = _audit()
            for task_id in requests:
                task = memory.read_task(memory.DEFAULT_STATE, task_id)
                revision, source = task['revision'], task['source']
                blob = task.get('blob')
                if blob is None:  # old accepted receipt or cached writer code
                    try:
                        blob = memory.git(memory.DEFAULT_REPO, 'rev-parse', '--verify',
                                          f'{revision}:{source}').decode().strip()
                    except Exception as exc:
                        logger.debug('Memory audit blob readback failed (%s)', type(exc).__name__)
                audit.emit('INFO', 'Publication', 'LOOKUP_SOURCE_LINKED', lookup_id=lookup_id,
                           task_id=task_id, source=source, revision=revision, blob=blob,
                           repository=memory.REPOSITORY)
    except Exception as exc:
        logger.warning('Qdrant memory lifecycle capture failed (%s)', type(exc).__name__)


def on_session_finalize(**kwargs):
    if kwargs.get('session_id') and not str(kwargs['session_id']).startswith('embed-') and _default_profile():
        _wake_reconciler()


def _lookup_metadata(result):
    if isinstance(result, str) and len(result) <= 128 * 1024:
        try:
            result = json.loads(result)
        except ValueError:
            offset = result.find('\n{')
            if offset < 0:
                return {}
            try:
                result, _ = json.JSONDecoder().raw_decode(result[offset + 1:])
            except ValueError:
                return {}
    if not isinstance(result, dict):
        return {}
    meta = result.get('structuredContent')
    return meta if isinstance(meta, dict) else {}


def _observe_lookup(key, args, status, result, duration_ms):
    audit = _audit()
    meta = _lookup_metadata(result)
    lookup = meta.get('lookup_id')
    from_adapter = isinstance(lookup, str) and audit.HEX.fullmatch(lookup)
    lookup = lookup if from_adapter else uuid4().hex
    candidates = []
    if from_adapter and meta.get('status') == 'ok' and isinstance(meta.get('candidates'), list):
        for row in meta['candidates'][:6]:
            if not isinstance(row, dict):
                continue
            pid, source = row.get('point_id'), row.get('source')
            if (isinstance(pid, str) and audit.UUID.fullmatch(pid) and isinstance(source, str)
                    and (audit.SAFE['source'].fullmatch(source) or source == 'AGENTS.md')):
                candidates.append((pid, source))
    with _query_lock:
        if key in _lookups:
            return
        _lookups[key] = {'id': lookup, 'candidates': candidates, 'fallback': False,
                         'repository': args.get('repository') or 'iragonforce/ops',
                         'ops': args.get('repository') in (None, 'iragonforce/ops')}
        if len(_lookups) > MAX_TURN_QUERIES:
            _lookups.popitem(last=False)
    if not from_adapter:
        audit.emit('ERROR' if status == 'error' else 'WARNING', 'Lookup',
                   'TOOL_UNAVAILABLE' if status == 'error' else 'METADATA_UNAVAILABLE',
                   lookup_id=lookup, elapsed_ms=duration_ms)


def _preceding_investigation(history):
    """Find a recent completed-turn lookup followed by a read, without copying evidence."""
    if not isinstance(history, (list, tuple)) or not history or not isinstance(history[-1], dict):
        return None
    if history[-1].get('role') != 'user':
        return None
    turns = 0
    fallback = answered = False
    for row in reversed(history[-(FOLLOWUP_ROWS + 1):-1]):
        if not isinstance(row, dict):
            continue
        role = row.get('role')
        if role == 'user':
            turns += 1
            if turns >= FOLLOWUP_TURNS:
                break
            fallback = answered = False
        elif role == 'assistant' and not row.get('tool_calls') and row.get('content'):
            answered = True
        elif role == 'tool' and answered:
            tool = row.get('name') or row.get('tool_name')
            if tool == SEARCH_TOOL and fallback:
                lookup = _lookup_metadata(row.get('content')).get('lookup_id')
                return {'id': lookup if isinstance(lookup, str) and re.fullmatch('[0-9a-f]{32}', lookup) else None}
            if isinstance(tool, str) and tool in DISCOVERY_TOOLS:
                fallback = True
    return None


def on_pre_llm_call(*, session_id=None, turn_id=None, platform=None, conversation_history=None, **kwargs):
    if not session_id or str(session_id).startswith('embed-') or not turn_id or platform not in COMPLETION_PLATFORMS or not _default_profile():
        return None
    prior = _preceding_investigation(conversation_history)
    if prior is None:
        return None
    with _query_lock:
        key = (session_id, turn_id)
        if key not in _followups:
            _followups[key] = prior
            if len(_followups) > MAX_TURN_QUERIES:
                _followups.popitem(last=False)
    try:
        _audit().emit('INFO', 'Publication', 'FOLLOWUP_REVIEW', lookup_id=prior['id'])
    except (ImportError, OSError):
        pass
    return {'context': (
        'Nexus memory closeout: If this follow-up confirms, refutes, or supplies the missing verification '
        'for the recent investigation, apply the existing required memory closeout before acknowledging it, '
        'even if the user only reports that a test or workaround worked. Verify applicable public evidence, '
        'then publish a new durable public-safe finding only when authorized. Do not repeat the lookup for '
        'the same investigation, publish private observations or raw chat, or override read-only, plan-only, '
        'or no-publication constraints. If unrelated, inconclusive or already recorded, do not write memory.'
    )}


def on_post_tool_call(*, tool_name=None, session_id=None, turn_id=None, status=None, args=None,
                      result=None, duration_ms=0, **kwargs):
    if not session_id or str(session_id).startswith('embed-') or not turn_id or not _default_profile():
        return
    key = (session_id, turn_id)
    if tool_name in DISCOVERY_TOOLS:
        with _query_lock:
            trace = _lookups.get(key)
            prior = _followups.get(key)
            first_fallback = bool(trace and not trace['fallback'])
            if first_fallback:
                trace['fallback'] = True
                trace['review'] = not trace['candidates']
        if first_fallback and trace is not None:
            try:
                _audit().emit('INFO', 'Fallback', 'DISCOVERY_TOOL_OBSERVED', lookup_id=trace['id'])
                if trace.get('review'):
                    _audit().emit('WARNING', 'Fallback', 'GAP_REVIEW_REQUIRED', lookup_id=trace['id'])
            except (ImportError, OSError):
                pass
        if tool_name == 'terminal' and _publication_hint(args, status, result):
            _request_discovery(trace or prior)
        return
    if tool_name != SEARCH_TOOL or status not in ('ok', 'error'):
        return
    if not isinstance(args, dict) or args.get('current', True) is not True:
        return
    origins = args.get('origins')
    if origins is not None and (
        not isinstance(origins, list) or not origins or any(origin not in CURRENT_ORIGINS for origin in origins)
    ):
        return
    if result is not None:
        try:
            _observe_lookup(key, args, status, result, duration_ms)
        except (ImportError, OSError, ValueError):
            pass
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
        _queries.setdefault(key, query)
        if len(_queries) > MAX_TURN_QUERIES:
            _queries.popitem(last=False)


def on_pre_compaction(*, session_id=None, turn_id=None, platform=None, messages=(), **kwargs):
    if session_id and not str(session_id).startswith('embed-') and platform in COMPACTION_PLATFORMS and _default_profile():
        with _query_lock:
            query = _queries.get((session_id, turn_id))
            trace = _lookups.get((session_id, turn_id))
        if trace and trace['fallback']:
            _request_discovery(trace)
        _enqueue(messages, trigger='pre_compaction', query=query)


def _gap_outcome(trace, text):
    """Accept only an exact published GitHub line in the scoped repository, never timing."""
    if not trace.get('review'):
        return
    try:
        audit = _audit()
        pattern = r'https://github\.com/([a-z0-9_./-]+)/blob/([a-f0-9]{40})/(docs/current/[\w./-]+\.md)#L([1-9]\d{0,5})\b'
        for repo, rev, source, line in re.findall(pattern, text[:16000])[:4]:
            if repo != trace.get('repository'):
                continue
            memory = _atomic_memory()
            project = None
            if repo != memory.REPOSITORY:
                project = memory.registered_projects(memory.DEFAULT_REPO, memory.DEFAULT_STATE).get(repo)
                if not project:
                    continue
            root = project.repo if project else memory.DEFAULT_REPO
            if (project.revision() if project else memory.published_revision(root)) != rev:
                continue
            task = {'revision': rev, 'source': source, 'observed_at': ''}
            for pid, payload in memory.deterministic_records(project, task, repo=root):
                if payload['line_start'] == int(line):
                    blob = memory.git(root, 'rev-parse', '--verify', rev + ':' + source).decode().strip()
                    audit.emit('INFO', 'Publication', 'GAP_SOURCE_LINKED', lookup_id=trace['id'],
                               repository=repo, source=source, revision=rev, point_id=pid, blob=blob)
                    return
    except Exception as exc:
        logger.debug('Gap source unavailable (%s)', type(exc).__name__)
    try:
        _audit().emit('WARNING', 'Fallback', 'GAP_UNRESOLVED', lookup_id=trace['id'])
    except (ImportError, OSError):
        pass


def on_post_llm_call(*, session_id=None, turn_id=None, platform=None, completed=False,
                     user_message=None, assistant_response=None, **kwargs):
    if not session_id or str(session_id).startswith('embed-') or not turn_id or platform not in COMPLETION_PLATFORMS or not _default_profile():
        return
    with _query_lock:
        key = (session_id, turn_id)
        query = _queries.pop(key, None)
        trace = _lookups.pop(key, None)
        _followups.pop(key, None)
    if not trace and (completed is not True or query is None):
        return
    if isinstance(assistant_response, str):
        from agent.agent_runtime_helpers import strip_think_blocks
        assistant_response = strip_think_blocks(None, assistant_response)
    if trace:
        text = assistant_response if isinstance(assistant_response, str) else ''
        cited = [(p, s) for p, s in trace['candidates'] if p in text]
        if not cited:
            cited = [(p, s) for p, s in trace['candidates'] if s in text]
        if completed is not True:
            level, code = 'WARNING', 'TURN_INCOMPLETE'
        elif trace['fallback']:
            level, code = 'INFO', 'ANSWER_AFTER_DISCOVERY'
        elif cited:
            level, code = 'INFO', 'CITED_WITHOUT_FALLBACK'
        else:
            level, code = 'WARNING', 'ANSWER_UNCLASSIFIED'
        try:
            p, s = cited[0] if len(cited) == 1 else (None, None)
            _audit().emit(level, 'Answer', code, lookup_id=trace['id'], point_id=p, source=s,
                          points=[p for p, _ in cited])
        except (ImportError, OSError):
            pass
    # A cited shortcut consumed existing evidence. It did not create another investigation.
    if trace and code == 'CITED_WITHOUT_FALLBACK':
        return
    if completed is True and trace and trace['fallback']:
        _request_discovery(trace)
        _gap_outcome(trace, text)
    if completed is not True or query is None or platform not in PLATFORMS:
        return
    messages = [
        {'role': role, 'content': content}
        for role, content in (('user', user_message), ('assistant', assistant_response))
        if isinstance(content, str) and content.strip()
    ]
    if messages:
        lookup = trace['id'] if trace and trace['ops'] and trace['fallback'] else None
        _enqueue(messages, trigger='investigation', query=query, lookup_id=lookup)


def on_session_end(*, session_id=None, turn_id=None, platform=None, completed=False,
                   failed=False, interrupted=False):
    # Runtime turn-end backstop when the response hook didn't consume the trace.
    # Only wake Git discovery; do not inspect the transcript or claim a write.
    if not session_id or str(session_id).startswith('embed-') or not turn_id or platform not in COMPLETION_PLATFORMS or not _default_profile():
        return
    key = (session_id, turn_id)
    with _query_lock:
        trace = _lookups.pop(key, None)
        _queries.pop(key, None)
        _followups.pop(key, None)
    if completed is True and not failed and not interrupted and trace and trace['fallback']:
        _request_discovery(trace)
        _gap_outcome(trace, '')


def register(ctx):
    ctx.register_hook('on_session_finalize', on_session_finalize)
    ctx.register_hook('on_session_end', on_session_end)
    ctx.register_hook('post_tool_call', on_post_tool_call)
    ctx.register_hook('pre_llm_call', on_pre_llm_call)
    ctx.register_hook('post_llm_call', on_post_llm_call)
    ctx.register_hook('pre_compaction', on_pre_compaction)
