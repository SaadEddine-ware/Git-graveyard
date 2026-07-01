"""Report generators: JSON, HTML, and plain text."""

from __future__ import annotations

import datetime
import json
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from git_graveyard.analyzer import Graveyard

logger = logging.getLogger("git_graveyard")


def _html_escape(s: object) -> str:
    """Escape HTML special characters."""
    if not isinstance(s, str):
        s = str(s or "")
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#x27;")
    )


def report_json(graveyard: Graveyard) -> str:
    """Generate a JSON report."""
    data = {
        "repo": graveyard.repo_name,
        "path": str(graveyard.repo_path),
        "generated": datetime.datetime.now().isoformat(),
        "summary": graveyard.summary(),
        "branches": graveyard.branches,
        "stashes": graveyard.stashes,
        "reverts": graveyard.reverts,
        "abandoned_files": graveyard.abandoned_files[:100],
        "dead_code": graveyard.dead_code[:100],
    }
    return json.dumps(data, indent=2, default=str)


def report_txt(graveyard: Graveyard) -> str:
    """Generate a plain text report."""
    s = graveyard.summary()
    lines = [
        "Git Graveyard Report",
        "=" * 50,
        f"Repository: {graveyard.repo_name}",
        f"Path: {graveyard.repo_path}",
        f"Generated: {datetime.datetime.now().isoformat()}",
        "",
        f"Total branches: {s['total_branches']}",
        f"Active: {s['active_branches']}",
        f"Stale: {s['stale_branches']}",
        f"Abandoned: {s['abandoned_branches']}",
        f"Merged: {s['merged_branches']}",
        f"Stashes: {s['stashes']}",
        f"Reverts: {s['reverts']}",
        f"Dead code markers: {s['dead_code_items']}",
        "",
    ]

    dead = graveyard.dead_branches()
    if dead:
        top = sorted(dead, key=lambda x: x.get("days_stale", 0), reverse=True)[:10]
        lines.append(f"Top {len(top)} Dead Branches:")
        for i, b in enumerate(top, 1):
            name = b.get("name", "?")
            ahead = b.get("ahead", 0)
            behind = b.get("behind", 0)
            stale = b.get("days_stale", 0)
            lines.append(f"  {i}. {name} ({ahead} ahead, {behind} behind, {stale} days stale)")

    if graveyard.stashes:
        lines.extend(["", f"Stashes ({len(graveyard.stashes)}):"])
        for item in graveyard.stashes[:10]:
            ts = datetime.datetime.fromtimestamp(item["ts"]).strftime("%Y-%m-%d") if item.get("ts") else "?"
            lines.append(f"  {ts}  {item.get('subject', '')[:80]}")

    if graveyard.reverts:
        lines.extend(["", f"Reverts ({len(graveyard.reverts)}):"])
        for r in graveyard.reverts[:10]:
            ts = datetime.datetime.fromtimestamp(r["ts"]).strftime("%Y-%m-%d") if r.get("ts") else "?"
            lines.append(f"  {ts}  {r.get('subject', '')[:80]}")

    if graveyard.dead_code:
        lines.extend(["", f"Dead Code Markers ({len(graveyard.dead_code)}):"])
        for dc in graveyard.dead_code[:10]:
            lines.append(f"  {dc.get('file', '?')}:{dc.get('line', '?')}  [{dc.get('kind', '?')}]  {dc.get('content', '')[:60]}")

    return "\n".join(lines)


def report_html(graveyard: Graveyard) -> str:
    """Generate an HTML report with proper escaping."""
    dead = graveyard.dead_branches()
    total_dead = len(dead) + len(graveyard.stashes) + len(graveyard.reverts) + len(graveyard.abandoned_files) + len(graveyard.dead_code)

    # Build sections
    branches_html = _build_branches_html(dead)
    stashes_html = _build_list_html(graveyard.stashes, "stash", "Stashes")
    reverts_html = _build_list_html(graveyard.reverts, "revert", "Reverts")
    files_html = _build_files_html(graveyard.abandoned_files)
    dead_code_html = _build_dead_code_html(graveyard.dead_code)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Git Graveyard — {_html_escape(graveyard.repo_name)}</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{background:#0a0a0f;color:#e0e0e0;font-family:system-ui,sans-serif;min-height:100vh}}
.header{{text-align:center;padding:60px 24px 40px;background:linear-gradient(180deg,rgba(15,15,26,0.9),rgba(10,10,15,0.4));border-bottom:1px solid rgba(255,85,85,0.15)}}
.header h1{{font-size:48px;font-weight:900;background:linear-gradient(135deg,#ff5555,#ff79c6,#8be9fd,#ff5555);background-size:300% 300%;-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;animation:gs 4s ease infinite}}
@keyframes gs{{0%{{background-position:0% 50%}}50%{{background-position:100% 50%}}100%{{background-position:0% 50%}}}}
.header .subtitle{{color:rgba(98,114,164,0.8);font-size:14px;margin-top:12px}}
.stats{{display:flex;gap:24px;justify-content:center;margin-top:28px;flex-wrap:wrap}}
.stat{{text-align:center;background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.06);border-radius:16px;padding:16px 24px;min-width:120px}}
.stat .num{{font-size:34px;font-weight:800;color:#ff5555;display:block}}
.stat .label{{font-size:10px;color:rgba(98,114,164,0.7);text-transform:uppercase;letter-spacing:1.5px;margin-top:4px;display:block}}
.container{{max-width:960px;margin:0 auto;padding:32px 24px}}
.section{{margin-bottom:40px}}
.section h2{{font-size:20px;font-weight:700;color:#f8f8f2;margin-bottom:20px;padding-bottom:12px;border-bottom:1px solid rgba(255,255,255,0.06)}}
.section h2 .count{{color:rgba(98,114,164,0.6);font-weight:400;font-size:16px}}
.card{{background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.06);border-radius:12px;padding:18px 20px;margin-bottom:10px;transition:all 0.3s ease}}
.card:hover{{border-color:rgba(255,85,85,0.15);transform:translateY(-2px)}}
.card .title{{font-weight:600;color:#f8f8f2;margin-bottom:6px;font-size:15px}}
.card .title .hash{{color:rgba(98,114,164,0.7);font-family:monospace;font-size:12px}}
.card .meta{{font-size:12px;color:rgba(98,114,164,0.7);display:flex;gap:14px;flex-wrap:wrap;align-items:center}}
.tag{{display:inline-block;padding:3px 10px;border-radius:6px;font-size:10px;font-weight:600;text-transform:uppercase;border:1px solid rgba(255,255,255,0.08)}}
.tag-abandoned{{background:rgba(255,85,85,0.1);color:#ff5555}}
.tag-stale{{background:rgba(255,184,108,0.1);color:#ffb86c}}
.tag-merged{{background:rgba(98,114,164,0.1);color:#6272a4}}
.tag-active{{background:rgba(80,250,123,0.1);color:#50fa7b}}
.tag-stash{{background:rgba(139,233,253,0.1);color:#8be9fd}}
.tag-revert{{background:rgba(255,121,198,0.1);color:#ff79c6}}
.commits{{margin-top:10px;padding-left:16px;border-left:2px solid rgba(255,255,255,0.06)}}
.commits .commit{{font-size:11px;color:rgba(98,114,164,0.6);margin-bottom:3px;font-family:monospace}}
.empty{{text-align:center;padding:40px;color:rgba(68,71,90,0.6);font-size:14px;background:rgba(255,255,255,0.02);border-radius:12px;border:1px solid rgba(255,255,255,0.04)}}
</style>
</head>
<body>
<div class="header">
    <h1>Git Graveyard</h1>
    <p class="subtitle">{_html_escape(graveyard.repo_name)} — {total_dead} buried items</p>
    <div class="stats">
        <div class="stat"><span class="num">{len(dead)}</span><span class="label">Dead Branches</span></div>
        <div class="stat"><span class="num">{len(graveyard.stashes)}</span><span class="label">Stashes</span></div>
        <div class="stat"><span class="num">{len(graveyard.reverts)}</span><span class="label">Reverts</span></div>
        <div class="stat"><span class="num">{len(graveyard.abandoned_files)}</span><span class="label">Deleted Files</span></div>
        <div class="stat"><span class="num">{len(graveyard.dead_code)}</span><span class="label">Dead Code</span></div>
    </div>
</div>
<div class="container">
{branches_html}
{stashes_html}
{reverts_html}
{files_html}
{dead_code_html}
</div>
</body>
</html>"""


def _build_branches_html(branches: list[dict]) -> str:
    html = '<div class="section"><h2>Dead Branches <span class="count">({})</span></h2>\n'.format(len(branches))
    if not branches:
        html += '<div class="empty">No dead branches. Clean repo!</div>'
        return html + "</div>"
    for b in branches:
        name_esc = _html_escape(b.get("name", ""))
        author_esc = _html_escape(b.get("author", ""))
        status = _html_escape(b.get("status", "alive"))
        commits_html = ""
        if b.get("commits"):
            commits_html = '<div class="commits">'
            for c in b["commits"][:10]:
                d = datetime.datetime.fromtimestamp(c["ts"]).strftime("%m-%d %H:%M") if c.get("ts") else ""
                commits_html += f'<div class="commit"><span class="hash">{c["hash"]}</span> {d} — {_html_escape(c.get("subject", "")[:60])}</div>'
            commits_html += "</div>"
        html += f'''<div class="card">
<div class="title">{name_esc} <span class="hash">({b.get("ahead", 0)} ahead, {b.get("behind", 0)} behind)</span></div>
<div class="meta">
<span class="tag tag-{status}">{status}</span>
<span>{_html_escape(b.get("last_commit_date", ""))}</span>
<span>{b.get("days_stale", 0)} days stale</span>
<span>{author_esc}</span>
</div>{commits_html}
</div>\n'''
    return html + "</div>"


def _build_list_html(items: list[dict], tag: str, title: str) -> str:
    html = f'<div class="section"><h2>{title} <span class="count">({len(items)})</span></h2>\n'
    if not items:
        html += f'<div class="empty">No {title.lower()}</div>'
        return html + "</div>"
    for item in items:
        d = datetime.datetime.fromtimestamp(item["ts"]).strftime("%Y-%m-%d %H:%M") if item.get("ts") else "unknown"
        html += f'''<div class="card">
<div class="title">{_html_escape(item.get("subject", "")[:80])}</div>
<div class="meta">
<span class="tag tag-{tag}">{tag}</span>
<span>{_html_escape(item.get("ref", item.get("hash", "")))}</span>
<span>{d}</span>
</div>
</div>\n'''
    return html + "</div>"


def _build_files_html(files: list[dict]) -> str:
    html = f'<div class="section"><h2>Deleted Files <span class="count">({len(files)})</span></h2>\n'
    if not files:
        html += '<div class="empty">No deleted files</div>'
        return html + "</div>"
    for f in files[:30]:
        html += f'''<div class="card">
<div class="title">{_html_escape(f.get("file", ""))}</div>
<div class="meta">
<span>{f.get("date", "")}</span>
<span class="hash">{_html_escape(f.get("hash", ""))}</span>
</div>
</div>\n'''
    if len(files) > 30:
        html += f'<p style="color:#44475a;font-size:12px;text-align:center;">... and {len(files) - 30} more</p>'
    return html + "</div>"


def _build_dead_code_html(dead_code: list[dict]) -> str:
    html = f'<div class="section"><h2>Dead Code Markers <span class="count">({len(dead_code)})</span></h2>\n'
    if not dead_code:
        html += '<div class="empty">Clean code!</div>'
        return html + "</div>"
    for dc in dead_code[:30]:
        kind = _html_escape(dc.get("kind", "todo").lower())
        html += f'''<div class="card">
<div class="title">{_html_escape(dc.get("file", ""))}:{_html_escape(str(dc.get("line", "")))}</div>
<div class="meta">
<span class="tag tag-{kind}">{_html_escape(dc.get("kind", ""))}</span>
<span>{_html_escape(dc.get("content", "")[:60])}</span>
</div>
</div>\n'''
    if len(dead_code) > 30:
        html += f'<p style="color:#44475a;font-size:12px;text-align:center;">... and {len(dead_code) - 30} more</p>'
    return html + "</div>"
