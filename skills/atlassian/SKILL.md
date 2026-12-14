---
name: atlassian
description: Read Jira issues and Confluence pages, comments, attachments, and search results through the Atlassian REST API with an API token. Use when a task references a PFRXS/LCU/PCU/INS ticket key or a Confluence page, when a ticket body must be read before planning, or when a Jira or Confluence URL is pasted. Read-only.
---

# Atlassian reads

Read-only: every call is a `GET` or a search `POST`. Nothing writes, transitions, or comments.

```sh
ATL="$HOME/.pi/agent/skills/atlassian/scripts/atl"
sh "$ATL" issue PFRXS-1279
```

`sh` is part of the invocation, not decoration: it works in Git Bash, dash, bash, and zsh, and the
launcher finds a working `python3`, `python`, or `py -3` itself. Do not call `atl.py` directly.

## Entry points

| you have | command |
|---|---|
| issue key | `issue PFRXS-1279` |
| any browser URL | `url '<url>'` |
| page id | `page 123456` |
| page title | `page --title 'POST wakeup sequence'` |
| a question | `search 'TWDT reset'` |
| JQL or saved filter | `jql 'project = PFRXS AND status != Closed'` |
| space text search | `cql 'space = PFRXDDD and text ~ POSTCOM'` |
| an attachment | `attach PFRXS-1279`, then `get '<url>' -o /tmp/x.png` |
| anything else | `raw /rest/api/3/issue/PFRXS-1279/worklog` |

`url` accepts `…/browse/KEY`, `…/jira/browse/KEY`, `…/pages/<id>/Title`, and
`…/display/SPACE/Title`. It refuses `…/wiki/x/AbCdE` tiny links rather than guessing.

## When the output looks wrong

Jira stores rich text as ADF; Confluence stores storage-format XHTML with macros. Both flatten to
text by default. A marker such as `[macro: …]` or `[smart-link: …]` means switch renderer, not
that content is missing:

| flag | use when |
|---|---|
| `--rendered` | Jira macros, smart links, or dynamic content stay unresolved |
| `--view` | Confluence macros or includes stay unresolved |
| `--wiki` | ADF flattening loses list or table structure |
| `--raw` | nothing else explains the output |

Nothing is silently dropped: an unsupported node prints `[type]` with its text kept.
`references/formatting.md` lists every handled ADF node and macro, and the known gaps.

Attachments are not body text. `attach` lists them, `get` downloads one, then open the file with
the read tool.

## Credentials

`whoami` prints the email, the credential source (never the token), both hosts, and whether each
site accepts the token. Run it first after any credential change, and read its errors literally:
they name the cause, including the case where a 404 on a real key means missing permissions.

Resolution order: `ATLASSIAN_TOKEN` → `ATLASSIAN_TOKEN_CMD` → `~/.pi/agent/secrets/atlassian.env`
→ legacy `JIRA_PAT`. `ATLASSIAN_TOKEN_CMD` runs a command and uses its stdout, for `op read` or a
DPAPI lookup. Hosts override with `ATLASSIAN_JIRA_HOST` and `ATLASSIAN_CONFLUENCE_HOST`.

No command accepts a token as an argument, so it cannot reach shell history or a diff.
