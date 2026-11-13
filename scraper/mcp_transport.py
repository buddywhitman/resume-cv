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

import json
import logging
import queue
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
# hiring_intel is held back from the hosted connector only until the marketplace listings
# (which state the tool count) are resubmitted; stdio users have it now.
REMOTE_HIDDEN_TOOLS = frozenset({"export_jobs", "hiring_intel"})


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


def remote_tools(client: Optional[Guaq] = None) -> list[dict[str, Any]]:
    """tools/list for the hosted connector: the shared tool definitions plus the `_meta`
    that attaches the result widget in MCP Apps hosts (Claude) and ChatGPT."""
    out = []
    no_account = _lacks_account_scope(client)
    for t in guaq_mcp.TOOLS:
        if t["name"] in REMOTE_HIDDEN_TOOLS:
            continue
        if no_account and t["name"] in guaq_mcp.ACCOUNT_TOOLS:
            continue
        d = dict(t)
        meta = mcp_widget.tool_ui_meta(t["name"])
        if meta:
            d["_meta"] = meta
        out.append(d)
    return out


def handle_remote(client: Guaq, msg: dict[str, Any]):
    """The hosted connector's method table: guaq_mcp's tools, plus resources (the widget)."""
    method = msg.get("method")
    params = msg.get("params") or {}
    if method == "initialize":
        res = guaq_mcp.handle(client, msg)
        res["capabilities"] = {"tools": {"listChanged": False}, "resources": {"listChanged": False}}
        return res
    if method == "tools/list":
        return {"tools": remote_tools(client)}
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


def dispatch_jsonrpc(client: Guaq, msg: dict[str, Any]) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Execute one JSON-RPC message against the MCP handler.
    Returns (result, error_dict).
    """
    try:
        res = handle_remote(client, msg)
        return res, None
    except guaq_mcp.RpcError as e:
        return None, {"code": e.code, "message": str(e)}
    except Exception as e:
        log.exception("MCP dispatch error: %s", e)
        return None, {"code": -32603, "message": f"Internal server error: {e}"}


def handle_direct_http_mcp(client: Guaq, msg: Any):
    """Handle stateless Streamable HTTP POST /mcp.

    Returns the JSON-RPC response (a dict, or a list for a batch), or None when the body was
    only notifications/responses: the transport answers those with 202 and no body.
    """
    if isinstance(msg, list) and msg:
        outs = [o for o in (handle_direct_http_mcp(client, m) for m in msg) if o is not None]
        return outs or None
    if not isinstance(msg, dict) or not msg:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    if "method" not in msg:
        return None   # a client's response to a server request: nothing to answer
    msg_id = msg.get("id")
    result, error = dispatch_jsonrpc(client, msg)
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
    result, error = dispatch_jsonrpc(sess.client, msg)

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
