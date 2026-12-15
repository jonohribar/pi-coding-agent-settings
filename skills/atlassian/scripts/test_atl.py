"""Offline tests for atl.py. Run: python3 test_atl.py

Covers the two renderers and the URL classifier, which is where real Jira and Confluence
content breaks. No network and no credentials.
"""

import unittest

import atl


class AdfTests(unittest.TestCase):
    def doc(self, *content):
        return {"type": "doc", "content": list(content)}

    def text(self, value, *marks):
        node = {"type": "text", "text": value}
        if marks:
            node["marks"] = [{"type": m} if isinstance(m, str) else m for m in marks]
        return node

    def para(self, *content):
        return {"type": "paragraph", "content": list(content)}

    def test_plain_paragraph(self):
        self.assertEqual(atl.adf_to_text(self.doc(self.para(self.text("hello")))), "hello")

    def test_marks_and_link(self):
        node = self.text("docs", {"type": "link", "attrs": {"href": "https://x.test"}})
        self.assertIn("<https://x.test>", atl.adf_to_text(self.doc(self.para(node))))
        self.assertIn("**bold**", atl.adf_to_text(self.doc(self.para(self.text("bold", "strong")))))

    def test_bullet_list_indents(self):
        item = {"type": "listItem", "content": [self.para(self.text("one"))]}
        rendered = atl.adf_to_text(self.doc({"type": "bulletList", "content": [item]}))
        self.assertEqual(rendered.strip(), "- one")

    def test_nested_list_keeps_depth(self):
        inner = {"type": "bulletList", "content": [{"type": "listItem", "content": [self.para(self.text("deep"))]}]}
        outer = {"type": "listItem", "content": [self.para(self.text("shallow")), inner]}
        rendered = atl.adf_to_text(self.doc({"type": "bulletList", "content": [outer]}))
        self.assertIn("deep", rendered)
        self.assertGreater(rendered.split("\n")[1].index("deep"), rendered.split("\n")[0].index("shallow"))

    def test_table_becomes_pipe_rows(self):
        def cell(value):
            return {"type": "tableCell", "content": [self.para(self.text(value))]}

        table = {
            "type": "table",
            "content": [
                {"type": "tableRow", "content": [cell("a"), cell("b")]},
                {"type": "tableRow", "content": [cell("1"), cell("2")]},
            ],
        }
        rendered = atl.adf_to_text(self.doc(table))
        self.assertIn("| a | b |", rendered)
        self.assertIn("| 1 | 2 |", rendered)

    def test_smart_link_is_not_dropped(self):
        node = {"type": "inlineCard", "attrs": {"url": "https://jira.test/browse/PFRXS-1"}}
        self.assertIn("https://jira.test/browse/PFRXS-1", atl.adf_to_text(self.doc(self.para(node))))

    def test_media_and_attachment_marker(self):
        node = {"type": "media", "attrs": {"type": "file", "alt": "diagram.png"}}
        self.assertIn("[file: diagram.png]", atl.adf_to_text(self.doc(self.para(node))))

    def test_mention_and_date(self):
        mention = {"type": "mention", "attrs": {"text": "@Jonathan"}}
        date = {"type": "date", "attrs": {"timestamp": "1700000000000"}}
        rendered = atl.adf_to_text(self.doc(self.para(mention, self.text(" "), date)))
        self.assertIn("@Jonathan", rendered)
        self.assertIn("2023-11-14", rendered)

    def test_unknown_node_keeps_its_text(self):
        node = {"type": "mysteryBlock", "content": [self.para(self.text("survives"))]}
        rendered = atl.adf_to_text(self.doc(node))
        self.assertIn("survives", rendered)
        self.assertIn("[mysteryBlock]", rendered)

    def test_code_block_fenced_with_language(self):
        node = {"type": "codeBlock", "attrs": {"language": "c"}, "content": [self.text("int x;")]}
        rendered = atl.adf_to_text(self.doc(node))
        self.assertIn("```c", rendered)
        self.assertIn("int x;", rendered)

    def test_extension_macro_marker(self):
        node = {"type": "bodiedExtension", "attrs": {"extensionKey": "toc"}, "content": [self.para(self.text("body"))]}
        rendered = atl.adf_to_text(self.doc(node))
        self.assertIn("[macro: toc]", rendered)
        self.assertIn("body", rendered)


class StorageTests(unittest.TestCase):
    def test_paragraph_and_heading(self):
        rendered = atl.markup_to_text("<h2>Title</h2><p>Body text.</p>")
        self.assertIn("## Title", rendered)
        self.assertIn("Body text.", rendered)

    def test_structured_macro_keeps_body(self):
        markup = (
            '<ac:structured-macro ac:name="note">'
            '<ac:rich-text-body><p>read this</p></ac:rich-text-body>'
            "</ac:structured-macro>"
        )
        rendered = atl.markup_to_text(markup)
        self.assertIn("[macro: note]", rendered)
        self.assertIn("read this", rendered)

    def test_parameter_is_surfaced(self):
        markup = '<ac:structured-macro ac:name="toc"><ac:parameter ac:name="maxLevel">2</ac:parameter></ac:structured-macro>'
        self.assertIn("maxLevel=2", atl.markup_to_text(markup))

    def test_attachment_and_page_links(self):
        markup = '<p>See <ac:image><ri:attachment ri:filename="diagram.png"/></ac:image> and <ac:link><ri:page ri:content-title="POSTCOM"/></ac:link></p>'
        rendered = atl.markup_to_text(markup)
        self.assertIn("[attachment: diagram.png]", rendered)
        self.assertIn("[page: POSTCOM]", rendered)

    def test_table_pipe_rows(self):
        markup = "<table><tbody><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></tbody></table>"
        rendered = atl.markup_to_text(markup)
        self.assertIn("| A | B |", rendered)
        self.assertIn("| 1 | 2 |", rendered)

    def test_ordered_and_unordered_lists(self):
        self.assertIn("- one", atl.markup_to_text("<ul><li>one</li></ul>"))
        self.assertIn("1. one", atl.markup_to_text("<ol><li>one</li></ol>"))

    def test_time_element_keeps_datetime(self):
        self.assertIn("2026-12-14", atl.markup_to_text('<time datetime="2026-12-14">today</time>'))

    def test_list_item_wrapped_in_paragraph_stays_on_one_line(self):
        # Confluence writes <li><p>text</p></li>; the text must not fall below its bullet.
        rendered = atl.markup_to_text("<ul><li><p><strong>PWS</strong> owns the rails.</p></li></ul>")
        self.assertIn("- **PWS** owns the rails.", rendered)
        self.assertNotIn("-\n", rendered)

    def test_paragraph_of_only_a_dash_keeps_its_break(self):
        # A paragraph whose whole content is "-" must not be mistaken for a list marker.
        self.assertEqual(atl.markup_to_text("<p>-</p><p>next</p>"), "-\nnext")

    def test_paragraph_of_only_an_asterisk_keeps_its_break(self):
        self.assertEqual(atl.markup_to_text("<p>*</p><p>next</p>"), "*\nnext")

    def test_ordered_item_wrapped_in_paragraph(self):
        rendered = atl.markup_to_text("<ol><li><p>first</p></li></ol>")
        self.assertIn("1. first", rendered)

    def test_empty_input(self):
        self.assertEqual(atl.markup_to_text(""), "")
        self.assertEqual(atl.markup_to_text(None), "")


class SharedHelperTests(unittest.TestCase):
    """The two renderers must emit the same table shape from one helper."""

    def test_pads_ragged_rows(self):
        lines = atl._format_pipe_table([["a", "b"], ["1"]])
        self.assertEqual(lines, ["| a | b |", "|---|---|", "| 1 |  |"])

    def test_empty_rows(self):
        self.assertEqual(atl._format_pipe_table([]), [])

    def test_both_renderers_agree_on_shape(self):
        adf = {"type": "doc", "content": [{
            "type": "table",
            "content": [
                {"type": "tableRow", "content": [
                    {"type": "tableCell", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "a"}]}]},
                    {"type": "tableCell", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "b"}]}]},
                ]},
            ],
        }]}
        from_adf = atl.adf_to_text(adf).strip().split("\n")
        from_storage = atl.markup_to_text("<table><tr><th>a</th><th>b</th></tr></table>").split("\n")
        self.assertEqual(from_adf[0], from_storage[0])
        self.assertEqual(from_adf[1], from_storage[1])

    def test_epoch_ms_formats_and_falls_back(self):
        self.assertEqual(atl._format_epoch_ms(1700000000000), "2023-11-14")
        self.assertEqual(atl._format_epoch_ms(None), "[date]")
        self.assertEqual(atl._format_epoch_ms("not-a-number"), "not-a-number")


class UrlTests(unittest.TestCase):
    config = atl.Config("e", "t", "s", atl.DEFAULT_JIRA_HOST, atl.DEFAULT_CONFLUENCE_HOST)

    def test_browse_url(self):
        kind, value = atl.classify_url(self.config, "https://x.atlassian.net/browse/PFRXS-1279")
        self.assertEqual((kind, value), ("issue", "PFRXS-1279"))

    def test_jira_new_ui_url(self):
        kind, value = atl.classify_url(self.config, "https://x.atlassian.net/jira/software/c/projects/PFRXS/boards/1?selectedIssue=PFRXS-1279")
        self.assertEqual(kind, "unknown")

    def test_jira_browse_in_new_ui(self):
        kind, value = atl.classify_url(self.config, "https://x.atlassian.net/jira/browse/LCU-78")
        self.assertEqual((kind, value), ("issue", "LCU-78"))

    def test_confluence_page_id(self):
        kind, value = atl.classify_url(self.config, "https://x.atlassian.net/wiki/spaces/PFRXDDD/pages/123456/Title")
        self.assertEqual((kind, value), ("page", "123456"))

    def test_confluence_display(self):
        kind, value = atl.classify_url(self.config, "https://x.atlassian.net/wiki/display/PFRXDDD/POSTCOM+architecture")
        self.assertEqual(kind, "page-title")
        self.assertEqual(value, ("PFRXDDD", "POSTCOM architecture"))

    def test_tiny_link_is_reported_not_guessed(self):
        kind, _ = atl.classify_url(self.config, "https://x.atlassian.net/wiki/x/AbCdE")
        self.assertEqual(kind, "unknown")


class ConfigTests(unittest.TestCase):
    def test_env_file_parser(self):
        import tempfile, os
        with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False) as handle:
            handle.write("# comment\nATLASSIAN_EMAIL=a@b.test\nATLASSIAN_TOKEN='tok'\n\n")
            path = handle.name
        try:
            values = atl._parse_env_file(path)
            self.assertEqual(values["ATLASSIAN_EMAIL"], "a@b.test")
            self.assertEqual(values["ATLASSIAN_TOKEN"], "tok")
        finally:
            os.unlink(path)


class IssueFormatTests(unittest.TestCase):
    """Exercises the whole printed record, not just one node."""

    def options(self, **overrides):
        import argparse
        base = dict(mode="text", comments=10, raw=False)
        base.update(overrides)
        return argparse.Namespace(**base)

    def issue(self):
        def para(*c):
            return {"type": "paragraph", "content": list(c)}
        def text(v, *marks):
            node = {"type": "text", "text": v}
            if marks:
                node["marks"] = [{"type": m} if isinstance(m, str) else m for m in marks]
            return node
        def cell(v):
            return {"type": "tableCell", "content": [para(text(v))]}

        description = {"type": "doc", "content": [
            {"type": "heading", "attrs": {"level": 2}, "content": [text("Key details")]},
            para(text("Power, Pump, Laser, Thermocouples.")),
            {"type": "bulletList", "content": [
                {"type": "listItem", "content": [para(text("Test LCU functionality"))]},
                {"type": "listItem", "content": [para(text("Test PCU functionality"))]},
            ]},
            {"type": "panel", "attrs": {"panelType": "warning"}, "content": [para(text("benchtop required"))]},
            {"type": "table", "content": [
                {"type": "tableRow", "content": [cell("board"), cell("result")]},
                {"type": "tableRow", "content": [cell("tau_b02"), cell("pass")]},
            ]},
            para({"type": "inlineCard", "attrs": {"url": "https://x.atlassian.net/browse/PFRXS-1292"}}),
            para({"type": "mention", "attrs": {"text": "@Jonathan"}}),
            {"type": "mediaSingle", "content": [
                {"type": "media", "attrs": {"type": "file", "alt": "wakeup.png"}},
            ]},
        ]}

        return {
            "key": "PFRXS-1279",
            "fields": {
                "summary": "Investigate impacts of FW changes on core functionality",
                "status": {"name": "In Progress"},
                "issuetype": {"name": "Task"},
                "priority": {"name": "Medium"},
                "assignee": {"displayName": "Jonathan Hribar"},
                "reporter": {"displayName": "Someone"},
                "updated": "2026-12-14T09:00:00.000+0000",
                "labels": ["bench", "post"],
                "components": [{"name": "firmware"}],
                "parent": {"key": "PFRXS-1292", "fields": {"summary": "POSTCOM"}},
                "issuelinks": [{
                    "type": {"name": "Relates", "outward": "relates to"},
                    "outwardIssue": {"key": "PFRXS-1291", "fields": {"summary": "TSL"}},
                }],
                "subtasks": [{"key": "PFRXS-1279.1", "fields": {"summary": "Test TAU"}}],
                "attachment": [{"filename": "log.txt", "size": 2048, "mimeType": "text/plain",
                                "content": "https://x.atlassian.net/secure/attachment/1/log.txt"}],
                "comment": {"comments": [{
                    "id": "10", "author": {"displayName": "Jonathan Hribar"},
                    "created": "2026-12-13T10:00:00.000+0000",
                    "body": {"type": "doc", "content": [para(text("first finding"))]},
                }]},
                "description": description,
            },
        }

    def test_record_keeps_every_section(self):
        rendered = atl.format_issue(None, self.issue(), self.options())
        for needle in (
            "# PFRXS-1279 Investigate impacts",
            "status:   In Progress",
            "labels:   bench, post",
            "parent:   PFRXS-1292",
            "## Links", "relates to: PFRXS-1291",
            "## Subtasks", "PFRXS-1279.1",
            "## Description", "## Key details",
            "- Test LCU functionality",
            "**WARNING**", "benchtop required",
            "| board | result |",
            "https://x.atlassian.net/browse/PFRXS-1292",
            "@Jonathan",
            "[file: wakeup.png]",
            "## Comments", "**Jonathan Hribar**", "first finding",
            "## Attachments", "log.txt (2 KB",
        ):
            self.assertIn(needle, rendered, needle)

    def test_comment_limit(self):
        options = self.options(comments=0)
        rendered = atl.format_issue(None, self.issue(), options)
        self.assertNotIn("## Comments", rendered)
        self.assertNotIn("first finding", rendered)


class PageFormatTests(unittest.TestCase):
    def options(self, **overrides):
        import argparse
        base = dict(mode="text", comments=10, raw=False)
        base.update(overrides)
        return argparse.Namespace(**base)

    def page(self):
        storage = (
            "<h2>Bring-up phases</h2>"
            "<p>See <ac:image><ri:attachment ri:filename=\"wakeup.png\"/></ac:image></p>"
            '<ac:structured-macro ac:name="warning"><ac:rich-text-body><p>do not skip</p></ac:rich-text-body></ac:structured-macro>'
            "<table><tbody><tr><th>unit</th><th>role</th></tr><tr><td>TAU</td><td>initiator</td></tr></tbody></table>"
            "<ul><li>power</li><li>pump</li></ul>"
            '<p>Related: <ac:link><ri:page ri:content-title="POSTCOM architecture"/></ac:link></p>'
        )
        return {
            "id": "123456", "title": "POST wakeup sequence",
            "space": {"key": "PFRXDDD"},
            "version": {"number": 7, "when": "2026-12-01T00:00:00.000Z"},
            "ancestors": [{"title": "ProFocal RX"}, {"title": "Design"}],
            "body": {"storage": {"value": storage}},
            "children": {"attachment": {"results": [{
                "title": "wakeup.drawio",
                "extensions": {"fileSize": 40960, "mediaType": "application/xml"},
                "_links": {"download": "/download/attachments/123456/wakeup.drawio"},
            }]}},
        }

    def test_page_record(self):
        rendered = atl.format_page(self.page(), self.options())
        for needle in (
            "# POST wakeup sequence",
            "space:   PFRXDDD",
            "version: 7",
            "path:    ProFocal RX > Design > POST wakeup sequence",
            "## Body", "## Bring-up phases",
            "[attachment: wakeup.png]",
            "[macro: warning]", "do not skip",
            "| unit | role |", "| TAU | initiator |",
            "- power",
            "[page: POSTCOM architecture]",
            "## Attachments", "wakeup.drawio (40 KB)",
        ):
            self.assertIn(needle, rendered, needle)


class RepositorySlugTests(unittest.TestCase):
    config = atl.Config("e", "t", "s", atl.DEFAULT_JIRA_HOST, atl.DEFAULT_CONFLUENCE_HOST)

    def slug(self, value):
        return atl._repository_slug(self.config, value)

    def test_workspace_qualified_passes_through(self):
        self.assertEqual(self.slug("ws/repo"), "ws/repo")

    def test_bare_name_takes_the_workspace(self):
        self.assertEqual(self.slug("repo"), f"{atl.DEFAULT_BITBUCKET_WORKSPACE}/repo")

    def test_clone_urls_from_both_protocols(self):
        self.assertEqual(self.slug("git@ssh.bitbucket.org:ws/repo.git"), "ws/repo")
        self.assertEqual(self.slug("https://bitbucket.org/ws/repo.git"), "ws/repo")

    def test_missing_repository_says_how_to_supply_one(self):
        with self.assertRaises(SystemExit) as caught:
            self.slug("")
        self.assertIn("BITBUCKET_REPOSITORY", str(caught.exception))


class PullRequestFormatTests(unittest.TestCase):
    pr = {
        "id": 195, "title": "PFRXS-1279", "state": "OPEN",
        "author": {"display_name": "Ada"},
        "created_on": "2026-12-14T04:07:24.335662+00:00",
        "source": {"branch": {"name": "feature"}},
        "destination": {"branch": {"name": "develop"}},
        "comment_count": 2, "task_count": 0,
        "participants": [{"user": {"display_name": "Grace"}, "role": "REVIEWER",
                           "state": "changes_requested", "approved": False}],
        "description": "Adds a text library",
    }
    diffstat = [
        {"new": {"path": "src/lib/text/text.c"}, "status": "added",
         "lines_added": 400, "lines_removed": 0},
        {"new": {"path": "src/apps/log/log.c"}, "status": "modified",
         "lines_added": 85, "lines_removed": 38},
    ]

    def test_record_carries_the_review_verdict(self):
        rendered = atl.format_pull_request(self.pr, self.diffstat)
        for needle in ("#195 PFRXS-1279", "branch:     feature -> develop",
                       "files:      2 (+485 -38)",
                       "reviewer:   Grace - changes_requested, not approved",
                       "## Description", "Adds a text library"):
            self.assertIn(needle, rendered, needle)

    def test_diffstat_totals_and_aligns(self):
        rendered = atl.format_diffstat(self.diffstat)
        self.assertIn("   485     38  total     2 files", rendered)
        self.assertIn("src/lib/text/text.c", rendered)

    def test_replies_follow_their_parent(self):
        comments = [
            {"id": 2, "parent": {"id": 1}, "content": {"raw": "agreed"},
             "user": {"display_name": "Grace"}},
            {"id": 1, "content": {"raw": "stale comment?"}, "user": {"display_name": "Grace"},
             "inline": {"path": "src/apps/log/log.c", "to": 74}},
        ]
        rendered = atl.format_pr_comments(comments)
        self.assertLess(rendered.index("comment 1"), rendered.index("comment 2"))
        self.assertIn("src/apps/log/log.c:74", rendered)
        self.assertIn("\n    agreed", rendered)

    def test_comment_with_a_deleted_parent_still_prints(self):
        comments = [{"id": 7, "parent": {"id": 6}, "content": {"raw": "orphan"},
                     "user": {"display_name": "Grace"}}]
        self.assertIn("orphan", atl.format_pr_comments(comments))


if __name__ == "__main__":
    unittest.main(verbosity=2)
