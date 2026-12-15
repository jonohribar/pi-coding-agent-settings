"""Read Jira and Confluence Cloud issues and pages, and Bitbucket Cloud pull requests.

Read-only. Uses Atlassian API tokens over basic auth. Standard library only, so it
runs the same on Windows (Git Bash), Linux, and macOS with any Python 3.8+.

Bitbucket needs its own token. A Jira/Confluence API token carries no Bitbucket scopes,
and api.bitbucket.org answers it 401 "API Token provided has no Bitbucket scopes".
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

DEFAULT_JIRA_HOST = "medlogicalinnovationsjira.atlassian.net"
DEFAULT_CONFLUENCE_HOST = "medlogicalinnovationsconfluence.atlassian.net"
DEFAULT_SPACE = "PFRXDDD"
DEFAULT_BITBUCKET_API = "https://api.bitbucket.org/2.0"
DEFAULT_BITBUCKET_WORKSPACE = "medlogicalinnovations"
TIMEOUT_SECONDS = 60


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

class Config:
    def __init__(self, email, token, token_source, jira_host, confluence_host,
                 bitbucket_token=None, bitbucket_token_source=None,
                 bitbucket_workspace=None):
        self.email = email
        self.token = token
        self.token_source = token_source
        self.jira_host = jira_host
        self.confluence_host = confluence_host
        self.bitbucket_token = bitbucket_token
        self.bitbucket_token_source = bitbucket_token_source
        self.bitbucket_workspace = bitbucket_workspace or DEFAULT_BITBUCKET_WORKSPACE


def _config_file_candidates():
    home = os.path.expanduser("~")
    return [
        os.path.join(home, ".pi", "agent", "secrets", "atlassian.env"),
        os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "atlassian", "env"),
    ]


def _parse_env_file(path):
    values = {}
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip("'\"")
    return values


def _resolve_token():
    """Return (token, source). ATLASSIAN_TOKEN wins, then ATLASSIAN_TOKEN_CMD, then a file.

    The command form keeps the token out of every environment and out of every transcript:
    point it at `op read`, a DPAPI decrypt, or a password manager.
    """
    if os.environ.get("ATLASSIAN_TOKEN"):
        return os.environ["ATLASSIAN_TOKEN"], "env:ATLASSIAN_TOKEN"

    command = os.environ.get("ATLASSIAN_TOKEN_CMD")
    if command:
        result = subprocess.run(command, shell=True, capture_output=True, text=True)
        if result.returncode != 0:
            raise SystemExit(f"ATLASSIAN_TOKEN_CMD failed: {result.stderr.strip()}")
        return result.stdout.strip(), "cmd:ATLASSIAN_TOKEN_CMD"

    for path in _config_file_candidates():
        if not os.path.exists(path):
            continue
        values = _parse_env_file(path)
        token = values.get("ATLASSIAN_TOKEN")
        if not token:
            continue
        email = values.get("ATLASSIAN_EMAIL") or os.environ.get("ATLASSIAN_EMAIL")
        if email:
            os.environ.setdefault("ATLASSIAN_EMAIL", email)
        for key in ("ATLASSIAN_JIRA_HOST", "ATLASSIAN_CONFLUENCE_HOST"):
            if values.get(key):
                os.environ.setdefault(key, values[key])
        return token, path

    # Legacy variables last: an unrelated stale JIRA_PAT must not shadow the credential file.
    for alias in ("JIRA_PAT", "CONFLUENCE_PAT"):
        if os.environ.get(alias):
            return os.environ[alias], f"env:{alias}"

    raise SystemExit(
        "No Atlassian token found. Set ATLASSIAN_TOKEN, or ATLASSIAN_TOKEN_CMD, or write\n"
        "  ~/.pi/agent/secrets/atlassian.env with ATLASSIAN_EMAIL= and ATLASSIAN_TOKEN="
    )


def _resolve_bitbucket_token():
    """Return (token, source), or (None, None) so Jira-only use still loads.

    Same resolution order as the Atlassian token, under its own name: Bitbucket scopes live
    on a different token, so this never falls back to ATLASSIAN_TOKEN.
    """
    if os.environ.get("BITBUCKET_TOKEN"):
        return os.environ["BITBUCKET_TOKEN"], "env:BITBUCKET_TOKEN"

    command = os.environ.get("BITBUCKET_TOKEN_CMD")
    if command:
        result = subprocess.run(command, shell=True, capture_output=True, text=True)
        if result.returncode != 0:
            raise SystemExit(f"BITBUCKET_TOKEN_CMD failed: {result.stderr.strip()}")
        return result.stdout.strip(), "cmd:BITBUCKET_TOKEN_CMD"

    for path in _config_file_candidates():
        if not os.path.exists(path):
            continue
        token = _parse_env_file(path).get("BITBUCKET_TOKEN")
        if token:
            return token, path
    return None, None


def load_config():
    token, source = _resolve_token()
    bitbucket_token, bitbucket_source = _resolve_bitbucket_token()
    email = os.environ.get("ATLASSIAN_EMAIL") or os.environ.get("JIRA_EMAIL") or _configured_email()
    if not email:
        raise SystemExit(
            "No Atlassian email found. Set ATLASSIAN_EMAIL, or add ATLASSIAN_EMAIL= to\n"
            "  ~/.pi/agent/secrets/atlassian.env, or run: atl configure"
        )
    return Config(
        email=email,
        token=token,
        token_source=source,
        jira_host=_normalise_host(
            os.environ.get("ATLASSIAN_JIRA_HOST") or os.environ.get("JIRA_SERVER") or DEFAULT_JIRA_HOST
        ),
        confluence_host=_normalise_host(
            os.environ.get("ATLASSIAN_CONFLUENCE_HOST") or DEFAULT_CONFLUENCE_HOST
        ),
        bitbucket_token=bitbucket_token,
        bitbucket_token_source=bitbucket_source,
        bitbucket_workspace=os.environ.get("BITBUCKET_WORKSPACE") or DEFAULT_BITBUCKET_WORKSPACE,
    )


def _normalise_host(value):
    """Accept `host`, `host/`, or a full URL; JIRA_SERVER is often set as a URL with a slash."""
    value = value.strip().rstrip("/")
    if "://" in value:
        value = urllib.parse.urlparse(value).hostname or value
    return value.strip("/")


def _configured_email():
    for path in _config_file_candidates():
        if os.path.exists(path):
            email = _parse_env_file(path).get("ATLASSIAN_EMAIL")
            if email:
                return email
    return None


def save_config(email, token):
    path = _config_file_candidates()[0]
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("# Atlassian read-only credentials. Not for version control.\n")
        handle.write(f"ATLASSIAN_EMAIL={email}\n")
        handle.write(f"ATLASSIAN_TOKEN={token}\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def _auth_header(config, token=None):
    raw = f"{config.email}:{token or config.token}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def request(config, url, method="GET", body=None, accept="application/json", token=None):
    headers = {
        "Authorization": _auth_header(config, token),
        "Accept": accept,
        "User-Agent": "pi-atlassian-skill/1",
    }
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request_object = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request_object, timeout=TIMEOUT_SECONDS) as response:
            payload = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read()[:800].decode("utf-8", "replace")
        if error.code == 401:
            raise SystemExit(
                f"401 Unauthorized for {url}\n"
                "The token or email is wrong, or the token was revoked. Verify with:\n"
                f"  {sys.argv[0]} whoami"
            )
        if error.code == 403:
            raise SystemExit(
                f"403 Forbidden for {url}\n"
                "The token is valid but lacks a scope, or the account cannot see this content.\n"
                f"Server said: {detail}"
            )
        raise SystemExit(f"HTTP {error.code} for {url}\n{detail}")
    except urllib.error.URLError as error:
        raise SystemExit(f"Cannot reach {url}: {error.reason}")

    if accept != "application/json":
        return payload
    if not payload:
        return None
    return json.loads(payload.decode("utf-8"))


def jira_url(config, path):
    return f"https://{config.jira_host}{path}"


def confluence_url(config, path):
    return f"https://{config.confluence_host}{path}"


# ---------------------------------------------------------------------------
# Atlassian Document Format rendering
# ---------------------------------------------------------------------------

INLINE_MARKS = {"strong": "**", "em": "_", "strike": "~~", "code": "`"}


def _inline(node):
    kind = node.get("type")
    attrs = node.get("attrs") or {}

    if kind == "text":
        text = node.get("text", "")
        for mark in node.get("marks") or []:
            name = mark.get("type")
            if name in INLINE_MARKS:
                text = f"{INLINE_MARKS[name]}{text}{INLINE_MARKS[name]}"
            elif name == "link":
                text = f"{text} <{mark.get('attrs', {}).get('href', '')}>"
            elif name == "underline":
                text = f"_{text}_"
        return text

    if kind == "hardBreak":
        return "\n"
    if kind == "mention":
        return "@" + (attrs.get("text") or attrs.get("displayName") or attrs.get("id", "?"))
    if kind == "emoji":
        return attrs.get("text") or attrs.get("shortName", "?")
    if kind == "date":
        return _format_epoch_ms(attrs.get("timestamp"))
    if kind == "status":
        return f"[{attrs.get('text', '?')}]"
    if kind == "placeholder":
        return attrs.get("text", "")
    if kind in ("inlineCard", "blockCard", "embedCard"):
        url = attrs.get("url") or (attrs.get("data") or {}).get("url")
        if url:
            return f"<{url}>"
        resource = (attrs.get("data") or {}).get("name") or "smart-link"
        return f"[smart-link: {resource}]"
    if kind == "media":
        return _media_marker(attrs)
    if kind in ("inlineExtension", "extension"):
        return _extension_marker(attrs)
    if kind == "rule":
        return "---"

    inner = "".join(_inline(child) for child in node.get("content") or [])
    if inner:
        return inner
    return "" if kind in ("paragraph", "listItem") else f"[{kind}]"


def _media_marker(attrs):
    label = attrs.get("alt") or attrs.get("id") or "media"
    url = attrs.get("url")
    if url:
        return f"[{attrs.get('type', 'media')}: {label}] {url}"
    return f"[{attrs.get('type', 'media')}: {label}]"


def _extension_marker(attrs):
    key = attrs.get("extensionKey") or attrs.get("text") or "extension"
    parameters = attrs.get("parameters") or {}
    detail = " ".join(f"{k}={v}" for k, v in parameters.items() if isinstance(v, (str, int, float)))
    return f"[macro: {key}{' ' + detail if detail else ''}]"


def _format_epoch_ms(value):
    if value is None:
        return "[date]"
    try:
        import datetime
        return datetime.datetime.utcfromtimestamp(int(value) / 1000).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return str(value)


def _format_pipe_table(rows):
    """Render a rectangular list of cell strings as a pipe table.

    Shared by the ADF and storage-XHTML renderers, which collect cells differently but
    must emit the same table shape.
    """
    if not rows:
        return []
    width = max(len(row) for row in rows)
    padded = [row + [""] * (width - len(row)) for row in rows]
    lines = ["| " + " | ".join(padded[0]) + " |", "|" + "|".join(["---"] * width) + "|"]
    for row in padded[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return lines


def _render_table(node, indent):
    rows = []
    for row in node.get("content") or []:
        cells = []
        for cell in row.get("content") or []:
            text = " ".join(_blocks(cell.get("content") or [], indent)).replace("|", "\\|").strip()
            cells.append(text)
        rows.append(cells)
    return ["  " * indent + line for line in _format_pipe_table(rows)]


def _blocks(nodes, indent=0):
    lines = []
    pad = "  " * indent

    for node in nodes:
        kind = node.get("type")
        attrs = node.get("attrs") or {}
        content = node.get("content") or []

        if kind == "paragraph":
            text = _inline(node).strip()
            if text:
                lines.extend(pad + line for line in text.split("\n"))
        elif kind == "heading":
            text = _inline(node).strip()
            if text:
                lines.append(f"{pad}{'#' * int(attrs.get('level', 1))} {text}")
        elif kind in ("bulletList", "orderedList"):
            ordered = kind == "orderedList"
            for index, item in enumerate(content, start=1):
                marker = f"{index}." if ordered else "-"
                item_lines = _blocks(item.get("content") or [], indent + 1)
                if not item_lines:
                    continue
                first = item_lines[0].lstrip()
                lines.append(f"{pad}{marker} {first}")
                lines.extend(item_lines[1:])
        elif kind == "taskList":
            for item in content:
                checked = "x" if (item.get("attrs") or {}).get("state") == "DONE" else " "
                item_lines = _blocks(item.get("content") or [], indent + 1)
                if item_lines:
                    lines.append(f"{pad}- [{checked}] {item_lines[0].lstrip()}")
                    lines.extend(item_lines[1:])
        elif kind == "codeBlock":
            language = attrs.get("language") or ""
            lines.append(f"{pad}```{language}")
            for child in content:
                lines.extend(pad + line for line in (child.get("text") or "").split("\n"))
            lines.append(f"{pad}```")
        elif kind == "blockquote":
            for line in _blocks(content, indent):
                lines.append(pad + "> " + line.strip())
        elif kind == "rule":
            lines.append(f"{pad}---")
        elif kind == "panel":
            lines.append(f"{pad}**{(attrs.get('panelType') or 'note').upper()}**")
            lines.extend(_blocks(content, indent + 1))
        elif kind in ("expand", "nestedExpand"):
            title = attrs.get("title") or "details"
            lines.append(f"{pad}**{title}**")
            lines.extend(_blocks(content, indent + 1))
        elif kind == "table":
            lines.extend(_render_table(node, indent))
        elif kind == "mediaSingle":
            for child in content:
                lines.append(f"{pad}{_media_marker(child.get('attrs') or {})}")
        elif kind in ("mediaGroup", "caption"):
            lines.extend(_blocks(content, indent))
        elif kind == "media":
            lines.append(f"{pad}{_media_marker(attrs)}")
        elif kind in ("blockCard", "embedCard", "inlineCard"):
            lines.append(f"{pad}{_inline(node)}")
        elif kind in ("extension", "bodiedExtension", "multiBodiedExtension"):
            lines.append(f"{pad}{_extension_marker(attrs)}")
            lines.extend(_blocks(content, indent + 1))
        elif kind == "decisionList":
            for item in content:
                lines.append(f"{pad}**Decision:**")
                lines.extend(_blocks(item.get("content") or [], indent + 1))
        elif kind in ("layoutSection", "layoutColumn"):
            lines.extend(_blocks(content, indent))
        elif kind == "listItem":
            lines.extend(_blocks(content, indent))
        elif kind in ("doc", "blockGroup"):
            lines.extend(_blocks(content, indent))
        else:
            inner = _blocks(content, indent)
            if inner:
                lines.append(f"{pad}[{kind}]")
                lines.extend(inner)
            else:
                text = _inline(node).strip()
                lines.append(f"{pad}[{kind}]{' ' + text if text else ''}")

    return lines


def adf_to_text(document, prefix=""):
    if isinstance(document, str):
        return prefix + document
    if not document:
        return ""
    if document.get("type") != "doc":
        return prefix + "\n".join(_blocks([document]))
    return "\n".join(prefix + line for line in _blocks(document.get("content") or []))


# ---------------------------------------------------------------------------
# Confluence storage / HTML rendering
# ---------------------------------------------------------------------------

BLOCK_TAGS = {
    "p", "div", "br", "li", "ul", "ol", "tr", "table", "h1", "h2", "h3", "h4",
    "h5", "h6", "pre", "blockquote", "hr", "section", "article", "tbody", "thead",
}


class StorageRenderer(HTMLParser):
    """Flatten Confluence storage-format XHTML or rendered HTML to readable text.

    Atlassian puts real content inside macros and `ri:` elements, so nothing is dropped:
    an unknown element that carries text keeps its text, and macros become a visible
    `[macro: name]` marker with their body beneath it.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []
        self.list_kinds = []
        self.after_list_marker = False
        self.table_rows = []
        self.table_row = None
        self.in_table = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.stack.append(tag)

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._newline()
            self.out.append("#" * int(tag[1]) + " ")
        elif tag in ("p", "div", "section", "article"):
            self._newline()
        elif tag == "br":
            self.out.append("\n")
        elif tag == "hr":
            self._newline()
            self.out.append("---")
            self._newline()
        elif tag == "pre":
            self._newline()
            self.out.append("```\n")
        elif tag == "blockquote":
            self._newline()
            self.out.append("> ")
        elif tag == "ul":
            self.list_kinds.append("ul")
        elif tag == "ol":
            self.list_kinds.append("ol")
        elif tag == "li":
            self.after_list_marker = False
            self._newline()
            ordered = bool(self.list_kinds) and self.list_kinds[-1] == "ol"
            marker = "1." if ordered else "-"
            self.out.append("  " * max(len(self.list_kinds) - 1, 0) + marker + " ")
            self.after_list_marker = True
        elif tag == "table":
            self.in_table += 1
            self.table_rows = []
        elif tag == "tr":
            self.table_row = []
        elif tag in ("td", "th"):
            if self.table_row is not None:
                self.table_row.append("")
        elif tag in ("strong", "b"):
            self.out.append("**")
        elif tag in ("em", "i"):
            self.out.append("_")
        elif tag == "code":
            self.out.append("`")
        elif tag == "time":
            self.out.append(attributes.get("datetime", ""))
        elif tag == "a":
            pass

        if tag == "ac:structured-macro":
            name = attributes.get("ac:name", "macro")
            self._newline()
            self.out.append(f"[macro: {name}]")
        elif tag == "ac:parameter":
            self.out.append(f" ({attributes.get('ac:name', '?')}=")
        elif tag == "ac:image":
            pass
        elif tag == "ri:attachment":
            self.out.append(f"[attachment: {attributes.get('ri:filename', '?')}]")
        elif tag == "ri:page":
            title = attributes.get("ri:content-title") or attributes.get("ri:page-title") or "?"
            self.out.append(f"[page: {title}]")
        elif tag == "ri:user":
            self.out.append("@" + (attributes.get("ri:username") or attributes.get("ri:account-id", "?")))
        elif tag == "ri:url":
            self.out.append(f"<{attributes.get('ri:value', '')}>")
        elif tag == "ri:space":
            self.out.append(f"[space: {attributes.get('ri:space-key', '?')}]")
        elif tag == "ac:link":
            pass
        elif tag == "ac:task-list":
            self._newline()
        elif tag == "ac:task":
            self._newline()
        elif tag == "ac:task-status":
            pass
        elif tag == "ac:placeholder":
            self.out.append("[placeholder] ")
        elif tag == "ac:emoticon":
            self.out.append(attributes.get("ac:emoji-fallback") or attributes.get("ac:name", "") + " ")

    def handle_endtag(self, tag):
        while self.stack and self.stack[-1] != tag:
            self.stack.pop()
        if self.stack:
            self.stack.pop()

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "section", "article", "blockquote"):
            self._newline()
        elif tag == "pre":
            self.out.append("\n```\n")
            self._newline()
        elif tag in ("ul", "ol"):
            if self.list_kinds:
                self.list_kinds.pop()
            self._newline()
        elif tag == "li":
            self._newline()
        elif tag == "table":
            self.in_table = max(0, self.in_table - 1)
            self._flush_table()
        elif tag == "tr":
            if self.table_row is not None:
                self.table_rows.append(self.table_row)
                self.table_row = None
        elif tag in ("strong", "b"):
            self.out.append("**")
        elif tag in ("em", "i"):
            self.out.append("_")
        elif tag == "code":
            self.out.append("`")
        elif tag == "ac:structured-macro":
            self._newline()
        elif tag == "ac:parameter":
            self.out.append(")")

    def handle_data(self, data):
        if not data:
            return
        if self.in_table and self.table_row is not None:
            self.table_row[-1] += data
            return
        text = data
        if not text.strip():
            if self.out and self.out[-1].endswith(" "):
                return
            self.out.append(" ")
            return
        self.after_list_marker = False
        self.out.append(re.sub(r"\s+", " ", text))

    def _newline(self):
        if not self.out:
            return
        # Confluence wraps list-item text in <p>. The marker line has no content yet, so
        # breaking here would put the text on the line below its own bullet. Tracked as
        # state rather than by inspecting the text, so a paragraph that is literally "-"
        # still gets its break.
        if self.after_list_marker:
            return
        if self.out[-1].endswith("\n"):
            return
        self.out.append("\n")

    def _flush_table(self):
        if not self.table_rows:
            return
        rows = [[" ".join(cell.split()).replace("|", "\\|") for cell in row] for row in self.table_rows]
        self._newline()
        for line in _format_pipe_table(rows):
            self.out.append(line + "\n")
        self.table_rows = []

    def text(self):
        joined = "".join(self.out)
        joined = re.sub(r"[ \t]+\n", "\n", joined)
        joined = re.sub(r"\n{3,}", "\n\n", joined)
        joined = re.sub(r"[ \t]{2,}", " ", joined)
        return joined.strip()


def markup_to_text(markup):
    """Flatten Confluence storage XHTML or server-rendered HTML to readable text."""
    if not markup:
        return ""
    renderer = StorageRenderer()
    renderer.feed(markup)
    renderer.close()
    return renderer.text()


# ---------------------------------------------------------------------------
# Jira
# ---------------------------------------------------------------------------

ISSUE_FIELDS = [
    "summary", "status", "issuetype", "priority", "assignee", "reporter",
    "labels", "components", "fixVersions", "created", "updated", "resolution",
    "description", "parent", "issuelinks", "subtasks", "attachment", "comment",
]


def _jira_search(config, jql, limit, fields):
    body = {"jql": jql, "maxResults": limit, "fields": fields}
    try:
        return request(config, jira_url(config, "/rest/api/3/search/jql"), method="POST", body=body)
    except SystemExit as error:
        if "HTTP 404" not in str(error) and "HTTP 405" not in str(error):
            raise
        query = urllib.parse.urlencode({"jql": jql, "maxResults": limit, "fields": ",".join(fields)})
        return request(config, jira_url(config, f"/rest/api/3/search?{query}"))


def format_issue(config, issue, options):
    key = issue.get("key", "?")
    fields = issue.get("fields") or {}

    def name_of(value):
        """Status, type, and priority carry `name`; people carry `displayName`."""
        if not value:
            return "-"
        return value.get("displayName") or value.get("name") or value.get("value") or "-"

    lines = [
        f"# {key} {fields.get('summary', '')}",
        "",
        f"status:   {name_of(fields.get('status'))}",
        f"type:     {name_of(fields.get('issuetype'))}",
        f"priority: {name_of(fields.get('priority'))}",
        f"assignee: {name_of(fields.get('assignee'))}",
        f"reporter: {name_of(fields.get('reporter'))}",
        f"updated:  {fields.get('updated', '-')}",
    ]

    labels = fields.get("labels") or []
    if labels:
        lines.append("labels:   " + ", ".join(labels))
    components = fields.get("components") or []
    if components:
        lines.append("components: " + ", ".join(c.get("name", "?") for c in components))
    parent = fields.get("parent")
    if parent:
        lines.append(f"parent:   {parent.get('key')} {parent.get('fields', {}).get('summary', '')}")

    links = fields.get("issuelinks") or []
    if links:
        lines.append("")
        lines.append("## Links")
        for link in links:
            kind = (link.get("type") or {}).get("name", "relates")
            if "outwardIssue" in link:
                other = link["outwardIssue"]
                verb = (link.get("type") or {}).get("outward", kind)
            elif "inwardIssue" in link:
                other = link["inwardIssue"]
                verb = (link.get("type") or {}).get("inward", kind)
            else:
                continue
            summary = other.get("fields", {}).get("summary", "")
            lines.append(f"- {verb}: {other.get('key')} {summary}")

    subtasks = fields.get("subtasks") or []
    if subtasks:
        lines.append("")
        lines.append("## Subtasks")
        for task in subtasks:
            lines.append(f"- {task.get('key')} {task.get('fields', {}).get('summary', '')}")

    lines.extend(_issue_description(lines, fields, options))

    comments = (fields.get("comment") or {}).get("comments") or []
    if comments and options.comments:
        lines.append("")
        lines.append("## Comments")
        for comment in comments[-int(options.comments):]:
            author = (comment.get("author") or {}).get("displayName", "?")
            lines.append("")
            lines.append(f"**{author}** {comment.get('created', '')}")
            lines.append(_render_body(comment.get("body"), options))

    attachments = fields.get("attachment") or []
    if attachments:
        lines.append("")
        lines.append("## Attachments")
        for item in attachments:
            size = item.get("size") or 0
            lines.append(
                f"- {item.get('filename')} ({size // 1024} KB, {item.get('mimeType', '?')})"
                f" {item.get('content', '')}"
            )

    return "\n".join(lines)


def _issue_description(lines, fields, options):
    body = fields.get("description")
    if not body:
        return ["", "_No description._"]
    rendered = (fields.get("renderedFields") or {}).get("description")
    if options.mode == "wiki":
        return ["", "## Description", "", (body if isinstance(body, str) else adf_to_text(body))]
    if options.mode == "rendered" and rendered:
        return ["", "## Description", "", markup_to_text(rendered)]
    return ["", "## Description", "", _render_body(body, options)]


def _render_body(body, options):
    if body is None:
        return ""
    if isinstance(body, str):
        return markup_to_text(body) if options.mode in ("rendered", "view") else body
    return adf_to_text(body)


def command_issue(config, options):
    query = urllib.parse.urlencode({"fields": ",".join(ISSUE_FIELDS)})
    if options.mode == "rendered":
        query += "&expand=renderedFields"
    issue = request(config, jira_url(config, f"/rest/api/3/issue/{options.key}?{query}"))

    if options.raw:
        print_json(issue)
        return
    if options.mode == "wiki":
        _merge_wiki_bodies(config, options.key, issue)

    print(format_issue(config, issue, options))


def _merge_wiki_bodies(config, key, issue):
    """Jira v2 returns description and comment bodies as wiki markup, not ADF.

    Nothing else is taken from v2: the v3 record keeps links, subtasks, and attachments.
    """
    try:
        wiki = request(config, jira_url(config, f"/rest/api/2/issue/{key}?fields=description,comment"))
    except SystemExit:
        return
    wiki_fields = wiki.get("fields") or {}
    fields = issue.setdefault("fields", {})

    if wiki_fields.get("description"):
        fields["description"] = wiki_fields["description"]

    wiki_comments = {c.get("id"): c.get("body") for c in (wiki_fields.get("comment") or {}).get("comments") or []}
    for comment in (fields.get("comment") or {}).get("comments") or []:
        replacement = wiki_comments.get(comment.get("id"))
        if replacement:
            comment["body"] = replacement


def command_jql(config, options):
    fields = options.fields or ["summary", "status", "issuetype", "assignee", "updated"]
    result = _jira_search(config, options.query, int(options.limit), fields)
    if options.raw:
        print_json(result)
        return

    issues = result.get("issues") or []
    print(f"# {len(issues)} of {result.get('total', len(issues))} issues\n")
    for issue in issues:
        fields_map = issue.get("fields") or {}
        status = (fields_map.get("status") or {}).get("name", "-")
        kind = (fields_map.get("issuetype") or {}).get("name", "-")
        assignee = (fields_map.get("assignee") or {}).get("displayName", "-")
        print(f"{issue.get('key', '?'):<14} {status:<16} {kind:<10} {assignee:<22} {fields_map.get('summary', '')}")


# ---------------------------------------------------------------------------
# Confluence
# ---------------------------------------------------------------------------

PAGE_EXPAND = "body.storage,body.export_view,version,space,ancestors,children.attachment"


def _confluence_page_by_id(config, page_id, expand=PAGE_EXPAND):
    query = urllib.parse.urlencode({"expand": expand})
    return request(config, confluence_url(config, f"/wiki/rest/api/content/{page_id}?{query}"))


def _confluence_page_by_title(config, title, space, expand=PAGE_EXPAND):
    query = urllib.parse.urlencode({"title": title, "spaceKey": space, "expand": expand})
    result = request(config, confluence_url(config, f"/wiki/rest/api/content?{query}"))
    results = result.get("results") or []
    if not results:
        raise SystemExit(f"No Confluence page titled {title!r} in space {space}")
    return results[0]


def format_page(page, options):
    title = page.get("title", "?")
    space = (page.get("space") or {}).get("key", "?")
    version = (page.get("version") or {}).get("number", "?")
    ancestors = " > ".join(a.get("title", "?") for a in page.get("ancestors") or [])

    lines = [
        f"# {title}",
        "",
        f"space:   {space}",
        f"id:      {page.get('id', '?')}",
        f"version: {version}",
        f"updated: {(page.get('version') or {}).get('when', '-')}",
    ]
    if ancestors:
        lines.append(f"path:    {ancestors} > {title}")

    body = page.get("body") or {}
    if options.mode == "view" and body.get("export_view"):
        text = markup_to_text((body.get("export_view") or {}).get("value"))
    else:
        text = markup_to_text((body.get("storage") or {}).get("value"))

    lines.extend(["", "## Body", "", text or "_Empty body._"])

    attachments = ((page.get("children") or {}).get("attachment") or {}).get("results") or []
    if attachments:
        lines.extend(["", "## Attachments"])
        for item in attachments:
            extensions = item.get("extensions") or {}
            size = (extensions.get("fileSize") or 0) // 1024
            download = ((item.get("_links") or {}).get("download") or "")
            lines.append(f"- {item.get('title')} ({size} KB) {download}")

    return "\n".join(lines)


def command_page(config, options):
    if options.title:
        page = _confluence_page_by_title(config, options.title, options.space)
    else:
        page = _confluence_page_by_id(config, options.page_id)

    if options.raw:
        print_json(page)
        return
    if options.children:
        child_query = urllib.parse.urlencode({"limit": 100, "expand": "version"})
        children = request(
            config,
            confluence_url(config, f"/wiki/rest/api/content/{page.get('id')}/child/page?{child_query}"),
        )
        print(f"# Children of {page.get('title')}")
        for child in children.get("results") or []:
            print(f"- {child.get('id')}  {child.get('title')}")

    print(format_page(page, options))


def command_cql(config, options):
    query = urllib.parse.urlencode({"cql": options.query, "limit": int(options.limit), "expand": "version,space"})
    result = request(config, confluence_url(config, f"/wiki/rest/api/search?{query}"))
    if options.raw:
        print_json(result)
        return

    results = result.get("results") or []
    print(f"# {len(results)} of {result.get('totalSize', len(results))} results\n")
    for item in results:
        content = item.get("content") or {}
        space = (content.get("space") or {}).get("key") or (item.get("resultGlobalContainer") or {}).get("title", "-")
        print(f"{content.get('id', '-'):<12} {space:<10} {content.get('type', '-'):<10} {item.get('title', '')}")
        excerpt = markup_to_text(item.get("excerpt", ""))
        if excerpt:
            print(f"    {excerpt[:200]}")


def command_attach(config, options):
    if options.issue:
        issue = request(config, jira_url(config, f"/rest/api/3/issue/{options.issue}?fields=attachment"))
        for item in (issue.get("fields") or {}).get("attachment") or []:
            print(f"{item.get('filename')}\t{item.get('mimeType')}\t{item.get('size')}\t{item.get('content')}")
        return

    page_id = options.page_id
    query = urllib.parse.urlencode({"limit": 200})
    children = request(
        config,
        confluence_url(config, f"/wiki/rest/api/content/{page_id}/child/attachment?{query}"),
    )
    for item in children.get("results") or []:
        extensions = item.get("extensions") or {}
        link = (item.get("_links") or {}).get("download", "")
        print(f"{item.get('title')}\t{extensions.get('mediaType', '?')}\t{extensions.get('fileSize', 0)}\thttps://{config.confluence_host}{link}")


def command_get(config, options):
    url = options.url
    if not url.startswith("http"):
        raise SystemExit("get needs an absolute URL from `attach`")
    separator = "&" if "?" in url else "?"
    payload = request(config, f"{url}{separator}os_authType=basic", accept="*/*")
    with open(options.output, "wb") as handle:
        handle.write(payload)
    print(f"{len(payload)} bytes -> {options.output}")


# ---------------------------------------------------------------------------
# URL handling
# ---------------------------------------------------------------------------

JIRA_BROWSE = re.compile(r"/(?:browse|jira/browse)/([A-Z][A-Z0-9_]+-\d+)", re.IGNORECASE)
CONFLUENCE_PAGE_ID = re.compile(r"/pages/(\d+)")
CONFLUENCE_DISPLAY = re.compile(r"/display/([^/]+)/([^/?#]+)")


def classify_url(config, url):
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or ""

    match = JIRA_BROWSE.search(parsed.path)
    if match:
        return "issue", match.group(1).upper()

    match = CONFLUENCE_PAGE_ID.search(parsed.path)
    if match:
        return "page", match.group(1)

    match = CONFLUENCE_DISPLAY.search(parsed.path)
    if match:
        space = urllib.parse.unquote(match.group(1))
        title = urllib.parse.unquote(match.group(2).replace("+", " "))
        return "page-title", (space, title)

    if "jira" in host and parsed.path.rstrip("/").count("/") <= 1:
        candidate = parsed.path.strip("/").upper()
        if re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", candidate):
            return "issue", candidate

    return "unknown", url


def command_url(config, options):
    kind, value = classify_url(config, options.url)
    if kind == "issue":
        options.key = value
        command_issue(config, options)
    elif kind == "page":
        options.page_id = value
        command_page(config, options)
    elif kind == "page-title":
        options.space, options.title = value
        command_page(config, options)
    else:
        raise SystemExit(
            f"Cannot classify {options.url}\n"
            "Tiny links (/wiki/x/...) must be resolved in a browser first, or pass the page id."
        )


def command_search(config, options):
    text = options.query
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]+-\d+", text):
        options.key = text.upper()
        command_issue(config, options)
        return

    print(f"# Jira full-text: {text}\n")
    try:
        result = _jira_search(config, f'text ~ "{text}"', int(options.limit), ["summary", "status", "issuetype"])
        for issue in result.get("issues") or []:
            fields = issue.get("fields") or {}
            print(f"{issue.get('key'):<14} {(fields.get('status') or {}).get('name', '-'):<14} {fields.get('summary', '')}")
    except SystemExit as error:
        print(f"(jira search unavailable: {error})")

    print(f"\n# Confluence full-text: {text}\n")
    cql = f'type in (page, blogpost) and text ~ "{text}"'
    try:
        command_cql(config, argparse.Namespace(query=cql, limit=options.limit, raw=False))
    except SystemExit as error:
        print(f"(confluence search unavailable: {error})")


# ---------------------------------------------------------------------------
# Bitbucket Cloud
# ---------------------------------------------------------------------------

def bitbucket_url(config, path):
    return f"{DEFAULT_BITBUCKET_API}{path}"


def _bitbucket_token(config):
    if not config.bitbucket_token:
        raise SystemExit(
            "No Bitbucket token found. Bitbucket Cloud needs its own API token: a Jira or\n"
            "  Confluence token carries no Bitbucket scopes and is refused with 401. Add to\n"
            "  ~/.pi/agent/secrets/atlassian.env:\n"
            "    BITBUCKET_TOKEN=<token with read:account, read:repository:bitbucket,\n"
            "                     read:pullrequest:bitbucket, read:workspace:bitbucket>"
        )
    return config.bitbucket_token


def bitbucket_request(config, path, accept="application/json"):
    return request(config, bitbucket_url(config, path), accept=accept,
                   token=_bitbucket_token(config))


def bitbucket_pages(config, path):
    """Follow `next` links to the end. Caller sets pagelen; the API default is 10."""
    items = []
    url = bitbucket_url(config, path)
    token = _bitbucket_token(config)
    while url:
        page = request(config, url, token=token)
        items.extend(page.get("values") or [])
        url = page.get("next")
    return items


def _repository_slug(config, repository):
    """Accept `workspace/repo`, a bare `repo`, or a clone URL from either protocol."""
    value = (repository or os.environ.get("BITBUCKET_REPOSITORY") or "").strip()
    if not value:
        raise SystemExit(
            "bb needs --repo workspace/repo, or BITBUCKET_REPOSITORY in the environment"
        )
    if value.startswith("git@"):
        value = value.split(":", 1)[-1]
    elif "://" in value:
        value = urllib.parse.urlparse(value).path
    value = value.strip("/")
    if value.endswith(".git"):
        value = value[: -len(".git")]
    if "/" not in value:
        value = f"{config.bitbucket_workspace}/{value}"
    return value


def _format_iso(value):
    """The API sends microseconds; a header line only needs the minute."""
    return (value or "")[:16].replace("T", " ")


def format_pull_request(pr, diffstat):
    author = (pr.get("author") or {}).get("display_name", "?")
    source = ((pr.get("source") or {}).get("branch") or {}).get("name", "?")
    destination = ((pr.get("destination") or {}).get("branch") or {}).get("name", "?")
    lines = [
        f"#{pr.get('id')} {pr.get('title', '')}",
        "",
        f"state:      {pr.get('state')}",
        f"author:     {author}",
        f"created:    {_format_iso(pr.get('created_on'))}",
        f"updated:    {_format_iso(pr.get('updated_on'))}",
        f"branch:     {source} -> {destination}",
        f"comments:   {pr.get('comment_count', 0)}    tasks: {pr.get('task_count', 0)}",
    ]
    if diffstat:
        added = sum(item.get("lines_added", 0) for item in diffstat)
        removed = sum(item.get("lines_removed", 0) for item in diffstat)
        lines.append(f"files:      {len(diffstat)} (+{added} -{removed})")
    for participant in pr.get("participants") or []:
        user = participant.get("user") or {}
        state = participant.get("state") or ""
        approved = "approved" if participant.get("approved") else "not approved"
        name = user.get("display_name", "?")
        lines.append(f"reviewer:   {name} - {state}, {approved}")
    description = (pr.get("description") or "").strip()
    if description:
        lines.extend(["", "## Description", "", description])
    return "\n".join(lines)


def _comment_lines(comment, indent=""):
    author = (comment.get("user") or {}).get("display_name", "?")
    inline = comment.get("inline") or {}
    where = ""
    if inline.get("path"):
        where = f"  {inline['path']}:{inline.get('to') or inline.get('from') or '?'}"
    lines = [
        f"{indent}--- comment {comment.get('id')}  {author}"
        f"  {_format_iso(comment.get('created_on'))}{where}"
    ]
    for row in (comment.get("content") or {}).get("raw", "").strip().splitlines():
        lines.append(f"{indent}{row}" if row else "")
    return lines


def format_pr_comments(comments):
    """Root comments first, each followed by its replies.

    A comment whose parent was deleted drops out of the tree, so anything whose parent is
    not in the fetched set prints as a root rather than disappearing.
    """
    by_parent = {}
    for comment in comments:
        by_parent.setdefault((comment.get("parent") or {}).get("id"), []).append(comment)
    known = {comment.get("id") for comment in comments}

    lines = []
    for comment in comments:
        if (comment.get("parent") or {}).get("id") in known:
            continue
        lines.extend(_comment_lines(comment))
        pending = list(by_parent.get(comment.get("id"), []))
        while pending:
            reply = pending.pop(0)
            lines.extend(_comment_lines(reply, indent="    "))
            pending.extend(by_parent.get(reply.get("id"), []))
    return "\n".join(lines)


def format_diffstat(diffstat):
    lines = []
    for item in diffstat:
        path = (item.get("new") or item.get("old") or {}).get("path", "?")
        lines.append(
            f"{item.get('lines_added', 0):6d} {item.get('lines_removed', 0):6d}  "
            f"{item.get('status', ''):<9} {path}"
        )
    added = sum(item.get("lines_added", 0) for item in diffstat)
    removed = sum(item.get("lines_removed", 0) for item in diffstat)
    lines.extend(["", f"{added:6d} {removed:6d}  total     {len(diffstat)} files"])
    return "\n".join(lines)


def _pull_request_path(config, options):
    slug = _repository_slug(config, options.repo)
    return f"/repositories/{slug}/pullrequests/{options.id}"


def command_bb_pr(config, options):
    path = _pull_request_path(config, options)
    pr = bitbucket_request(config, path)
    if options.raw:
        print_json(pr)
        return
    print(format_pull_request(pr, bitbucket_pages(config, f"{path}/diffstat?pagelen=100")))


def command_bb_comments(config, options):
    comments = bitbucket_pages(config, f"{_pull_request_path(config, options)}/comments?pagelen=100")
    if not options.deleted:
        comments = [comment for comment in comments if not comment.get("deleted")]
    if options.raw:
        print_json(comments)
        return
    print(format_pr_comments(comments))


def command_bb_files(config, options):
    diffstat = bitbucket_pages(config, f"{_pull_request_path(config, options)}/diffstat?pagelen=100")
    if options.raw:
        print_json(diffstat)
        return
    print(format_diffstat(diffstat))


def command_bb_diff(config, options):
    payload = bitbucket_request(config, f"{_pull_request_path(config, options)}/diff",
                                accept="text/plain")
    text = payload.decode("utf-8", "replace")
    if options.output:
        with open(options.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        print(f"Wrote {options.output} ({len(text.splitlines())} lines)")
        return
    sys.stdout.write(text)


def command_bb_raw(config, options):
    if not options.path.startswith("/"):
        raise SystemExit("bb raw needs a REST path starting with /")
    print_json(bitbucket_request(config, options.path))


# ---------------------------------------------------------------------------
# Diagnostics and CLI
# ---------------------------------------------------------------------------

def command_whoami(config, options):
    print(f"email:        {config.email}")
    print(f"token from:   {config.token_source}")
    print(f"jira host:    {config.jira_host}")
    print(f"confluence:   {config.confluence_host}")
    print()

    for label, url in (
        ("jira", jira_url(config, "/rest/api/3/myself")),
        ("confluence", confluence_url(config, "/wiki/rest/api/user/current")),
    ):
        try:
            payload = request(config, url)
            name = payload.get("displayName") or payload.get("username") or payload.get("accountId", "?")
            print(f"{label:<12} OK   {name}")
        except SystemExit as error:
            print(f"{label:<12} FAIL {str(error).splitlines()[0]}")
    _print_bitbucket_state(config)


def _print_bitbucket_state(config):
    if not config.bitbucket_token:
        print(f"{'bitbucket':<12} SKIP no BITBUCKET_TOKEN")
        return
    try:
        payload = request(config, bitbucket_url(config, "/user"), token=config.bitbucket_token)
        name = payload.get("display_name") or payload.get("nickname") or "?"
        print(f"{'bitbucket':<12} OK   {name}  (workspace {config.bitbucket_workspace})")
    except SystemExit as error:
        print(f"{'bitbucket':<12} FAIL {str(error).splitlines()[0]}")


def command_raw(config, options):
    path = options.path
    if not path.startswith("/"):
        raise SystemExit("raw needs a REST path starting with /")
    base = jira_url(config, path) if path.startswith("/rest/api") else confluence_url(config, path)
    print_json(request(config, base))


def command_configure(config, options):
    email = options.email or config.email
    token = options.token or os.environ.get("ATLASSIAN_TOKEN")
    if not email:
        raise SystemExit("configure needs --email, or ATLASSIAN_EMAIL in the environment")
    if not token:
        print("Paste the API token (input is hidden):", file=sys.stderr)
        token = getpass.getpass("")

    token = token.strip()
    path = save_config(email, token)
    print(f"Wrote {path}")
    print("Confirm the settings repo ignores it: .gitignore must list secrets/")

    probe = Config(email=email, token=token, token_source=path,
                   jira_host=config.jira_host, confluence_host=config.confluence_host)
    print()
    command_whoami(probe, options)
    if not options.force:
        print("\nIf jira says FAIL, the token or the email is wrong. Do not keep this file.")
def print_json(payload):
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def build_parser():
    parser = argparse.ArgumentParser(
        prog="atl",
        description="Read Jira and Confluence Cloud. Read-only. Token from ATLASSIAN_TOKEN, ATLASSIAN_TOKEN_CMD, or ~/.pi/agent/secrets/atlassian.env",
    )
    parser.set_defaults(mode="text", comments=10)
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_common(sub):
        sub.add_argument("--raw", action="store_true", help="print the raw JSON response")
        sub.add_argument("--rendered", dest="mode", action="store_const", const="rendered",
                         help="use server-rendered HTML so macros and smart links are resolved")
        sub.add_argument("--view", dest="mode", action="store_const", const="view",
                         help="Confluence export_view, macros already expanded")
        return sub

    whoami = subparsers.add_parser("whoami", help="show identity, hosts, and reachability")
    whoami.set_defaults(func=command_whoami)

    configure = subparsers.add_parser("configure", help="write the credential file, then verify it")
    configure.add_argument("--email")
    configure.add_argument("--token")
    configure.add_argument("--force", action="store_true", help="skip nothing; keeps the file even if verification fails")
    configure.set_defaults(func=command_configure)

    issue = add_common(subparsers.add_parser("issue", help="read one Jira issue"))
    issue.add_argument("key", metavar="KEY")
    issue.add_argument("--comments", type=int, default=10, help="how many recent comments (0 for none)")
    issue.add_argument("--wiki", dest="mode", action="store_const", const="wiki",
                       help="render descriptions with Jira v2 wiki markup instead of ADF")
    issue.set_defaults(func=command_issue)

    jql = subparsers.add_parser("jql", help="run a JQL query")
    jql.add_argument("query", metavar="JQL")
    jql.add_argument("--limit", type=int, default=20)
    jql.add_argument("--fields", nargs="+")
    jql.add_argument("--raw", action="store_true")
    jql.set_defaults(func=command_jql)

    page = add_common(subparsers.add_parser("page", help="read one Confluence page"))
    page.add_argument("page_id", metavar="ID", nargs="?", help="numeric page id")
    page.add_argument("--title", help="look the page up by title instead of id")
    page.add_argument("--space", default=DEFAULT_SPACE)
    page.add_argument("--children", action="store_true", help="also list child pages")
    page.set_defaults(func=command_page)

    cql = subparsers.add_parser("cql", help="run a Confluence CQL query")
    cql.add_argument("query", metavar="CQL")
    cql.add_argument("--limit", type=int, default=20)
    cql.add_argument("--raw", action="store_true")
    cql.set_defaults(func=command_cql)

    search = add_common(subparsers.add_parser("search", help="full-text search both products, or read an issue key"))
    search.add_argument("query", metavar="TEXT_OR_KEY")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=command_search)

    url = add_common(subparsers.add_parser("url", help="read whatever a browser URL points at"))
    url.add_argument("url", metavar="URL")
    url.add_argument("--comments", type=int, default=10)
    url.set_defaults(func=command_url)

    attach = subparsers.add_parser("attach", help="list attachments")
    attach.add_argument("issue", nargs="?", metavar="KEY")
    attach.add_argument("--page", dest="page_id", metavar="ID")
    attach.set_defaults(func=command_attach)

    get = subparsers.add_parser("get", help="download an attachment")
    get.add_argument("url", metavar="URL")
    get.add_argument("-o", "--output", required=True)
    get.set_defaults(func=command_get)

    raw = subparsers.add_parser("raw", help="GET any REST path and print JSON")
    raw.add_argument("path", metavar="PATH")
    raw.set_defaults(func=command_raw)

    bb = subparsers.add_parser("bb", help="read Bitbucket Cloud pull requests")
    bb_commands = bb.add_subparsers(dest="bb_command", required=True)

    def add_bb_common(sub):
        sub.add_argument("id", type=int, metavar="ID", help="pull request id")
        sub.add_argument("--repo", help="workspace/repo, a clone URL, or a bare repo name")
        sub.add_argument("--raw", action="store_true", help="print the raw JSON response")
        return sub

    bb_pr = add_bb_common(bb_commands.add_parser("pr", help="read one pull request"))
    bb_pr.set_defaults(func=command_bb_pr)

    bb_comments = add_bb_common(bb_commands.add_parser("comments", help="read every comment thread"))
    bb_comments.add_argument("--deleted", action="store_true", help="keep deleted comments")
    bb_comments.set_defaults(func=command_bb_comments)

    bb_files = add_bb_common(bb_commands.add_parser("files", help="per-file diffstat"))
    bb_files.set_defaults(func=command_bb_files)

    bb_diff = add_bb_common(bb_commands.add_parser("diff", help="the unified diff"))
    bb_diff.add_argument("-o", "--output", help="write the diff here instead of stdout")
    bb_diff.set_defaults(func=command_bb_diff)

    bb_raw = bb_commands.add_parser("raw", help="GET any Bitbucket REST path and print JSON")
    bb_raw.add_argument("path", metavar="PATH")
    bb_raw.set_defaults(func=command_bb_raw)

    return parser


def _force_utf8_output():
    """Make output safe to read through a pipe without breaking an interactive console.

    A pipe is the common consumer, so it gets UTF-8. An interactive console keeps its own
    encoding, because Windows Terminal and cmd.exe disagree about UTF-8, but both get
    errors="replace" so an emoji in a ticket can never raise UnicodeEncodeError.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            is_console = stream.isatty()
        except (ValueError, OSError):
            is_console = False
        try:
            reconfigure(encoding=None if is_console else "utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def main(argv=None):
    _force_utf8_output()
    parser = build_parser()
    options = parser.parse_args(argv)

    if options.command == "configure":
        email = options.email or os.environ.get("ATLASSIAN_EMAIL") or _configured_email() or ""
        config = Config(email=email, token="", token_source="", jira_host=DEFAULT_JIRA_HOST,
                        confluence_host=DEFAULT_CONFLUENCE_HOST)
        command_configure(config, options)
        return 0

    config = load_config()
    options.func(config, options)
    return 0


if __name__ == "__main__":
    sys.exit(main())
