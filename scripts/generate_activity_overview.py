#!/usr/bin/env python3
"""Generate theme-aware SVG charts from GitHub's contribution GraphQL API."""

import json
import math
import os
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalPullRequestReviewContributions
      totalIssueContributions
      totalPullRequestContributions
    }
  }
}
"""

OUTPUTS = {
    "dark": "assets/activity-overview-dark.svg",
    "light": "assets/activity-overview-light.svg",
}
PALETTES = {
    "dark": {
        "background": "#0d1117", "border": "#30363d", "text": "#c9d1d9",
        "muted": "#8b949e", "grid": "#30363d", "area": "#238636", "line": "#3fb950",
    },
    "light": {
        "background": "#ffffff", "border": "#d0d7de", "text": "#1f2328",
        "muted": "#656d76", "grid": "#d8dee4", "area": "#1a7f37", "line": "#1f883d",
    },
}
WIDTH, HEIGHT = 760, 380
CENTER_X, CENTER_Y, RADIUS = 470, 200, 96


def fetch_activity(login, token, start, end):
    body = json.dumps({
        "query": QUERY,
        "variables": {
            "login": login,
            "from": start.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "to": end.isoformat(timespec="seconds").replace("+00:00", "Z"),
        },
    }).encode()
    request = Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "github-profile-activity-overview",
        },
    )
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        raise RuntimeError(f"GitHub GraphQL returned errors: {result['errors']}")
    user = result.get("data", {}).get("user")
    if user is None:
        raise RuntimeError(f"GitHub user {login!r} was not found")
    stats = user["contributionsCollection"]
    return {
        "Commits": int(stats["totalCommitContributions"]),
        "Code review": int(stats["totalPullRequestReviewContributions"]),
        "Issues": int(stats["totalIssueContributions"]),
        "Pull requests": int(stats["totalPullRequestContributions"]),
    }


def calculate_percentages(activity):
    total = sum(activity.values())
    if total == 0:
        return {name: 0 for name in activity}
    exact = {name: count * 100 / total for name, count in activity.items()}
    rounded = {name: math.floor(value) for name, value in exact.items()}
    remainder = 100 - sum(rounded.values())
    for name in sorted(activity, key=lambda item: exact[item] - rounded[item], reverse=True)[:remainder]:
        rounded[name] += 1
    return rounded


def point(angle, radius):
    radians = math.radians(angle)
    x = CENTER_X + math.cos(radians) * radius
    y = CENTER_Y + math.sin(radians) * radius
    return f"{x:.1f},{y:.1f}"


def text(x, y, value, palette, size=13, anchor="middle", weight="normal"):
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" '
        f'font-family="-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif" '
        f'font-size="{size}" font-weight="{weight}" fill="{palette["text"]}">{value}</text>'
    )


def render_svg(activity, percentages, updated, palette):
    axes = [
        ("Code review", -90),
        ("Issues", 0),
        ("Pull requests", 90),
        ("Commits", 180),
    ]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'role="img" aria-labelledby="title description">',
        '<title id="title">GitHub activity overview</title>',
        (f'<desc id="description">Activity mix over the previous 365 days, updated {updated}: '
         + ", ".join(f"{name} {activity[name]} ({percentages[name]}%)" for name, _ in axes)
         + ".</desc>"),
        f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="8" fill="{palette["background"]}" stroke="{palette["border"]}"/>',
        text(24, 34, "Activity overview", palette, 17, "start", "600"),
        text(24, 57, f"Last 365 days · updated {updated}", palette, 12, "start"),
    ]

    for level in (1 / 3, 2 / 3, 1):
        ring = " ".join(point(angle, RADIUS * level) for _, angle in axes)
        parts.append(f'<polygon points="{ring}" fill="none" stroke="{palette["grid"]}" stroke-width="1"/>')
    for _, angle in axes:
        x2, y2 = point(angle, RADIUS).split(",")
        parts.append(
            f'<line x1="{CENTER_X}" y1="{CENTER_Y}" x2="{x2}" y2="{y2}" '
            f'stroke="{palette["grid"]}" stroke-width="1"/>'
        )

    values = " ".join(point(angle, RADIUS * percentages[name] / 100) for name, angle in axes)
    parts.append(
        f'<polygon points="{values}" fill="{palette["area"]}" fill-opacity="0.45" '
        f'stroke="{palette["line"]}" stroke-width="2"/>'
    )
    for name, angle in axes:
        x, y = point(angle, RADIUS * percentages[name] / 100).split(",")
        parts.append(
            f'<circle cx="{x}" cy="{y}" r="3.5" fill="{palette["background"]}" '
            f'stroke="{palette["line"]}" stroke-width="2"/>'
        )

    labels = [
        (CENTER_X, 78, "middle", "Code review"),
        (CENTER_X + RADIUS + 32, CENTER_Y - 4, "start", "Issues"),
        (CENTER_X, 334, "middle", "Pull requests"),
        (CENTER_X - RADIUS - 32, CENTER_Y - 4, "end", "Commits"),
    ]
    for name, (x, y, anchor, label) in zip((name for name, _ in axes), labels):
        parts.append(text(x, y, f"{percentages[name]}%", palette, 14, anchor, "600"))
        parts.append(text(x, y + 18, label, palette, 12, anchor))
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main():
    token = os.environ.get("GITHUB_TOKEN")
    login = os.environ.get("PROFILE_LOGIN") or os.environ.get("GITHUB_REPOSITORY_OWNER")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to query contribution totals")
    if not login:
        raise RuntimeError("PROFILE_LOGIN or GITHUB_REPOSITORY_OWNER is required")

    now = datetime.now(timezone.utc)
    activity = fetch_activity(login, token, now - timedelta(days=365), now)
    percentages = calculate_percentages(activity)
    for theme, output in OUTPUTS.items():
        os.makedirs(os.path.dirname(output), exist_ok=True)
        with open(output, "w", encoding="utf-8") as svg_file:
            svg_file.write(render_svg(activity, percentages, now.date().isoformat(), PALETTES[theme]))
        print(f"Updated {output} for {login}")


if __name__ == "__main__":
    main()
