#!/usr/bin/env python3
"""Git Graveyard — find abandoned branches, dead code, and forgotten work in git repos."""
import subprocess, json, os, sys, datetime, shutil, re, time, hashlib, threading, shlex
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

SANDBOX = None

def git(cmd, cwd=None, timeout=30):
    cwd = cwd or SANDBOX
    if SANDBOX and not str(Path(cwd).resolve()).startswith(str(Path(SANDBOX).resolve())):
        raise PermissionError(f"Access denied: {cwd} is outside sandbox {SANDBOX}")
    safe_cmd = shlex.split(cmd)
    try:
        return subprocess.check_output(
            ['git'] + safe_cmd,
            cwd=cwd, text=True, stderr=subprocess.DEVNULL, timeout=timeout
        ).strip()
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"git command timed out: {safe_cmd[:60]}")
    except subprocess.CalledProcessError:
        return ''

def get_repo_root(path):
    return git("rev-parse --show-toplevel", cwd=path)

def get_branches(path):
    branches = []
    for line in git("branch -a --sort=-committerdate", cwd=path).split('\n'):
        line = line.strip().replace('* ', '')
        if not line or line.startswith('remotes/origin/HEAD'): continue
        branches.append(line)
    return branches

def parse_git_output(output):
    entries = []
    for line in output.split('\n'):
        if not line: continue
        parts = [p.strip() for p in line.split('|')]
        entries.append(parts)
    return entries

def analyze_branch(path, branch):
    info = {'name': branch, 'is_remote': 'remotes/' in branch, 'commits': [], 'status': 'alive',
            'size_kb': 0, 'file_count': 0, 'total_commits': 0}
    ref = branch.replace('remotes/origin/', 'origin/') if info['is_remote'] else branch
    try:
        last_commit = git(f"log {ref} -1 --format='%ct|%s|%an'", cwd=path)
        if not last_commit: return None
        ts, subject, author = last_commit.split('|', 2)
        info['last_commit_ts'] = int(ts)
        info['last_commit_date'] = datetime.datetime.fromtimestamp(int(ts)).strftime('%Y-%m-%d %H:%M')
        info['last_commit_subject'] = subject
        info['author'] = author
    except:
        return None

    base = git(f"merge-base {ref} main 2>/dev/null || git merge-base {ref} master 2>/dev/null || echo ''", cwd=path)
    info['base'] = base

    ahead_str = git(f"rev-list --count {ref} ^main 2>/dev/null || git rev-list --count {ref} ^master 2>/dev/null || echo 0", cwd=path)
    info['ahead'] = int(ahead_str) if ahead_str else 0
    behind_str = git(f"rev-list --count main ^{ref} 2>/dev/null || git rev-list --count master ^{ref} 2>/dev/null || echo 0", cwd=path)
    info['behind'] = int(behind_str) if behind_str else 0

    info['total_commits'] = info['ahead']

    if base:
        diff_out = git(f"diff --stat {base}...{ref} 2>/dev/null", cwd=path)
        if diff_out:
            for line in diff_out.split('\n'):
                m = re.search(r'(\d+) insertions?', line)
                if m: info['size_kb'] += int(m.group(1))
                m = re.search(r'(\d+) deletions?', line)
                if m: info['size_kb'] += int(m.group(1))
                m = re.search(r'(\d+) file', line)
                if m: info['file_count'] += int(m.group(1))

    now = datetime.datetime.now()
    last = datetime.datetime.fromtimestamp(info['last_commit_ts'])
    info['days_stale'] = (now - last).days

    if info['ahead'] == 0 and info['behind'] > 0:
        info['status'] = 'merged'
    elif info['days_stale'] > 90:
        info['status'] = 'abandoned'
    elif info['days_stale'] > 30:
        info['status'] = 'stale'
    else:
        info['status'] = 'active'

    if info['status'] in ('abandoned', 'stale', 'merged'):
        for line in git(f"log {ref} --oneline --format='%h|%ct|%s' -20", cwd=path).split('\n'):
            parts = line.split('|', 2)
            if len(parts) == 3:
                info['commits'].append({'hash': parts[0], 'ts': int(parts[1]), 'subject': parts[2]})
    return info

def get_stashes(path):
    stashes = []
    for line in git("stash list --format='%gd|%ct|%s'", cwd=path).split('\n'):
        parts = line.split('|', 2)
        if len(parts) == 3:
            stashes.append({'ref': parts[0], 'ts': int(parts[1]), 'subject': parts[2]})
    return stashes

def get_reverts(path):
    reverts = []
    for line in git("log --all --grep='revert' --format='%h|%ct|%s|%an'", cwd=path).split('\n'):
        parts = line.split('|', 3)
        if len(parts) == 4:
            reverts.append({'hash': parts[0], 'ts': int(parts[1]), 'subject': parts[2], 'author': parts[3]})
    return reverts

def _html_escape(s):
    if not isinstance(s, str): s = str(s or '')
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;').replace("'", '&#x27;')

class Graveyard:
    def __init__(self, repo_path, config=None):
        self.repo_path = Path(repo_path).resolve()
        self.repo_name = self.repo_path.name
        self.branches = []
        self.stashes = []
        self.reverts = []
        self.abandoned_files = []
        self.dead_code = []
        self.config = config or {
            'stale_days': 30, 'abandoned_days': 90,
            'dead_code_patterns': ['TODO', 'FIXME', 'HACK', 'XXX'],
            'parallel': True, 'max_workers': 4,
            'commit_frequency': True, 'max_commits_per_branch': 200,
        }

    def analyze(self, progress_callback=None):
        if not (self.repo_path / '.git').exists():
            raise ValueError(f"No git repo at {self.repo_path}")
        total_start = time.time()
        print(f"[*] Analyzing graveyard of {self.repo_name}...")
        print("[*] Scanning branches...")
        all_branches = get_branches(self.repo_path)
        total = len(all_branches)

        if self.config.get('parallel', True) and total > 1:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            with ThreadPoolExecutor(max_workers=self.config['max_workers']) as pool:
                fut_to_b = {pool.submit(analyze_branch, self.repo_path, b): b for b in all_branches}
                for i, fut in enumerate(as_completed(fut_to_b)):
                    info = fut.result()
                    if info:
                        self.branches.append(info)
                    if progress_callback:
                        progress_callback(i + 1, total)
        else:
            for i, b in enumerate(all_branches):
                info = analyze_branch(self.repo_path, b)
                if info:
                    self.branches.append(info)
                if progress_callback:
                    progress_callback(i + 1, total)

        print(f"    Found {len(self.branches)} branches in {time.time() - total_start:.1f}s")
        print("[*] Scanning stashes...")
        self.stashes = get_stashes(self.repo_path)
        print(f"    Found {len(self.stashes)} stashes")
        print("[*] Scanning reverts...")
        self.reverts = get_reverts(self.repo_path)
        print(f"    Found {len(self.reverts)} reverts")
        print("[*] Scanning deleted files...")
        self._find_deleted_files()
        print(f"    Found {len(self.abandoned_files)} deleted files")
        print("[*] Analyzing dead code patterns...")
        self._find_dead_code()
        print(f"    Found {len(self.dead_code)} dead code markers")
        return self

    def _find_deleted_files(self):
        try:
            log = git("log --diff-filter=D --summary --format='%h|%ct'", cwd=self.repo_path)
            current_hash = ''
            current_ts = 0
            for line in log.split('\n'):
                if '|' in line and line.count('|') == 1:
                    parts = line.split('|')
                    current_hash = parts[0]
                    current_ts = int(parts[1])
                elif 'delete mode' in line:
                    fname = line.split('\t')[-1] if '\t' in line else line.split()[-1]
                    self.abandoned_files.append({
                        'file': fname, 'hash': current_hash,
                        'date': datetime.datetime.fromtimestamp(current_ts).strftime('%Y-%m-%d %H:%M') if current_ts else 'unknown'
                    })
        except Exception:
            pass

    def _find_dead_code(self):
        patterns = {}
        for p in self.config['dead_code_patterns']:
            patterns[p] = re.compile(re.escape(p), re.IGNORECASE)
        try:
            for line in git("ls-files", cwd=self.repo_path).split('\n'):
                if not line: continue
                full = os.path.join(str(self.repo_path), line)
                if not os.path.isfile(full): continue
                try:
                    with open(full, 'r', errors='ignore') as f:
                        for i, content in enumerate(f, 1):
                            for kind, pattern in patterns.items():
                                if pattern.search(content):
                                    self.dead_code.append({'file': line, 'line': i, 'kind': kind, 'content': content.strip()[:80]})
                except (IOError, OSError):
                    pass
        except Exception:
            pass

    def to_json(self, path=None):
        data = self._grave_data()
        json_str = json.dumps(data, indent=2, default=str)
        if path:
            Path(path).write_text(json_str)
        return json_str

    def _grave_data(self):
        return {
            'repo': self.repo_name,
            'path': str(self.repo_path),
            'generated': datetime.datetime.now().isoformat(),
            'summary': {
                'total_branches': len(self.branches),
                'active_branches': sum(1 for b in self.branches if b.get('status') == 'active'),
                'stale_branches': sum(1 for b in self.branches if b.get('status') == 'stale'),
                'abandoned_branches': sum(1 for b in self.branches if b.get('status') == 'abandoned'),
                'merged_branches': sum(1 for b in self.branches if b.get('status') == 'merged'),
                'stashes': len(self.stashes),
                'reverts': len(self.reverts),
                'deleted_files': len(self.abandoned_files),
                'dead_code_items': len(self.dead_code),
            },
            'branches': self.branches,
            'stashes': self.stashes,
            'reverts': self.reverts,
            'abandoned_files': self.abandoned_files[:100],
            'dead_code': self.dead_code[:100],
        }

    def to_txt(self):
        d = self._grave_data()
        s = d['summary']
        lines = []
        lines.append("Git Graveyard Report")
        lines.append("=" * 50)
        lines.append(f"Repository: {d['repo']}")
        lines.append(f"Path: {d['path']}")
        lines.append(f"Generated: {d['generated']}")
        lines.append("")
        lines.append(f"Total branches: {s['total_branches']}")
        lines.append(f"Active: {s['active_branches']}")
        lines.append(f"Stale: {s['stale_branches']}")
        lines.append(f"Abandoned: {s['abandoned_branches']}")
        lines.append(f"Merged: {s['merged_branches']}")
        lines.append(f"Stashes: {s['stashes']}")
        lines.append(f"Reverts: {s['reverts']}")
        lines.append(f"Deleted files: {s['deleted_files']}")
        lines.append(f"Dead code markers: {s['dead_code_items']}")
        lines.append("")

        dead = [b for b in d['branches'] if b.get('status') in ('abandoned', 'stale', 'merged')]
        if dead:
            top = sorted(dead, key=lambda x: x.get('days_stale', 0), reverse=True)[:10]
            lines.append(f"Top {len(top)} Dead Branches:")
            for i, b in enumerate(top, 1):
                name = b.get('name', '?')
                ahead = b.get('ahead', 0)
                behind = b.get('behind', 0)
                stale = b.get('days_stale', 0)
                lines.append(f"  {i}. {name} ({ahead} ahead, {behind} behind, {stale} days stale)")

        if d['stashes']:
            lines.append("")
            lines.append(f"Stashes ({len(d['stashes'])}):")
            for s_item in d['stashes'][:10]:
                ts = datetime.datetime.fromtimestamp(s_item['ts']).strftime('%Y-%m-%d') if s_item.get('ts') else '?'
                lines.append(f"  {ts}  {s_item.get('subject', '')[:80]}")

        if d['reverts']:
            lines.append("")
            lines.append(f"Reverts ({len(d['reverts'])}):")
            for r in d['reverts'][:10]:
                ts = datetime.datetime.fromtimestamp(r['ts']).strftime('%Y-%m-%d') if r.get('ts') else '?'
                lines.append(f"  {ts}  {r.get('subject', '')[:80]}")

        if d['abandoned_files']:
            lines.append("")
            lines.append(f"Deleted Files ({len(d['abandoned_files'])}):")
            for f in d['abandoned_files'][:10]:
                lines.append(f"  {f.get('date', '?')}  {f.get('file', '?')}")

        if d['dead_code']:
            lines.append("")
            lines.append(f"Dead Code Markers ({len(d['dead_code'])}):")
            for dc in d['dead_code'][:10]:
                lines.append(f"  {dc.get('file', '?')}:{dc.get('line', '?')}  [{dc.get('kind', '?')}]  {dc.get('content', '')[:60]}")

        return '\n'.join(lines)

    def to_html(self):
        dead_branches = [b for b in self.branches if b.get('status') in ('abandoned', 'stale', 'merged')]
        total_dead = len(dead_branches) + len(self.stashes) + len(self.reverts) + len(self.abandoned_files) + len(self.dead_code)
        peak_hour = None

        html = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Git Graveyard — {self.repo_name}</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">

<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{
    background: #0a0a0f;
    color: #e0e0e0;
    font-family: 'Inter', sans-serif;
    min-height: 100vh;
    overflow-x: hidden;
}}
#three-container {{
    position: fixed; top: 0; left: 0; width: 100%; height: 100%;
    z-index: 0; pointer-events: none;
    background: radial-gradient(ellipse at center, rgba(255,85,85,0.12) 0%, rgba(139,233,253,0.06) 40%, transparent 70%);
    animation: gradientPulse 8s ease-in-out infinite alternate;
}}
@keyframes gradientPulse {{
    0% {{ opacity: 0.5; transform: scale(1); }}
    100% {{ opacity: 1; transform: scale(1.15); }}
}}
.header {{
    position: relative; z-index: 1; text-align: center;
    padding: 60px 24px 40px;
    background: linear-gradient(180deg, rgba(15,15,26,0.9) 0%, rgba(10,10,15,0.4) 100%);
    backdrop-filter: blur(20px); border-bottom: 1px solid rgba(255,85,85,0.15);
}}
.header h1 {{
    font-size: 56px; font-weight: 900;
    background: linear-gradient(135deg, #ff5555, #ff79c6, #8be9fd, #ff5555);
    background-size: 300% 300%;
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    background-clip: text; animation: gradientShift 4s ease infinite;
}}
@keyframes gradientShift {{
    0% {{ background-position: 0% 50%; }}
    50% {{ background-position: 100% 50%; }}
    100% {{ background-position: 0% 50%; }}
}}
.header .subtitle {{
    color: rgba(98,114,164,0.8); font-size: 14px; margin-top: 12px;
}}
.header .stats {{
    display: flex; gap: 24px; justify-content: center; margin-top: 28px; flex-wrap: wrap;
}}
.header .stat {{
    text-align: center; background: rgba(255,255,255,0.03);
    backdrop-filter: blur(12px); border: 1px solid rgba(255,255,255,0.06);
    border-radius: 16px; padding: 16px 24px; min-width: 120px;
    transition: transform 0.3s ease, box-shadow 0.3s ease;
}}
.header .stat:hover {{
    transform: translateY(-4px); box-shadow: 0 8px 32px rgba(255,85,85,0.08);
}}
.header .stat .num {{
    font-size: 34px; font-weight: 800; color: #ff5555; display: block;
    text-shadow: 0 0 20px rgba(255,85,85,0.3), 0 0 40px rgba(255,85,85,0.1);
}}
.header .stat .label {{
    font-size: 10px; color: rgba(98,114,164,0.7); text-transform: uppercase;
    letter-spacing: 1.5px; margin-top: 4px; display: block;
}}
.container {{ position: relative; z-index: 1; max-width: 960px; margin: 0 auto; padding: 32px 24px; }}
.section {{ margin-bottom: 40px; }}
.section h2 {{
    font-size: 20px; font-weight: 700; color: #f8f8f2;
    margin-bottom: 20px; padding-bottom: 12px;
    border-bottom: 1px solid rgba(255,255,255,0.06);
}}
.section h2 .count {{ color: rgba(98,114,164,0.6); font-weight: 400; font-size: 16px; }}
.card {{
    background: rgba(255,255,255,0.03); backdrop-filter: blur(16px);
    border: 1px solid rgba(255,255,255,0.06); border-radius: 12px;
    padding: 18px 20px; margin-bottom: 10px; transition: all 0.3s ease; position: relative; overflow: hidden;
}}
.card::before {{
    content: ''; position: absolute; top: 0; left: 0; right: 0; bottom: 0;
    background: linear-gradient(135deg, rgba(255,85,85,0.02), transparent 50%);
    pointer-events: none;
}}
.card:hover {{ border-color: rgba(255,85,85,0.15); transform: translateY(-2px); box-shadow: 0 8px 32px rgba(0,0,0,0.3); }}
.card .title {{ font-weight: 600; color: #f8f8f2; margin-bottom: 6px; font-size: 15px; }}
.card .title .hash {{ color: rgba(98,114,164,0.7); font-family: monospace; font-size: 12px; font-weight: 400; }}
.card .meta {{ font-size: 12px; color: rgba(98,114,164,0.7); display: flex; gap: 14px; flex-wrap: wrap; align-items: center; }}
.card .meta .tag {{ display: inline-block; padding: 3px 10px; border-radius: 6px; font-size: 10px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; border: 1px solid rgba(255,255,255,0.08); }}
.tag-abandoned {{ background: rgba(255,85,85,0.1); color: #ff5555; border-color: rgba(255,85,85,0.2) !important; }}
.tag-stale {{ background: rgba(255,184,108,0.1); color: #ffb86c; border-color: rgba(255,184,108,0.2) !important; }}
.tag-merged {{ background: rgba(98,114,164,0.1); color: #6272a4; border-color: rgba(98,114,164,0.2) !important; }}
.tag-active {{ background: rgba(80,250,123,0.1); color: #50fa7b; border-color: rgba(80,250,123,0.2) !important; }}
.tag-stash {{ background: rgba(139,233,253,0.1); color: #8be9fd; border-color: rgba(139,233,253,0.2) !important; }}
.tag-revert {{ background: rgba(255,121,198,0.1); color: #ff79c6; border-color: rgba(255,121,198,0.2) !important; }}
.commits {{ margin-top: 10px; padding-left: 16px; border-left: 2px solid rgba(255,255,255,0.06); }}
.commits .commit {{ font-size: 11px; color: rgba(98,114,164,0.6); margin-bottom: 3px; font-family: monospace; }}
.empty {{ text-align: center; padding: 40px; color: rgba(68,71,90,0.6); font-size: 14px; background: rgba(255,255,255,0.02); backdrop-filter: blur(8px); border-radius: 12px; border: 1px solid rgba(255,255,255,0.04); }}
.empty .big {{ font-size: 48px; display: block; margin-bottom: 8px; }}
.freq-bar {{ display: flex; gap: 2px; height: 24px; align-items: flex-end; margin-top: 6px; }}
.freq-bar .bar {{ width: 100%; background: rgba(255,85,85,0.15); border-radius: 2px; transition: background 0.3s; min-height: 2px; }}
.freq-bar .bar:hover {{ background: rgba(255,85,85,0.4); }}
@keyframes fadeInUp {{
    from {{ opacity: 0; transform: translateY(24px); }}
    to {{ opacity: 1; transform: translateY(0); }}
}}
.header {{
    animation: fadeInUp 0.8s ease forwards;
}}
.header .stat {{
    opacity: 0;
    animation: fadeInUp 0.6s ease forwards;
}}
.header .stat:nth-child(1) {{ animation-delay: 0.2s; }}
.header .stat:nth-child(2) {{ animation-delay: 0.3s; }}
.header .stat:nth-child(3) {{ animation-delay: 0.4s; }}
.header .stat:nth-child(4) {{ animation-delay: 0.5s; }}
.header .stat:nth-child(5) {{ animation-delay: 0.6s; }}
.card {{
    opacity: 0;
    animation: fadeInUp 0.5s ease forwards;
}}
</style>
</head>
<body>
<div id="three-container"></div>

<div class="header">
    <h1>💀 Git <span>Graveyard</span></h1>
    <p class="subtitle">{self.repo_name} — {total_dead} buried items</p>
    <div class="stats">
        <div class="stat"><span class="num">{len(dead_branches)}</span><span class="label">Dead Branches</span></div>
        <div class="stat"><span class="num">{len(self.stashes)}</span><span class="label">Stashes</span></div>
        <div class="stat"><span class="num">{len(self.reverts)}</span><span class="label">Reverts</span></div>
        <div class="stat"><span class="num">{len(self.abandoned_files)}</span><span class="label">Deleted Files</span></div>
        <div class="stat"><span class="num">{len(self.dead_code)}</span><span class="label">Dead Code</span></div>
    </div>
</div>
<div class="container">
    <div class="section">
        <h2>💀 Dead Branches <span class="count">({len(dead_branches)})</span></h2>
'''
        if not dead_branches:
            html += '<div class="empty"><span class="big">🌿</span>No dead branches. Clean repo!</div>'
        for b in dead_branches:
            freq_html = ''
            freq = b.get('frequency')
            if freq and freq.get('hourly'):
                mx = max(freq['hourly']) or 1
                bars = ''.join(f'<div class="bar" style="height:{max(2, h/mx*20)}px;" title="{h}: {freq["hourly"][h]} commits"></div>' for h in range(24))
                freq_html = f'<div class="freq-bar">{bars}</div><div style="font-size:10px;color:#6272a4;margin-top:2px;">~{freq["avg_per_week"]}/wk, peak hour {peak_hour}:00</div>'
            name_esc = _html_escape(b.get('name', ''))
            author_esc = _html_escape(b.get('author', ''))
            status_val = _html_escape(b.get('status', 'alive'))
            html += f'''
        <div class="card">
            <div class="title">{name_esc} <span class="hash">({b.get('ahead',0)} ahead, {b.get('behind',0)} behind)</span></div>
            <div class="meta">
                <span class="tag tag-{status_val}">{status_val}</span>
                <span>{_html_escape(b.get('last_commit_date',''))}</span>
                <span>{b.get('days_stale',0)} days stale</span>
                <span>{author_esc}</span>
            </div>
            {freq_html}
'''
            if b.get('commits'):
                html += '            <div class="commits">\n'
                for c in b['commits'][:10]:
                    d = datetime.datetime.fromtimestamp(c['ts']).strftime('%m-%d %H:%M') if c.get('ts') else ''
                    html += f'                <div class="commit"><span class="hash">{c["hash"]}</span> {d} — {_html_escape(c.get("subject","")[:60])}</div>\n'
                if len(b['commits']) > 10:
                    html += f'                <div class="commit">... and {len(b["commits"]) - 10} more</div>\n'
                html += '            </div>\n'
            html += '        </div>\n'

        html += '''
    </div>
    <div class="section">
        <h2>📦 Stashes <span class="count">(''' + str(len(self.stashes)) + ''')</span></h2>
'''
        if not self.stashes:
            html += '<div class="empty"><span class="big">🗑️</span>No stashes</div>'
        for s in self.stashes:
            d = datetime.datetime.fromtimestamp(s['ts']).strftime('%Y-%m-%d %H:%M') if s.get('ts') else 'unknown'
            html += f'''
        <div class="card">
            <div class="title">{_html_escape(s.get('subject','')[:80])}</div>
            <div class="meta">
                <span class="tag tag-stash">stash</span>
                <span>{_html_escape(s.get('ref',''))}</span>
                <span>{d}</span>
            </div>
        </div>
'''
        html += '''
    </div>
    <div class="section">
        <h2>↩️ Reverts <span class="count">(''' + str(len(self.reverts)) + ''')</span></h2>
'''
        if not self.reverts:
            html += '<div class="empty"><span class="big">✅</span>No reverts</div>'
        for r in self.reverts:
            d = datetime.datetime.fromtimestamp(r['ts']).strftime('%Y-%m-%d %H:%M') if r.get('ts') else 'unknown'
            html += f'''
        <div class="card">
            <div class="title">{_html_escape(r.get('subject','')[:80])}</div>
            <div class="meta">
                <span class="tag tag-revert">revert</span>
                <span class="hash">{_html_escape(r.get('hash',''))}</span>
                <span>{d}</span>
                <span>{_html_escape(r.get('author',''))}</span>
            </div>
        </div>
'''
        html += '''
    </div>
    <div class="section">
        <h2>🗑️ Deleted Files <span class="count">(''' + str(len(self.abandoned_files)) + ''')</span></h2>
'''
        if not self.abandoned_files:
            html += '<div class="empty"><span class="big">📁</span>No deleted files</div>'
        for f in self.abandoned_files[:30]:
            html += f'''
        <div class="card">
            <div class="title">{_html_escape(f.get('file',''))}</div>
            <div class="meta">
                <span>{f.get('date','')}</span>
                <span class="hash">{_html_escape(f.get('hash',''))}</span>
            </div>
        </div>
'''
        if len(self.abandoned_files) > 30:
            html += f'<p style="color:#44475a;font-size:12px;text-align:center;">... and {len(self.abandoned_files) - 30} more</p>'
        html += f'''
    </div>
    <div class="section">
        <h2>🧟 Dead Code Markers <span class="count">({len(self.dead_code)})</span></h2>
'''
        if not self.dead_code:
            html += '<div class="empty"><span class="big">🧹</span>Clean code!</div>'
        for d in self.dead_code[:30]:
            html += f'''
        <div class="card">
            <div class="title">{_html_escape(str(d.get('file','')))}:{_html_escape(str(d.get('line','')))}</div>
            <div class="meta">
                <span class="tag tag-{_html_escape(d.get('kind','todo').lower())}">{_html_escape(d.get('kind',''))}</span>
                <span>{_html_escape(d.get('content','')[:60])}</span>
            </div>
        </div>
'''
        if len(self.dead_code) > 30:
            html += f'<p style="color:#44475a;font-size:12px;text-align:center;">... and {len(self.dead_code) - 30} more</p>'
        html += '''
    </div>
</div>

</body>
</html>'''
        return html

    def save(self, output="graveyard.html"):
        html = self.to_html()
        with open(output, 'w') as f:
            f.write(html)
        print(f"[✓] Graveyard report saved to {output}")
        return output

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Git Graveyard — find abandoned code in your repos')
    parser.add_argument('path', nargs='?', default='.', help='Path to git repository')
    parser.add_argument('-o', '--output', default='graveyard.html', help='Output HTML file')
    parser.add_argument('-j', '--json', help='Output JSON report path')
    parser.add_argument('--format', choices=['json', 'txt', 'html'], default='html', help='Output format (default: html)')
    parser.add_argument('--stale-days', type=int, default=30, help='Days before branch is stale')
    parser.add_argument('--abandoned-days', type=int, default=90, help='Days before branch is abandoned')
    parser.add_argument('--no-parallel', action='store_true', help='Disable parallel analysis')
    parser.add_argument('--sandbox', help='Restrict git commands to this directory')
    args = parser.parse_args()
    SANDBOX = os.path.abspath(args.sandbox) if args.sandbox else None
    config = {
        'stale_days': args.stale_days,
        'abandoned_days': args.abandoned_days,
        'parallel': not args.no_parallel,
        'max_workers': 4,
        'dead_code_patterns': ['TODO', 'FIXME', 'HACK', 'XXX'],
        'commit_frequency': True,
        'max_commits_per_branch': 200,
    }
    try:
        graveyard = Graveyard(args.path, config=config).analyze()
        if args.format == 'html':
            graveyard.save(args.output)
        elif args.format == 'json':
            print(graveyard.to_json())
        elif args.format == 'txt':
            print(graveyard.to_txt())
        if args.json:
            graveyard.to_json(args.json)
            print(f"[✓] JSON report saved to {args.json}")
    except ValueError as e:
        print(f"[!] Error: {e}", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError:
        print("[!] Not a git repository or git not installed", file=sys.stderr)
        sys.exit(1)
