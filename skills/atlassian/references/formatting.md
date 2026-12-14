# What the renderers handle

Two formats carry every piece of rich content, and both are lossy when flattened. This page
records what survives and what turns into a marker, so a marker can be read as "switch renderer"
rather than as missing content.

## Jira: Atlassian Document Format

Default renderer, `atl.py:adf_to_text`.

| ADF node | text output |
|---|---|
| `paragraph` | the line itself |
| `heading` | `## ` repeated to `attrs.level` |
| `text` + `strong` / `em` / `strike` / `code` | `**x**`, `_x_`, `~~x~~`, `` `x` `` |
| `text` + `link` | `label <href>` |
| `text` + `underline` | `_x_` |
| `hardBreak` | newline |
| `rule` | `---` |
| `bulletList` / `orderedList` / `listItem` | `-` and `1.`, indented two spaces per depth |
| `taskList` / `taskItem` | `- [x]` or `- [ ]`, from `attrs.state` |
| `codeBlock` | fenced, with `attrs.language` on the fence |
| `blockquote` | `> ` prefix |
| `panel` | `**WARNING**` / `**INFO**` / `**NOTE**` from `attrs.panelType`, body beneath |
| `expand` / `nestedExpand` | `**title**`, body beneath |
| `table` | pipe table; first row becomes the header |
| `media` / `mediaSingle` | `[file: alt] url` or `[image: alt] url` |
| `inlineCard` / `blockCard` / `embedCard` | `<url>`; a smart link without a URL prints `[smart-link: name]` |
| `mention` | `@name` from `attrs.text` or `displayName` |
| `emoji` | the emoji character |
| `date` | `YYYY-MM-DD` from the epoch-millisecond `attrs.timestamp` |
| `status` | `[label]` |
| `extension` / `bodiedExtension` / `multiBodiedExtension` | `[macro: extensionKey params]`, body beneath |
| `decisionList` | `**Decision:**` then the items |
| `layoutSection` / `layoutColumn` | flattened, so side-by-side panels read in order |
| anything else | `[nodeType]` followed by whatever text it contains |

A node with children always renders its children, so an unknown wrapper cannot swallow a
description. Only a node with neither text nor children is dropped.

## Confluence: storage-format XHTML

Default renderer, `atl.py:storage_to_text`. The same parser handles `body.export_view` (`--view`)
and Jira `renderedFields` (`--rendered`), which are ordinary HTML.

| markup | text output |
|---|---|
| `h1`…`h6`, `p`, `div`, `br`, `hr` | `#`…`######`, blank lines, newline, `---` |
| `strong`, `em`, `code` | `**x**`, `_x_`, `` `x` `` |
| `ul` / `ol` / `li` | `-` and `1.`, nested by depth |
| `table` / `tr` / `th` / `td` | pipe table |
| `pre` | fenced block |
| `blockquote` | `> ` prefix |
| `time` | the `datetime` attribute |
| `ac:structured-macro` | `[macro: name]`; a parameter prints as `(name=value)`; `ac:rich-text-body` body follows |
| `ac:image` + `ri:attachment` | `[attachment: filename]` |
| `ri:page` | `[page: title]` |
| `ri:user` | `@username` or `@account-id` |
| `ri:url` | `<url>` |
| `ri:space` | `[space: KEY]` |
| `ac:link` | flattened to whatever it wraps |
| `ac:task-list` / `ac:task` | lines in order; the `ac:task-status` value is not rendered as a checkbox |
| `ac:placeholder` | `[placeholder]` |

## Known gaps

These are the cases where the default renderer under-reports, and the reason `--view`,
`--rendered`, `--wiki`, and `--raw` exist.

- **Include macros.** `[macro: include]` with a `[page: …]` child names the page but does not
  fetch it. Read that page with `page --title`. Includes are one level only by design: following
  them automatically hides which page a fact came from.
- **Excerpt and excerpt-include.** Same as include: the macro is named, the content is not
  spliced in.
- **drawio, excalidraw, and other canvas macros.** The macro name and its parameters survive;
  the diagram does not. It is an attachment, so use `attach` then `get`, or `--view` for the
  rendered fallback image label.
- **Jira "Issues" and "TOC" macros.** Macro name and parameters survive; the generated list
  does not. Use `--rendered`, which expands them server-side.
- **Task status.** `ac:task-status` is read but not printed as `[x]`, because Confluence writes
  `complete`/`incomplete` text that is easy to conflate with Jira's `DONE`.
- **Mentions without a display name.** ADF `mention` with only an `accountId` prints the id.
  Resolve it with `raw /rest/api/3/user?accountId=…`.
- **Attachments inside `renderedFields`.** The Jira rendered HTML links attachments by URL; the
  metadata block under `## Attachments` is the reliable list.

## Why the token never appears in output

Every request builds the `Authorization` header inside `atl.py` from the environment or the
credential file. `whoami` prints the credential *source*, never the value. No command takes a
token as an argument, so nothing can put one into a transcript, a shell history, or a diff.
