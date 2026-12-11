from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from jira import JIRAError

from write_epic import build_epic_md, get_epic, get_epic_children, is_ignored, issue_to_dict


def make_issue(key, **fields):
    return SimpleNamespace(key=key, fields=SimpleNamespace(**fields))


def test_get_epic_children_uses_epic_link_first():
    client = MagicMock()
    client.search_issues.return_value = [make_issue("VRP-2")]

    result = get_epic_children(client, "VRP-1")

    assert [i.key for i in result] == ["VRP-2"]
    assert client.search_issues.call_count == 1
    assert '"Epic Link" = VRP-1' in client.search_issues.call_args.args[0]


def test_get_epic_children_falls_back_to_parent_on_error():
    client = MagicMock()
    client.search_issues.side_effect = [
        JIRAError(status_code=400, text="Field 'Epic Link' does not exist"),
        [make_issue("VRP-3")],
    ]

    result = get_epic_children(client, "VRP-1")

    assert [i.key for i in result] == ["VRP-3"]
    assert "parent = VRP-1" in client.search_issues.call_args.args[0]


def test_get_epic_children_falls_back_to_parent_when_empty():
    client = MagicMock()
    client.search_issues.side_effect = [[], [make_issue("VRP-4")]]

    assert [i.key for i in get_epic_children(client, "VRP-1")] == ["VRP-4"]


def test_get_epic_children_returns_empty_when_nothing_found():
    client = MagicMock()
    client.search_issues.side_effect = [[], []]

    assert get_epic_children(client, "VRP-1") == []


def test_get_epic_returns_none_on_error():
    client = MagicMock()
    client.issue.side_effect = JIRAError(status_code=404, text="Issue Does Not Exist")

    assert get_epic(client, "VRP-1") is None


def test_issue_to_dict_reads_all_fields():
    issue = make_issue(
        "VRP-2",
        summary=" Fix login ",
        issuetype=SimpleNamespace(name="Story"),
        assignee=SimpleNamespace(displayName="Ana", name="ana"),
        reporter=SimpleNamespace(displayName="Bob", name="bob"),
        description="Steps to reproduce",
    )

    result = issue_to_dict(issue, "https://jira.example")

    assert result == {
        "key": "VRP-2",
        "url": "https://jira.example/browse/VRP-2",
        "title": "Fix login",
        "type": "Story",
        "assignee": "Ana",
        "reporter": "Bob",
        "description": "Steps to reproduce",
    }


def test_issue_to_dict_handles_missing_fields():
    result = issue_to_dict(make_issue("VRP-2", assignee=None, description=None), "https://jira.example")

    assert result["title"] == ""
    assert result["assignee"] == ""
    assert result["type"] == ""
    assert result["description"] == ""


def test_build_epic_md():
    epic = issue_to_dict(make_issue("VRP-1", summary="Epic"), "https://jira.example")
    child = issue_to_dict(
        make_issue("VRP-2", summary="Child", description="Details", reporter=SimpleNamespace(displayName="Bob")),
        "https://jira.example",
    )

    md = build_epic_md(epic, [child])

    assert md.startswith("# [VRP-1] Epic\n")
    assert "# Child issues (1)\n" in md
    assert "## [VRP-2] Child\n" in md
    assert "- Status" not in md
    assert "- Reporter: Bob\n" in md
    assert "```\nDetails\n```\n" in md
    assert "_No description._" in md


def test_build_epic_md_uses_longer_fence_when_description_has_backticks():
    epic = issue_to_dict(make_issue("VRP-1", summary="Epic", description="see ```code```"), "https://jira.example")

    assert "````\nsee ```code```\n````\n" in build_epic_md(epic, [])


def test_build_epic_md_without_children():
    epic = issue_to_dict(make_issue("VRP-1", summary="Epic"), "https://jira.example")

    assert "_No child issues found._" in build_epic_md(epic, [])

@pytest.mark.parametrize(
    "assignee, reporter, expected",
    [
        ("Junior, Denis", "Someone", True),
        ("Someone", "Pereira, Ariane", True),
        ("  almeida, bruno garcia de ", "", True),
        ("Someone", "Other", False),
        ("", "", False),
    ],
)
def test_is_ignored(assignee, reporter, expected):
    issue = {"assignee": assignee, "reporter": reporter}

    assert is_ignored(issue) is expected
