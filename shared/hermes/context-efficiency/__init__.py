"""Keep terminal evidence retrievable and resume from a durable project checkpoint."""

from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import sqlite3
import stat
import subprocess
from uuid import uuid4


PREVIEW_CHARS = 4_000
DIAGNOSTIC_CHARS = 2_000
HISTORY_BYTES = 64 * 1024
CHECKPOINT_BYTES = 8_192
DIAGNOSTIC = re.compile(
    r"\b(?:errors?|fail(?:ed|ure)?|denied|unauthori[sz]ed|warn(?:ing)?|"
    r"security|critical|fatal|check|acceptance|verified|verification)\b", re.I,
)
TASK_ID = re.compile(r"t_[0-9a-f]{8}")
COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
CHECKPOINT_FIELDS = ("requirements", "decisions", "completed", "outstanding")
GIT_REPOSITORY_ENV = frozenset({
    "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
})
OPS_ORIGINS = frozenset({
    "https://github.com/iragonforce/ops.git", "git@github.com:iragonforce/ops.git",
})
OPS_REF = "refs/remotes/origin/consolidate"
MILESTONE_PATH = re.compile(r"docs/changes/[a-z0-9][a-z0-9_.-]*\.md")
MILESTONE_FENCE = "```json context-handoff"
MILESTONE_BYTES = 32 * 1024
MILESTONE_LISTS = ("requirements", "constraints", "approvals", "verified", "outstanding")
UNSETTLED_STATES = frozenset({
    "pending", "queued", "running", "in_progress", "submitted", "dispatched", "accepted",
    "pending_approval", "yielded_to_background", "timeout", "timed_out", "interrupted",
    "cancelled", "canceled", "unknown", "uncertain", "in_flight", "started", "retrying",
})


def _ordinary_session():
    from agent.delegation_context import is_delegated_child_context
    return not is_delegated_child_context() and not os.environ.get("HERMES_KANBAN_TASK")


def _private_spill_read(path, directory, *, pattern=r"out-[\d-]+-[0-9a-f]+\.log", max_bytes=None):
    if path.parent != directory or not re.fullmatch(pattern, path.name):
        raise ValueError("Unexpected terminal spill path")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077
                or max_bytes is not None and info.st_size > max_bytes):
            raise ValueError("Terminal spill must be a private regular file")
        return stream.read()


def terminal_preview(*, tool_name, result, session_id=None, **_):
    """Shorten a successful local result after the terminal's redaction and evidence pass."""
    if tool_name != "terminal" or not session_id or not isinstance(result, str):
        return None
    from hermes_cli.config import load_config_readonly
    from tools.context import host_feature_enabled

    if not host_feature_enabled("tool_host_artifacts") or not _ordinary_session():
        return None
    if (load_config_readonly().get("terminal") or {}).get("backend", "local") != "local":
        return None
    try:
        report = json.loads(result)
        if not isinstance(report, dict) or report.get("exit_code") != 0:
            return None
        output = report.get("output")
        if not isinstance(output, str) or len(output) <= PREVIEW_CHARS or report.get("error"):
            return None
        if any(report.get(key) for key in ("hint", "sudo_auth_failed", "environment_recreated", "cwd_fallback")):
            return None

        from hermes_constants import get_hermes_home
        from session_rules.media import SPILLOVER_SUBDIR
        from tools.results import truncate_head_tail, truncation_notice
        from utils.spill_safety import write_text_exclusive

        home = get_hermes_home()
        original = output
        if source := report.get("full_output_path"):
            original = _private_spill_read(Path(source), home / "cache" / "terminal-output")
        elif " TRUNCATED - " in output:
            return None
        diagnostics = [
            f"L{number}: {line}" for number, line in enumerate(original.splitlines(), 1)
            if DIAGNOSTIC.search(line)
        ]
        if sum(len(line) + 1 for line in diagnostics) > DIAGNOSTIC_CHARS:
            return None

        archive_dir = home / SPILLOVER_SUBDIR
        archive_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if archive_dir.resolve() != home.resolve() / SPILLOVER_SUBDIR:
            return None
        archive = archive_dir / f"terminal-{uuid4().hex}.txt"
        write_text_exclusive(archive, original)
        if archive.read_bytes() != original.encode():
            archive.unlink()
            return None
        notice_allowance = len(truncation_notice(len(original), len(original)))
        report.update(
            output=truncate_head_tail(original, PREVIEW_CHARS - notice_allowance),
            output_total_chars=len(original),
            full_output_path=str(archive),
            truncation_note="Bounded preview. Read or search the cited file by line instead of rerunning the command.",
        )
        if diagnostics:
            report["diagnostics"] = diagnostics
        return json.dumps(report, ensure_ascii=False)
    except (OSError, TypeError, ValueError):
        return None


def _json_object(value):
    try:
        obj = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _validated_checkpoint(value):
    required = {
        "objective", "next_task", "revision", "paths", *CHECKPOINT_FIELDS,
    }
    if (not isinstance(value, dict) or not required <= value.keys()
            or value.keys() - required - {"evidence"}):
        return None
    if (not isinstance(value["objective"], str) or not value["objective"].strip()
            or not TASK_ID.fullmatch(str(value["next_task"]))
            or not COMMIT.fullmatch(str(value["revision"]))
            or len(json.dumps(value, ensure_ascii=False).encode()) > CHECKPOINT_BYTES):
        return None
    for key in ("paths", *CHECKPOINT_FIELDS):
        entries = value[key]
        if not isinstance(entries, list) or not entries or not all(
            isinstance(entry, str) and entry.strip() for entry in entries
        ):
            return None
    if len(value["paths"]) > 8 or any(
        PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts
        or any(ord(ch) < 32 for ch in path) for path in value["paths"]
    ):
        return None
    if "evidence" in value:
        from hermes_constants import get_hermes_home
        from session_rules.media import SPILLOVER_SUBDIR
        home = get_hermes_home()
        directory = home / SPILLOVER_SUBDIR
        files = value["evidence"]
        if (not isinstance(files, list) or len(files) > 8
                or directory.resolve() != home.resolve() / SPILLOVER_SUBDIR):
            return None
        for reference in files:
            if not isinstance(reference, str):
                return None
            source = Path(reference)
            if (source.parent != directory or not re.fullmatch(r"terminal-[a-f0-9]{32}\.txt", source.name)
                    or source.resolve() != directory.resolve() / source.name):
                return None
            info = source.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                return None
    return value


def _durable_checkpoint(arguments, receipt):
    """Read back the accepted native run and its linked next card without writing the board."""
    task_id = arguments.get("task_id")
    run_id = receipt.get("run_id")
    board = arguments.get("board")
    if (not TASK_ID.fullmatch(str(task_id)) or receipt.get("task_id") != task_id
            or run_id is not None and type(run_id) is not int or receipt.get("ok") is not True
            or board is not None and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", str(board))):
        return None
    from hermes_cli import kanban_db as kb

    db_path = kb.kanban_db_path(board)
    with closing(sqlite3.connect(db_path.absolute().as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        task = kb.get_task(conn, task_id)
        run = kb.latest_run(conn, task_id)
        if (not task or task.status != "done" or not run or run.outcome != "completed"
                or run_id is not None and run.id != run_id
                or not run.ended_at or not isinstance(run.metadata, dict)):
            return None
        checkpoint = _validated_checkpoint(run.metadata.get("context_handoff"))
        if not checkpoint:
            return None
        if run_id is None and (run.summary != arguments.get("summary")
                               or checkpoint != arguments["metadata"]["context_handoff"]):
            return None
        next_task = kb.get_task(conn, checkpoint["next_task"])
        if not next_task or next_task.assignee or task_id not in kb.parent_ids(conn, next_task.id):
            return None
    return checkpoint, run.id


def _completion_receipt(call, output):
    args = _json_object(call.get("arguments"))
    result = _json_object(output.get("output"))
    if call.get("name") == "kanban_complete":
        metadata = args.get("metadata")
        if isinstance(metadata, dict) and "context_handoff" in metadata and type(result.get("run_id")) is int:
            return args, result
        return None
    command = args.get("command")
    if call.get("name") != "terminal" or not isinstance(command, str) or result.get("exit_code") != 0:
        return None
    # The ordinary production tool catalog already includes terminal. Admit only the
    # canonical, standalone invocation of the existing Kanban CLI with no force flag.
    if not command.startswith("/opt/hermes/bin/hermes kanban "):
        return None
    try:
        argv = shlex.split(command)
    except ValueError:
        return None
    if (len(argv) != 10 or argv[:3] != ["/opt/hermes/bin/hermes", "kanban", "--board"]
            or argv[4] != "complete" or argv[6:10:2] != ["--summary", "--metadata"]
            or shlex.join(argv) != command):
        return None
    board, task_id, summary, metadata_text = argv[3], argv[5], argv[7], argv[9]
    stdout = result.get("output")
    metadata = _json_object(metadata_text)
    if ("context_handoff" not in metadata or not isinstance(stdout, str)
            or f"Completed {task_id}" not in stdout.splitlines()):
        return None
    return ({"board": board, "task_id": task_id, "summary": summary, "metadata": metadata},
            {"task_id": task_id, "ok": True})


def _pinned_sources_exist(checkpoint):
    from agent.runtime_cwd import resolve_context_cwd

    directory = resolve_context_cwd()
    if directory is None:
        return False
    revision = checkpoint["revision"]
    env = {key: value for key, value in os.environ.items() if key not in GIT_REPOSITORY_ENV}
    env["GIT_NO_LAZY_FETCH"] = "1"
    for target in (f"{revision}^{{commit}}", *(f"{revision}:{p}" for p in checkpoint["paths"])):
        result = subprocess.run(
            ["/usr/bin/git", "--no-replace-objects", "-C", str(directory), "cat-file", "-e", target],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2,
        )
        if result.returncode:
            return False
    return True


def _git_command(repo, *args):
    env = {key: value for key, value in os.environ.items() if key not in GIT_REPOSITORY_ENV}
    env["GIT_NO_LAZY_FETCH"] = "1"
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    return subprocess.check_output(
        ["/usr/bin/git", "--no-pager", "-C", str(repo), *args],
        env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2,
    )


def _git_blob(repo, target, limit):
    size = int(_git_command(repo, "cat-file", "-s", target))
    if not 0 < size <= limit:
        raise ValueError("Invalid milestone blob size")
    return _git_command(repo, "cat-file", "blob", target).decode()


def _unique_json_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate checkpoint field")
    return result


def _read_git_milestone(repo, revision, path, receipt):
    tip = ("rev-parse", "--verify", f"{OPS_REF}^{{commit}}")
    if (_git_command(repo, "rev-parse", "--show-toplevel").decode().strip() != str(repo)
            or _git_command(repo, "config", "--local", "--get-all", "remote.origin.url").decode().strip()
            not in OPS_ORIGINS
            or _git_command(repo, *tip).decode().strip() != revision
            or not _git_command(repo, "diff-tree", "--root", "-m", "--first-parent", "--no-commit-id",
                                "--name-only", "-r", revision, "--", path).strip()):
        return None
    record = _git_blob(repo, f"{revision}:{path}", MILESTONE_BYTES)
    if record.strip() != receipt.strip() or record.splitlines().count(MILESTONE_FENCE) != 1:
        return None
    block = re.search(r"(?m)^" + re.escape(MILESTONE_FENCE) + r"\n([\s\S]*?)\n```$", record)
    if not block or len(block[1].encode()) > CHECKPOINT_BYTES:
        return None
    checkpoint = json.loads(block[1], object_pairs_hook=_unique_json_object)
    fields = {"milestone", "objective", "next_action", "operation_state", "evidence", *MILESTONE_LISTS}
    if (not isinstance(checkpoint, dict) or checkpoint.keys() != fields
            or checkpoint["operation_state"] != "settled"):
        return None
    for key in ("milestone", "objective", "next_action"):
        if not isinstance(checkpoint[key], str) or not checkpoint[key].strip():
            return None
    for key in MILESTONE_LISTS:
        values = checkpoint[key]
        if not isinstance(values, list) or not values or not all(
            isinstance(value, str) and value.strip() for value in values
        ):
            return None
    evidence = checkpoint["evidence"]
    if not isinstance(evidence, list) or not 1 <= len(evidence) <= 8:
        return None
    for citation in evidence:
        if not isinstance(citation, dict) or citation.keys() != {"path", "line", "text"}:
            return None
        source, line, expected = citation["path"], citation["line"], citation["text"]
        if (not isinstance(source, str) or not source or source == path or PurePosixPath(source).is_absolute()
                or ".." in PurePosixPath(source).parts or any(ord(c) < 32 for c in source)
                or type(line) is not int or line < 1 or not isinstance(expected, str) or not expected.strip()):
            return None
        lines = _git_blob(repo, f"{revision}:{source}", 256 * 1024).splitlines()
        if line > len(lines) or lines[line - 1] != expected:
            return None
    return checkpoint if _git_command(repo, *tip).decode().strip() == revision else None


def _settled_call(call, output):
    """Unknown execution outcomes stay visible in the full request."""
    args = _json_object(call.get("arguments"))
    name = call.get("name")
    raw = output.get("output")
    if not isinstance(raw, str):
        return False
    # Native annotations can follow a terminal's leading JSON object.
    try:
        report = json.JSONDecoder().raw_decode(raw.lstrip())[0]
    except ValueError:
        report = {}
    message = report if isinstance(report, str) else raw
    if not isinstance(report, dict):
        report = {}
    if (args.get("background") or args.get("async") or report.get("approval_pending")
            or report.get("timed_out") or report.get("hermes_timed_out")
            or str(report.get("status", "")).lower() in UNSETTLED_STATES
            or str(report.get("state", "")).lower() in UNSETTLED_STATES
            or message.lstrip().startswith(
                ("Error executing tool", "[Tool execution cancelled", "[Orphan recovery:")
            )):
        return False
    if name == "terminal":
        code = report.get("exit_code")
        return type(code) is int and 0 <= code < 128 and code != 124 and not report.get("error")
    return True


def _git_readback(call, output, repo):
    if call.get("name") != "terminal":
        return None
    arguments = _json_object(call.get("arguments"))
    command = arguments.get("command")
    if not isinstance(command, str) or not command.startswith("git --no-pager -C "):
        return None
    argv = shlex.split(command)
    if len(argv) != 6 or argv[:5] != ["git", "--no-pager", "-C", str(repo), "show"]:
        return None
    revision, _, path = argv[5].partition(":")
    if not COMMIT.fullmatch(revision) or not MILESTONE_PATH.fullmatch(path) or shlex.join(argv) != command:
        return None
    receipt = _json_object(output.get("output"))
    stdout = receipt.get("output")
    if receipt.get("exit_code") != 0 or not isinstance(stdout, str):
        return None
    return revision, path, receipt


def _full_git_readback(receipt):
    reference = receipt.get("full_output_path")
    if reference is None:
        return receipt["output"]
    from hermes_constants import get_hermes_home
    from session_rules.media import SPILLOVER_SUBDIR

    home = get_hermes_home().resolve()
    directory = home / SPILLOVER_SUBDIR
    if directory.resolve() != directory:
        raise ValueError("Unexpected milestone archive directory")
    return _private_spill_read(
        Path(reference), directory, pattern=r"terminal-[a-f0-9]{32}\.txt", max_bytes=MILESTONE_BYTES,
    )


def _select_git_context(request, items, prefix, session_id):
    from agent.redact import redact_sensitive_text
    from hermes_constants import get_hermes_home

    try:
        repo = (get_hermes_home() / "workspace" / "ops").resolve(strict=True)
        pending = {}
        seen = set()
        receipts = {}
        users = []
        history_bytes = 0
        last_receipt = None
        for index in range(prefix, len(items)):
            item = items[index]
            kind = item.get("type")
            if item.get("role") == "user":
                users.append(item)
            if kind == "function_call":
                call_id = item.get("call_id")
                if not isinstance(call_id, str) or not call_id or call_id in seen:
                    return None
                seen.add(call_id)
                pending[call_id] = (index, item)
            elif kind == "function_call_output":
                position, call = pending.pop(item.get("call_id"), (None, None))
                if call is None or not _settled_call(call, item):
                    return None
                # A receipt must be the sole call/result pair in its round.
                if (history_bytes >= HISTORY_BYTES and users and not pending and position == index - 1
                        and (position == prefix or items[position - 1].get("type") != "function_call")
                        and (index + 1 == len(items) or items[index + 1].get("type") != "function_call_output")
                        and (readback := _git_readback(call, item, repo))):
                    revision, path, receipt = readback
                    receipts.setdefault(revision, set()).add(path)
                    last_receipt = index, len(users), revision, path, receipt
                history_bytes += len(item["output"].encode())
        if pending or last_receipt is None:
            return None
        index, user_count, revision, path, receipt = last_receipt
        if len(receipts[revision]) != 1:
            return None
        checkpoint = _read_git_milestone(repo, revision, path, _full_git_readback(receipt))
        if checkpoint is None:
            return None
    except (OSError, TypeError, ValueError, subprocess.SubprocessError):
        return None

    record = redact_sensitive_text(json.dumps(checkpoint, ensure_ascii=False), force=True,
                                   redact_url_credentials=True)
    marker = {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": (
        f"Accepted Git checkpoint iragonforce/ops {OPS_REF} {revision}:{path}. "
        "Verify the cited Git evidence and reconcile Git and live state before repeating any uncertain "
        "operation. Honor the preserved user instructions and approval boundaries. Continue with the "
        "recorded next action in this session. Do not replay verified work.\n" + record
    )}]}
    key = sha256(f"{request.get('prompt_cache_key') or session_id}:git:{revision}:{path}".encode()).hexdigest()[:48]
    return {"request": {**request, "input": [*items[:prefix], *users[:user_count], marker, *items[index + 1:]],
                        "prompt_cache_key": key},
            "source": "context-efficiency", "reason": "verified Git milestone"}


def select_project_context(*, request, api_mode, session_id, **_):
    """Start a new provider context while the ordinary session keeps its durable transcript."""
    if api_mode != "codex_responses" or not session_id or request.get("previous_response_id"):
        return None
    from tools.context import host_feature_enabled
    if not host_feature_enabled("context_files") or not _ordinary_session():
        return None
    items = request.get("input")
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        return None
    if any(item.get("type") == "compaction" for item in items):
        return None
    # Lead developer messages carry the host's policy. A special message elsewhere is an
    # unknown boundary, so keep the original request if selection would remove it.
    prefix = 0
    while prefix < len(items) and items[prefix].get("role") in ("system", "developer"):
        prefix += 1
    historical_bytes = 0
    last_user = None
    candidate = None
    for index in range(prefix, len(items)):
        call = items[index]
        if call.get("role") in ("system", "developer"):
            return None
        if call.get("role") == "user":
            last_user = index
        if (historical_bytes < HISTORY_BYTES and call.get("type") == "function_call_output"
                and isinstance(call.get("output"), str)):
            historical_bytes += len(call["output"].encode())
        if (historical_bytes < HISTORY_BYTES or last_user is None or index + 1 == len(items)
                or call.get("type") != "function_call"
                or call.get("name") not in ("kanban_complete", "terminal")):
            continue
        output = items[index + 1]
        if (items[index - 1].get("type") == "function_call"
                or index + 2 < len(items) and items[index + 2].get("type") == "function_call_output"
                or not call.get("call_id") or output.get("type") != "function_call_output"
                or output.get("call_id") != call["call_id"]):
            continue
        if completion := _completion_receipt(call, output):
            candidate = (index + 2, last_user, *completion)
    if candidate is None:
        return _select_git_context(request, items, prefix, session_id)
    keep_from, prior_user, args, receipt = candidate
    try:
        accepted = _durable_checkpoint(args, receipt)
        if not accepted or not _pinned_sources_exist(accepted[0]):
            return None
        checkpoint, run_id = accepted
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
        return None

    from agent.redact import redact_sensitive_text

    record = redact_sensitive_text(json.dumps(checkpoint, ensure_ascii=False), force=True,
                                   redact_url_credentials=True)
    note = (
        f"Accepted Kanban checkpoint {receipt['task_id']} (run {run_id}). "
        "Use this record as project evidence. Verify exact sources at the pinned Git revision. "
        "Continue the linked stage with the outstanding work. Reconcile observed state before "
        "any consequential action and do not replay the completed operations.\n" + record
    )
    marker = {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": note}]}
    key = sha256(f"{request.get('prompt_cache_key') or session_id}:{args.get('board')}:{run_id}".encode()).hexdigest()[:48]
    return {"request": {**request, "input": [*items[:prefix], items[prior_user], marker, *items[keep_from:]],
                        "prompt_cache_key": key},
            "source": "context-efficiency", "reason": "verified Kanban and Git milestone"}


def register(ctx):
    from . import local_intelligence

    local_intelligence.register(ctx)
    ctx.register_hook("transform_tool_result", terminal_preview)
    ctx.register_middleware("llm_request", select_project_context)
    ctx.register_system_prompt_section(
        "project-evidence",
        "Batch independent inspections. Reuse evidence pinned to the same revision and recheck live "
        "or post-change state. Prefer targeted log excerpts and read cited artifacts instead of rerunning. "
        "For a verified, separable stage in a long project, complete the native Kanban card in a standalone "
        "kanban_complete with an explicit board and metadata.context_handoff, or one terminal command: "
        "/opt/hermes/bin/hermes kanban --board BOARD complete TASK --summary SUMMARY --metadata JSON. "
        "Shell-quote each argument as shlex.join does. Record context_handoff with objective, "
        "requirements, decisions, completed, outstanding, next_task (linked, unassigned), revision (full Git "
        "commit), paths (repo-relative), and optional evidence (private terminal archive paths). Use lists of "
        "strings for requirements, decisions, completed, outstanding, paths and evidence. Record exact citations "
        "and verified effects so the next stage can continue without replaying work.",
        max_chars=1_200,
    )
    ctx.register_system_prompt_section(
        "git-milestone",
        "For a separable verified infrastructure milestone with work remaining, use the Git checkpoint "
        "in ops instead of creating cards just to change context. See docs/current/hermes-git-context-handoff.md "
        "in the authoritative ops checkout for the schema. In the existing change record add one "
        "```json context-handoff block. Include the original objective, requirements, constraints, approvals, "
        "verified results with pinned line evidence, outstanding work and next action. Record operation_state "
        "as settled only after checking that all operations finished and their outcomes are reconciled. "
        "Keep secrets and transcripts out of Git. Once the record is published and the authoritative checkout's "
        "origin/consolidate is refreshed, use a standalone terminal call with the full published SHA: "
        "git --no-pager -C /opt/data/workspace/ops show SHA:docs/changes/RECORD.md. The same session will "
        "continue. Never repeat an uncertain operation without reconciling Git and live state.",
        max_chars=1_200,
    )
