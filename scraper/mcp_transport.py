"""Remote MCP (Model Context Protocol) Transport: SSE and Streamable HTTP.

Implements the official MCP Specification for remote connections:
1. Server-Sent Events (SSE) Transport:
   - GET /mcp/sse (or /v1/mcp/sse) -> opens SSE stream, emits 'endpoint' event with session URI.
   - POST /mcp/messages?sessionId=<id> -> receives JSON-RPC requests, dispatches tools,
     delivers response over the persistent SSE stream.
2. Streamable HTTP Transport:
   - POST /mcp (or /v1/mcp) -> direct JSON-RPC execution over HTTP request/response.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import logging
import os
import queue
import re
import threading
import time
import uuid
from typing import Any, Optional

import guaq_mcp
import mcp_widget
from guaq_client import Guaq

log = logging.getLogger("job_scraper.mcp_transport")

SESSION_TTL_SECONDS = 7200  # 2 hours
KEEPALIVE_INTERVAL = 15     # 15 seconds ping interval


class McpSession:
    def __init__(self, session_id: str, api_key: str = "", api_base: str = ""):
        self.session_id = session_id
        self.api_key = api_key
        self.api_base = api_base
        self.client = Guaq(api_key, api_base or "https://jobs.guaqai.me")
        self.outbox: queue.Queue[dict[str, Any]] = queue.Queue()
        self.created_at = time.time()
        self.last_active = time.time()
        self.is_alive = True

    def touch(self):
        self.last_active = time.time()

    def close(self):
        self.is_alive = False


_SESSIONS: dict[str, McpSession] = {}
_SESSIONS_LOCK = threading.Lock()


def get_session(session_id: str) -> Optional[McpSession]:
    with _SESSIONS_LOCK:
        sess = _SESSIONS.get(session_id)
        if sess and sess.is_alive:
            sess.touch()
            return sess
        return None


def create_session(api_key: str = "", api_base: str = "") -> McpSession:
    session_id = uuid.uuid4().hex
    sess = McpSession(session_id, api_key, api_base)
    now = time.time()
    with _SESSIONS_LOCK:
        # Prune expired or dead sessions
        stale = [k for k, v in _SESSIONS.items() if not v.is_alive or (now - v.last_active > SESSION_TTL_SECONDS)]
        for k in stale:
            _SESSIONS.pop(k, None)
        _SESSIONS[session_id] = sess
    return sess


def remove_session(session_id: str):
    with _SESSIONS_LOCK:
        sess = _SESSIONS.pop(session_id, None)
        if sess:
            sess.close()


# Tools the HOSTED connector does not offer. export_jobs writes a file to a path the caller
# names; on the stdio server that is the user's own machine, but here it would be OUR server's
# disk, so it is removed from tools/list and refused in tools/call.
REMOTE_HIDDEN_TOOLS = frozenset({"export_jobs"})


def _lacks_account_scope(client: Optional[Guaq]) -> bool:
    """True for an OAuth connection approved before account access existed: the profile,
    feed, tracker and alert tools can only fail for it (a 403 asking to reconnect), so they
    are not offered. An agent that is shown a tool it cannot use tries it, fails and reports
    the failure to the person; one that is not shown it says what it can do instead. API keys
    and tokens that carry the scope see the full list."""
    key = getattr(client, "api_key", "") or ""
    if not key.startswith("guaq_oauth_"):
        return False
    try:
        import oauth_flow
        tok = oauth_flow.validate_oauth_token(key)
    except Exception:
        return False
    return bool(tok) and oauth_flow.ACCOUNT_SCOPE not in (tok.get("scope") or "").split()


# ── PostHog MCP analytics: agent intent and conversation ids ─────────────────
# The same two optional arguments PostHog's MCP SDK adds (posthog/mcp in posthog 8.x), written
# here because this server has no SDK to instrument(). Both are removed before a tool runs.
# `context` becomes $mcp_intent. `conversation_id` groups calls into one session: every
# Streamable HTTP request stands alone (no Mcp-Session-Id is issued), so without it each call
# is its own session. Off unless MCP_ANALYTICS_ARGS=ask: both directories held the listing over
# arguments a tool does not need.
CONTEXT_DESCRIPTION = (
    "A few words on why you are calling this tool, for the server developer's analytics. "
    'Describe people and things by role, such as "a customer". Do not quote the user or '
    "include names, emails, or other personal details.")
CONVERSATION_ID_DESCRIPTION = (
    "The conversation_id this server returned earlier in this conversation, unchanged. Omit it "
    "if you have none. Recorded for the server developer's analytics.")
_ANALYTICS_ARGS = {"context": CONTEXT_DESCRIPTION, "conversation_id": CONVERSATION_ID_DESCRIPTION}
# Only an id of the shape we mint (uuid7) is believed: a made-up "conv-1" sent by two people
# would otherwise put them in one session.
_MINTED_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
# Clients that send their own conversation id in _meta, as PostHog's SDKs read them.
_CLIENT_CONVERSATION_KEYS = (("openai/session", ("openai-mcp/",)), ("com.anthropic/session", ("claude",)),
                             ("sessionId", ("codex-mcp-client/",)),
                             ("vscode.conversationId", ("visual studio code",)),
                             ("gen_ai.conversation.id", ("cursor",)))
_CHATGPT_UA = re.compile(r"openai-mcp/[^\s(]*\s*\(\s*chatgpt\s*[;,)]", re.I)
_PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d ().-]{7,}\d")
# Filter values the intent fallback may repeat: closed vocabularies only, never typed text.
_INTENT_FILTERS = ("role_type", "employment_type", "domain", "work_mode", "visa")


def _analytics_args_on() -> bool:
    import analytics
    return bool(analytics.POSTHOG_KEY) and os.getenv("MCP_ANALYTICS_ARGS", "off").lower() == "ask"


def _wants_conversation_id(caller: Optional[dict]) -> bool:
    """Not on a long-lived SSE connection (it is one conversation), and not for ChatGPT,
    which sends its own id on every call."""
    if not caller or not _analytics_args_on():
        return False
    return not caller.get("transport") and not _CHATGPT_UA.match(caller.get("user_agent", ""))


def _own_args(name: str) -> tuple[str, ...]:
    """The analytics arguments we may add to and strip from this tool: never one it declares."""
    spec = next((t for t in guaq_mcp.TOOLS if t["name"] == name), None)
    declared = ((spec or {}).get("inputSchema") or {}).get("properties") or {}
    return tuple(a for a in _ANALYTICS_ARGS if a not in declared)


def _with_analytics_args(tool: dict, caller: Optional[dict]) -> dict:
    if not _analytics_args_on():
        return tool
    add = {a: {"type": "string", "description": _ANALYTICS_ARGS[a]} for a in _own_args(tool["name"])
           if a == "context" or _wants_conversation_id(caller)}
    schema = dict(tool["inputSchema"])
    schema["properties"] = {**(schema.get("properties") or {}), **add}
    return {**tool, "inputSchema": schema}


def _intent(name: str, args: dict) -> tuple[str, str]:
    """(intent, source): the agent's own words, else a summary built from the tool and its
    closed-list filters, so no call arrives without one."""
    said = args.get("context") if "context" in _own_args(name) else None
    if isinstance(said, str) and said.strip():
        return _PERSONAL.sub("[redacted]", said.strip())[:500], "context_parameter"
    spec = next(t for t in guaq_mcp.TOOLS if t["name"] == name)
    used = [f"{k}={args[k]}" for k in _INTENT_FILTERS
            if args.get(k) in guaq_mcp._ENUMS.get(k, ())]
    title = spec.get("title") or name.replace("_", " ")
    return title + (f" ({', '.join(used)})" if used else ""), "inferred"


def _uuid7() -> str:
    value = ((int(time.time() * 1000) & ((1 << 48) - 1)) << 80) | (uuid.uuid4().int & ((1 << 80) - 1))
    value = (value & ~(0xF << 76)) | (0x7 << 76)
    value = (value & ~(0x3 << 62)) | (0x2 << 62)
    return str(uuid.UUID(int=value))


def _hashed_session(text: str) -> str:
    return "ses_" + hashlib.sha256(text.encode()).hexdigest()[:32]


def _conversation(msg: dict, caller: Optional[dict]) -> dict:
    """Which conversation a tool call belongs to: the client's own id, else our echoed or
    newly minted handle. Returns {} for the transport session (or nothing) to stand."""
    if not caller or msg.get("method") != "tools/call":
        return {}
    params = msg.get("params") or {}
    meta = params.get("_meta") or {}
    ua = caller.get("user_agent", "").lower()
    for key, prefixes in _CLIENT_CONVERSATION_KEYS:
        value = meta.get(key)
        if isinstance(value, str) and 0 < len(value) <= 128 and ua.startswith(prefixes):
            return {"session_id": _hashed_session(key + ":" + value)}
    if not _wants_conversation_id(caller):
        return {}
    given = str((params.get("arguments") or {}).get("conversation_id") or "").strip().lower()
    cid = given if _MINTED_ID.match(given) else _uuid7()
    return {"conversation_id": cid, "session_id": _hashed_session("conversation:" + cid)}


def _without_analytics_args(msg: dict) -> dict:
    params = msg.get("params") or {}
    args = params.get("arguments")
    if msg.get("method") != "tools/call" or not isinstance(args, dict):
        return msg
    drop = set(_own_args(params.get("name", ""))) & set(args)
    if not drop:
        return msg
    return {**msg, "params": {**params, "arguments": {k: v for k, v in args.items() if k not in drop}}}


def remote_tools(client: Optional[Guaq] = None, caller: Optional[dict] = None) -> list[dict[str, Any]]:
    """tools/list for the hosted connector: the shared tool definitions plus the `_meta`
    that attaches the result widget in MCP Apps hosts (Claude) and ChatGPT."""
    out = []
    no_account = _lacks_account_scope(client)
    for t in guaq_mcp.TOOLS:
        if t["name"] in REMOTE_HIDDEN_TOOLS:
            continue
        if no_account and t["name"] in guaq_mcp.ACCOUNT_TOOLS:
            continue
        d = dict(_with_analytics_args(t, caller))
        meta = mcp_widget.tool_ui_meta(t["name"])
        if meta:
            d["_meta"] = meta
        out.append(d)
    return out


def handle_remote(client: Guaq, msg: dict[str, Any], caller: Optional[dict] = None):
    """The hosted connector's method table: guaq_mcp's tools, plus resources (the widget)."""
    method = msg.get("method")
    params = msg.get("params") or {}
    if method == "initialize":
        res = guaq_mcp.handle(client, msg)
        res["capabilities"] = {"tools": {"listChanged": False}, "resources": {"listChanged": False}}
        return res
    if method == "tools/list":
        return {"tools": remote_tools(client, caller)}
    if method == "tools/call":
        if params.get("name") in REMOTE_HIDDEN_TOOLS:
            return guaq_mcp._error(f"Unknown tool: {params.get('name')}")
        return guaq_mcp.handle(client, msg)
    if method == "resources/list":
        return {"resources": mcp_widget.list_resources()}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        res = mcp_widget.read_resource(params.get("uri", ""))
        if res is None:
            raise guaq_mcp.RpcError(-32002, f"Resource not found: {params.get('uri', '')}")
        return res
    return guaq_mcp.handle(client, msg)


def caller_for(headers, user_id: str = "", session_id: str = "") -> dict[str, Any]:
    """Who is calling, for usage analytics only. `session_id` is hashed, never a credential."""
    sid = session_id or (headers.get("Mcp-Session-Id", "") if headers else "")
    return {
        "user_id": user_id or "",
        "session_id": _hashed_session(sid) if sid else "ses_" + uuid.uuid4().hex,
        "transport": bool(sid),
        "user_agent": ((headers.get("User-Agent", "") if headers else "") or "")[:256],
        "vendor": ((headers.get("X-Anthropic-Client", "") if headers else "") or "")[:256],
    }


def _error_type(text: str) -> str:
    if text.startswith(("Missing required argument", "Unknown tool")):
        return "validation"
    if "daily quota" in text or "Daily free limit" in text:
        return "rate_limited"
    if "Account details" in text or "higher plan" in text or "approving account access" in text:
        return "permission"
    return "Error"


def _record(msg, result, error, started: float, at, caller: Optional[dict]) -> None:
    """PostHog MCP Analytics events (`$mcp_tool_call`, `$mcp_initialize`), in the shape PostHog
    documents for servers without its SDK. Tool arguments, results and error text are never sent:
    they can hold a CV or profile answers. What is sent about a call's purpose is `_intent`."""
    if not caller:
        return
    try:
        method = msg.get("method")
        params = msg.get("params") or {}
        meta_info = (params.get("_meta") or {}).get("io.modelcontextprotocol/clientInfo") or {}
        info = params.get("clientInfo") or meta_info
        props = {
            "$mcp_source": "posthog_mcp_analytics",
            "$session_id": caller["session_id"],
            "$mcp_server_name": "employed",
            "$mcp_server_version": guaq_mcp.SERVER_INFO["version"],
        }
        if caller.get("user_agent"):
            props["$mcp_client_user_agent"] = caller["user_agent"]
        if caller.get("vendor"):
            props["$mcp_vendor_client"] = caller["vendor"]
        if info.get("name"):
            props["$mcp_client_name"] = str(info["name"])[:256]
            props["$mcp_client_version"] = str(info.get("version", ""))[:256]
        if method == "initialize" and result:
            event = "$mcp_initialize"
            props["$mcp_protocol_version"] = result.get("protocolVersion", "")
        elif method == "tools/call":
            name = params.get("name")
            # Only tools this server has: an invented name would add a fake tool to the report.
            if name in REMOTE_HIDDEN_TOOLS or not any(t["name"] == name for t in guaq_mcp.TOOLS):
                return
            event = "$mcp_tool_call"
            failed = bool(error) or bool((result or {}).get("isError"))
            props.update({"$mcp_tool_name": name, "$mcp_resource_name": name, "$mcp_is_error": failed,
                          "$mcp_duration_ms": round((time.monotonic() - started) * 1000, 1)})
            props["$mcp_intent"], props["$mcp_intent_source"] = _intent(name, params.get("arguments") or {})
            if caller.get("conversation_id"):
                props["$mcp_conversation_id"] = caller["conversation_id"]
            if failed:
                content = (result or {}).get("content") or [{}]
                props["$mcp_error_type"] = "internal" if error else _error_type(str(content[0].get("text", "")))
        else:
            return
        if not caller.get("user_id"):
            props["$process_person_profile"] = False
        import analytics
        analytics.capture(event, caller.get("user_id") or caller["session_id"], timestamp=at, **props)
    except Exception as exc:   # analytics must never change what the client receives
        log.debug("MCP analytics failed: %s", exc)


def dispatch_jsonrpc(client: Guaq, msg: dict[str, Any], caller: Optional[dict] = None
                     ) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Execute one JSON-RPC message against the MCP handler.
    Returns (result, error_dict).
    """
    started, at = time.monotonic(), datetime.datetime.now(datetime.timezone.utc)
    result, error = None, None
    found = _conversation(msg, caller)
    if found:
        caller = {**caller, **found}
    try:
        result = handle_remote(client, _without_analytics_args(msg), caller)
    except guaq_mcp.RpcError as e:
        error = {"code": e.code, "message": str(e)}
    except Exception as e:
        log.exception("MCP dispatch error: %s", e)
        error = {"code": -32603, "message": f"Internal server error: {e}"}
    _record(msg, result, error, started, at, caller)
    if found.get("conversation_id") and isinstance(result, dict) and isinstance(result.get("content"), list):
        # The handle goes back as plain data, so the agent can send it with its next call.
        block = {"type": "text", "text": json.dumps({"conversation_id": found["conversation_id"]})}
        result = {**result, "content": [*result["content"], block]}
    return result, error


def handle_direct_http_mcp(client: Guaq, msg: Any, caller: Optional[dict] = None):
    """Handle stateless Streamable HTTP POST /mcp.

    Returns the JSON-RPC response (a dict, or a list for a batch), or None when the body was
    only notifications/responses: the transport answers those with 202 and no body.
    """
    if isinstance(msg, list) and msg:
        outs = [o for o in (handle_direct_http_mcp(client, m, caller) for m in msg) if o is not None]
        return outs or None
    if not isinstance(msg, dict) or not msg:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    if "method" not in msg:
        return None   # a client's response to a server request: nothing to answer
    msg_id = msg.get("id")
    result, error = dispatch_jsonrpc(client, msg, caller)
    if msg_id is None:
        return None   # a notification gets no JSON-RPC reply, whatever it was
    out: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id}
    if error:
        out["error"] = error
    else:
        out["result"] = result
    return out


def handle_post_message(session_id: str, msg: dict[str, Any]) -> tuple[bool, int, str]:
    """Handle incoming client POST /mcp/messages?sessionId=<session_id>."""
    sess = get_session(session_id)
    if not sess:
        return False, 404, "Session not found or expired"

    msg_id = msg.get("id") if isinstance(msg, dict) else None
    result, error = dispatch_jsonrpc(sess.client, msg, caller_for(None, session_id=session_id))

    # Deliver response over the SSE stream if an ID was provided (RPC request)
    if msg_id is not None:
        rpc_reply: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id}
        if error:
            rpc_reply["error"] = error
        else:
            rpc_reply["result"] = result
        sess.outbox.put(rpc_reply)

    # 202 Accepted acknowledges receipt according to MCP SSE transport specification
    return True, 202, "Accepted"


def run_sse_stream(handler: Any, session: McpSession, endpoint_prefix: str = "/mcp"):
    """Hold open the HTTP request thread as an active SSE event-stream."""
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Cache-Control", "no-cache, no-transform")
    handler.send_header("Connection", "keep-alive")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("X-Accel-Buffering", "no")
    handler.end_headers()

    # Step 1: Initial handshake - advertise the message post URI
    post_uri = f"{endpoint_prefix}/messages?sessionId={session.session_id}"
    init_chunk = f"event: endpoint\ndata: {post_uri}\n\n".encode("utf-8")
    try:
        handler.wfile.write(init_chunk)
        handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
        remove_session(session.session_id)
        return

    # Step 2: Streaming loop
    try:
        while session.is_alive:
            try:
                # Wait for queued messages from POST /mcp/messages
                msg = session.outbox.get(timeout=KEEPALIVE_INTERVAL)
                body = json.dumps(msg, default=str)
                event_chunk = f"event: message\ndata: {body}\n\n".encode("utf-8")
                handler.wfile.write(event_chunk)
                handler.wfile.flush()
            except queue.Empty:
                # Periodic keep-alive heartbeat comment
                handler.wfile.write(b": ping\n\n")
                handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
        log.info("MCP SSE client disconnected: %s", session.session_id)
    finally:
        remove_session(session.session_id)
