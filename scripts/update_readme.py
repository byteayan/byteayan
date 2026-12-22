#!/usr/bin/env python3
"""Render README.md from README.template.md with live pull request data."""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import cards

USER = "byteayan"
ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "README.template.md"
README = ROOT / "README.md"
ASSETS = ROOT / "assets"
HEADER = "<!-- AUTO-GENERATED from README.template.md — do not edit by hand -->\n"
UPDATED_RE = re.compile(r"Auto-updated [^·]*·")

TEAM_OWNER = "arshilkxwork"

# "repos" lists single repositories, "owner" covers every repository of an account.
PROJECTS = [
    {
        "name": "Apache HugeGraph",
        "repos": ["apache/hugegraph", "apache/hugegraph-doc"],
        "focus": "Server, PD and Store fixes, non-root Docker images, RocksDB memory sizing, crash diagnostics, deployment docs.",
    },
    {
        "name": "Open Food Facts",
        "owner": "openfoodfacts",
        "focus": "Explorer (SvelteKit) and Open Prices (Vue) fixes: links, forms, the proof assistant, product comparison, CI. FAQ and content pages for the website.",
    },
    {
        "name": "Zulip",
        "repos": ["zulip/zulip"],
        "focus": "Cache flushing when email visibility changes, status emoji rendering.",
    },
    {
        "name": "Rocket.Chat",
        "repos": ["RocketChat/Rocket.Chat"],
        "focus": "UI fixes for the home page and the emoji picker.",
    },
    {
        "name": "Doodle (Creative Scala)",
        "repos": ["creativescala/doodle"],
        "focus": "`renderToTag` for the Scala.js SVG backend.",
    },
    {
        "name": "Team projects",
        "owner": TEAM_OWNER,
        "focus": "[BriefReady](https://github.com/arshilkxwork/briefready-codewarriors), [DualDrive](https://github.com/arshilkxwork/dualdrive) and [DecisionTrail](https://github.com/arshilkxwork/Hacktober-Fest), built with teammates.",
    },
]


def api(url, body=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers)) as resp:
        return json.load(resp)


def search(query):
    items, page = [], 1
    while True:
        params = {"q": query, "sort": "created", "order": "desc", "per_page": 100, "page": page}
        data = api("https://api.github.com/search/issues?" + urllib.parse.urlencode(params))
        items += data["items"]
        if not data["items"] or len(items) >= data["total_count"]:
            return items
        page += 1


def graphql(query):
    # The GraphQL API rejects anonymous calls, so local runs without a token skip these stats.
    if not os.environ.get("GITHUB_TOKEN"):
        return None
    try:
        return api("https://api.github.com/graphql", {"query": query}).get("data")
    except urllib.error.URLError as err:
        print(f"GraphQL stats skipped: {err}")
        return None


def changed_files(pr):
    files, page = [], 1
    while True:
        batch = api(f"{pr['pull_request']['url']}/files?per_page=100&page={page}")
        files += [(f["filename"], f["changes"]) for f in batch]
        if len(batch) < 100:
            return files
        page += 1


def repo_of(pr):
    return "/".join(pr["repository_url"].split("/")[-2:])


def belongs(pr, project):
    repo = repo_of(pr)
    return repo in project.get("repos", []) or repo.split("/")[0] == project.get("owner")


def clean_title(title, limit=72):
    # Drop project-specific tags such as "[p2]" so titles read cleanly in a table.
    title = re.sub(r"^\[[^\]]+\]\s*", "", title)
    title = re.sub(r"\s*\[[^\]]+\]$", "", title).replace("|", "\\|")
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


def pr_link(pr):
    return f'<a href="{pr["html_url"]}">#{pr["number"]}</a>'


def pulls_url(project):
    scope = [f"user:{project['owner']}"] if "owner" in project else [f"repo:{r}" for r in project["repos"]]
    query = f"is:pr author:{USER} " + " ".join(scope)
    return "https://github.com/pulls?q=" + urllib.parse.quote_plus(query)


def projects_table(merged, opened):
    rows = ["| Project | PRs | Focus |", "| --- | --- | --- |"]
    for p in PROJECTS:
        m = [pr for pr in merged if belongs(pr, p)]
        o = [pr for pr in opened if belongs(pr, p)]
        if not m and not o:
            continue
        if m:
            latest = max(m, key=lambda pr: pr["pull_request"]["merged_at"])
            note = f"Latest: {pr_link(latest)} — {clean_title(latest['title'])}"
        else:
            note = f"Open: {pr_link(o[0])} — {clean_title(o[0]['title'])}"
        counts = f"{len(m)} merged · {len(o)} open"
        rows.append(f"| [{p['name']}]({pulls_url(p)}) | {counts} | {p['focus']}<br><sub>{note}</sub> |")
    for repo in sorted({repo_of(pr) for pr in merged if not any(belongs(pr, p) for p in PROJECTS)}):
        print(f"No table row for {repo}, add it to PROJECTS")
    return "\n".join(rows)


def open_list(opened):
    if not opened:
        return "_None right now._"
    return "\n".join(
        f"- [{repo_of(pr)}#{pr['number']}]({pr['html_url']}) — {clean_title(pr['title'], 90)}" for pr in opened
    )


def write_if_changed(path, text):
    if not path.exists() or path.read_text() != text:
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        print(f"{path.name} updated")


def render_cards(merged, opened, team):
    rows = [
        ("Upstream PRs merged", len(merged) - team),
        ("Team project PRs merged", team),
        ("PRs open", len(opened)),
        ("Projects contributed to", len({repo_of(pr) for pr in merged + opened})),
    ]
    data = graphql(
        f'{{ user(login: "{USER}") {{ contributionsCollection {{ contributionCalendar {{ totalContributions }} }} }}'
        f' search(query: "answered-by:{USER}", type: DISCUSSION) {{ discussionCount }} }}'
    )
    if data:
        rows.append(("Accepted discussion answers", data["search"]["discussionCount"]))
        rows.append(("Contributions in the last year",
                     data["user"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]))
    write_if_changed(ASSETS / "stats.svg", cards.stats_card(rows))

    files = [f for pr in merged + opened for f in changed_files(pr)]
    write_if_changed(ASSETS / "languages.svg", cards.languages_card(*cards.language_totals(files)))


def main():
    elsewhere = f"is:pr author:{USER} -user:{USER}"
    merged = search(f"{elsewhere} is:merged")
    opened = search(f"{elsewhere} is:open")
    team = sum(repo_of(pr).split("/")[0] == TEAM_OWNER for pr in merged)
    render_cards(merged, opened, team)

    body = (
        TEMPLATE.read_text()
        .replace("{{MERGED_TOTAL}}", str(len(merged)))
        .replace("{{MERGED_UPSTREAM}}", str(len(merged) - team))
        .replace("{{MERGED_TEAM}}", str(team))
        .replace("{{PROJECTS_TABLE}}", projects_table(merged, opened))
        .replace("{{OPEN_PRS}}", open_list(opened))
    )

    # Leave the file alone when only the timestamp would change.
    if README.exists():
        old = UPDATED_RE.sub("", README.read_text())
        if old == UPDATED_RE.sub("", HEADER + body.replace("{{UPDATED}}", "")):
            print("README unchanged")
            return

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    README.write_text(HEADER + body.replace("{{UPDATED}}", stamp))
    print("README updated")


if __name__ == "__main__":
    main()
