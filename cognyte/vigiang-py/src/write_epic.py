import argparse
import re
from pathlib import Path

import urllib3
from dotenv import load_dotenv
from jira import JIRA, JIRAError

from shared import write_content
from shared.environment import get_vigia_ng2_path
from write_jiras import connect_jira


ISSUE_FIELDS = "summary,issuetype,assignee,reporter,description"

# Child issues assigned to or reported by these users (Jira display names) are skipped.
IGNORED_USERS = (
    "Junior, Denis",
    "Pereira, Ariane",
    "Almeida, Bruno Garcia de",
    "Igor José Melo",
    "De Barcelos Martins, Rodrigo"
)

# "Epic Link" is used by Jira Server/Data Center; "parent" by newer Jira versions.
CHILD_JQL_TEMPLATES = (
    '"Epic Link" = {key} ORDER BY key',
    "parent = {key} ORDER BY key",
)


def get_epic(client: JIRA, key: str):
    """Fetch the epic issue, returning ``None`` (and logging) when unavailable."""
    try:
        return client.issue(key, fields=ISSUE_FIELDS)
    except JIRAError as e:
        message = (e.text or "").strip() or str(e)
        print(f"❌ Could not fetch epic '{key}': HTTP {e.status_code}: {message}")
        return None


def get_epic_children(client: JIRA, key: str) -> list:
    """
    Return every child issue of an epic, trying each JQL in ``CHILD_JQL_TEMPLATES``
    until one returns results. ``maxResults=False`` makes the client paginate.
    """
    for template in CHILD_JQL_TEMPLATES:
        jql = template.format(key=key)
        try:
            issues = list(client.search_issues(jql, fields=ISSUE_FIELDS, maxResults=False))
        except JIRAError as e:
            message = (e.text or "").strip() or str(e)
            print(f"⚠️ JQL failed ({jql}): HTTP {e.status_code}: {message}")
            continue
        if issues:
            return issues
    return []


def _name(value) -> str:
    """Return a Jira object's display name (users) or name (issue types)."""
    if value is None:
        return ""
    return getattr(value, "displayName", None) or getattr(value, "name", "") or ""


def issue_to_dict(issue, server_url: str) -> dict:
    fields = issue.fields
    return {
        "key": issue.key,
        "url": f"{server_url}/browse/{issue.key}",
        "title": (getattr(fields, "summary", "") or "").strip(),
        "type": _name(getattr(fields, "issuetype", None)),
        "assignee": _name(getattr(fields, "assignee", None)),
        "reporter": _name(getattr(fields, "reporter", None)),
        "description": (getattr(fields, "description", "") or "").strip(),
    }


def _code_block(content: str) -> str:
    """Wrap content in a fence longer than any backtick run inside it."""
    longest = max((len(run) for run in re.findall(r"`+", content)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{content}\n{fence}\n"


def format_issue_md(issue: dict, heading: str) -> str:
    description = _code_block(issue["description"]) if issue["description"] else "_No description._\n"
    lines = [
        f"{heading} [{issue['key']}] {issue['title']}\n",
        "\n",
        f"- URL: {issue['url']}\n",
        f"- Type: {issue['type']}\n",
        f"- Assignee: {issue['assignee']}\n",
        f"- Reporter: {issue['reporter']}\n",
        "\n",
        "**Description:**\n",
        "\n",
        description,
        "\n",
    ]
    return "".join(lines)


def build_epic_md(epic: dict, children: list[dict]) -> str:
    parts = [format_issue_md(epic, "#"), f"# Child issues ({len(children)})\n\n"]
    if not children:
        parts.append("_No child issues found._\n")
    for child in children:
        parts.append(format_issue_md(child, "##"))
    return "".join(parts)


def is_ignored(issue: dict, ignored_users=IGNORED_USERS) -> bool:
    """True when the issue's assignee or reporter is in ``ignored_users`` (case-insensitive)."""
    ignored = {user.strip().casefold() for user in ignored_users}
    return any(issue[field].strip().casefold() in ignored for field in ("assignee", "reporter"))


# usage example: python src/write_epic.py 3.3 VRP-2486
def main(version: str, epic_key: str) -> None:
    version = version.strip()
    epic_key = epic_key.strip().upper()
    print(f"Starting to write epic {epic_key} (version {version})...")

    version_dir = Path(get_vigia_ng2_path()) / version / '.tasks' / version
    if not version_dir.is_dir():
        raise FileNotFoundError(f"Version folder does not exist: {version_dir}")

    load_dotenv()
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    client = connect_jira()

    epic_issue = get_epic(client, epic_key)
    if epic_issue is None:
        raise SystemExit(1)

    children = get_epic_children(client, epic_key)
    print(f"Found {len(children)} child issue(s).")

    epic = issue_to_dict(epic_issue, client.server_url)
    child_dicts = [issue_to_dict(issue, client.server_url) for issue in children]
    kept = [child for child in child_dicts if not is_ignored(child)]
    if len(kept) != len(child_dicts):
        print(f"Ignored {len(child_dicts) - len(kept)} child issue(s) from ignored users.")
    child_dicts = kept

    output_dir = version_dir / epic_key
    if not output_dir.exists():
        output_dir.mkdir(parents=True)
    output_path = output_dir / f"{epic_key}.jira.md"
    write_content(output_path, build_epic_md(epic, child_dicts))

    print("\nEnding script.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Write a Jira epic and its child issues to markdown.")
    parser.add_argument("version", help="Version folder under C:\\work\\vigiang2 (e.g. '3.3').")
    parser.add_argument("epic_key", help="Epic key (e.g. 'VRP-1234').")
    args = parser.parse_args()
    main(args.version, args.epic_key)

