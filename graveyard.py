#!/usr/bin/env python3
import subprocess, json, os, sys, datetime, shutil
from pathlib import Path
from collections import defaultdict

def run(cmd, cwd=None):
    return subprocess.check_output(cmd, shell=True, cwd=cwd, text=True, stderr=subprocess.DEVNULL).strip()

def get_repo_root(path):
    return run("git rev-parse --show-toplevel", cwd=path)

def get_branches(path):
    branches = []
    for line in run("git branch -a --sort=-committerdate", cwd=path).split('\n'):
        line = line.strip().replace('* ', '')
        if not line or line.startswith('remotes/origin/HEAD'): continue
        branches.append(line)
    return branches

def analyze_branch(path, branch):
    info = {'name': branch, 'is_remote': 'remotes/' in branch, 'commits': [], 'status': 'alive'}
    ref = branch.replace('remotes/origin/', 'origin/') if info['is_remote'] else branch
    try:
        last_commit = run(f"git log {ref} -1 --format='%ct|%s|%an'", cwd=path)
        ts, subject, author = last_commit.split('|', 2)
        info['last_commit_ts'] = int(ts)
        info['last_commit_date'] = datetime.datetime.fromtimestamp(int(ts)).strftime('%Y-%m-%d %H:%M')
        info['last_commit_subject'] = subject
        info['author'] = author
    except: return None
    try:
        base = run(f"git merge-base {ref} main 2>/dev/null || git merge-base {ref} master 2>/dev/null || echo ''", cwd=path)
        info['base'] = base
    except: info['base'] = ''
    try:
        ahead = run(f"git rev-list --count {ref} ^main 2>/dev/null || git rev-list --count {ref} ^master 2>/dev/null || echo 0", cwd=path)
        info['ahead'] = int(ahead)
    except: info['ahead'] = 0
    try:
        behind = run(f"git rev-list --count main ^{ref} 2>/dev/null || git rev-list --count master ^{ref} 2>/dev/null || echo 0", cwd=path)
        info['behind'] = int(behind)
    except: info['behind'] = 0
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
        try:
            commits = run(f"git log {ref} --oneline --format='%h|%ct|%s' -20", cwd=path).split('\n')
            for c in commits:
                parts = c.split('|', 2)
                if len(parts) == 3:
                    info['commits'].append({'hash': parts[0], 'ts': int(parts[1]), 'subject': parts[2]})
        except: pass
    return info

def get_stashes(path):
    stashes = []
    try:
        for line in run("git stash list --format='%gd|%ct|%s'", cwd=path).split('\n'):
            parts = line.split('|', 2)
            if len(parts) == 3:
                stashes.append({'ref': parts[0], 'ts': int(parts[1]), 'subject': parts[2]})
    except: pass
    return stashes

def get_reverts(path):
    reverts = []
    try:
        for line in run("git log --all --grep='revert' --format='%h|%ct|%s|%an'", cwd=path).split('\n'):
            parts = line.split('|', 3)
            if len(parts) == 4:
                reverts.append({'hash': parts[0], 'ts': int(parts[1]), 'subject': parts[2], 'author': parts[3]})
    except: pass
    return reverts

class Graveyard:
    def __init__(self, repo_path):
        self.repo_path = Path(repo_path).resolve()
        self.repo_name = self.repo_path.name
        self.branches = []
        self.stashes = []
        self.reverts = []
        self.abandoned_files = []
        self.dead_code = []

    def analyze(self):
        os.chdir(self.repo_path)
        if not (self.repo_path / '.git').exists():
            raise ValueError(f"No git repo at {self.repo_path}")
        print(f"[*] Analyzing graveyard of {self.repo_name}...")
        print("[*] Scanning branches...")
        for b in get_branches(self.repo_path):
            info = analyze_branch(self.repo_path, b)
            if info: self.branches.append(info)
        print(f"    Found {len(self.branches)} branches")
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
            log = run("git log --diff-filter=D --summary --format='%h|%ct'", cwd=self.repo_path)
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
        except: pass

    def _find_dead_code(self):
        patterns = {
            'TODO': r'TODO',
            'FIXME': r'FIXME',
            'HACK': r'HACK',
            'commented_out': r'//.*old code|#.*old code|/\*.*old code',
        }
        try:
            for line in run("git ls-files", cwd=self.repo_path).split('\n'):
                if not line: continue
                if not Path(line).exists(): continue
                try:
                    with open(line, 'r', errors='ignore') as f:
                        for i, content in enumerate(f, 1):
                            for kind, pattern in patterns.items():
                                import re
                                if re.search(pattern, content, re.IGNORECASE):
                                    self.dead_code.append({'file': line, 'line': i, 'kind': kind, 'content': content.strip()[:80]})
                except: pass
        except: pass

    def to_html(self):
        dead_branches = [b for b in self.branches if b['status'] in ('abandoned', 'stale', 'merged')]
        active_branches = [b for b in self.branches if b['status'] == 'active']
        total_dead = len(dead_branches) + len(self.stashes) + len(self.reverts) + len(self.abandoned_files) + len(self.dead_code)

        html = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Git Graveyard — {self.repo_name}</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js"></script>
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
    position: fixed;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    z-index: 0;
    pointer-events: none;
}}
.header {{
    position: relative;
    z-index: 1;
    text-align: center;
    padding: 60px 24px 40px;
    background: linear-gradient(180deg, rgba(15,15,26,0.9) 0%, rgba(10,10,15,0.4) 100%);
    backdrop-filter: blur(20px);
    -webkit-backdrop-filter: blur(20px);
    border-bottom: 1px solid rgba(255,85,85,0.15);
}}
.header h1 {{
    font-size: 56px;
    font-weight: 900;
    background: linear-gradient(135deg, #ff5555, #ff79c6, #8be9fd, #ff5555);
    background-size: 300% 300%;
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    background-clip: text;
    animation: gradientShift 4s ease infinite;
}}
@keyframes gradientShift {{
    0% {{ background-position: 0% 50%; }}
    50% {{ background-position: 100% 50%; }}
    100% {{ background-position: 0% 50%; }}
}}
.header h1 span {{
    font-weight: 400;
    opacity: 0.7;
}}
.header .subtitle {{
    color: rgba(98,114,164,0.8);
    font-size: 14px;
    margin-top: 12px;
    letter-spacing: 0.5px;
}}
.header .stats {{
    display: flex;
    gap: 24px;
    justify-content: center;
    margin-top: 28px;
    flex-wrap: wrap;
}}
.header .stat {{
    text-align: center;
    background: rgba(255,255,255,0.03);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 16px;
    padding: 16px 24px;
    min-width: 120px;
    transition: transform 0.3s ease, box-shadow 0.3s ease;
}}
.header .stat:hover {{
    transform: translateY(-4px);
    box-shadow: 0 8px 32px rgba(255,85,85,0.08);
}}
.header .stat .num {{
    font-size: 34px;
    font-weight: 800;
    color: #ff5555;
    display: block;
    text-shadow: 0 0 20px rgba(255,85,85,0.3), 0 0 40px rgba(255,85,85,0.1);
}}
.header .stat .label {{
    font-size: 10px;
    color: rgba(98,114,164,0.7);
    text-transform: uppercase;
    letter-spacing: 1.5px;
    margin-top: 4px;
    display: block;
}}
.container {{
    position: relative;
    z-index: 1;
    max-width: 960px;
    margin: 0 auto;
    padding: 32px 24px;
}}
.section {{
    margin-bottom: 40px;
}}
.section h2 {{
    font-size: 20px;
    font-weight: 700;
    color: #f8f8f2;
    margin-bottom: 20px;
    padding-bottom: 12px;
    border-bottom: 1px solid rgba(255,255,255,0.06);
    text-shadow: 0 0 30px rgba(248,248,242,0.05);
}}
.section h2 .count {{
    color: rgba(98,114,164,0.6);
    font-weight: 400;
    font-size: 16px;
}}
.card {{
    background: rgba(255,255,255,0.03);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 12px;
    padding: 18px 20px;
    margin-bottom: 10px;
    transition: all 0.3s ease;
    position: relative;
    overflow: hidden;
}}
.card::before {{
    content: '';
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    bottom: 0;
    background: linear-gradient(135deg, rgba(255,85,85,0.02), transparent 50%);
    pointer-events: none;
}}
.card:hover {{
    border-color: rgba(255,85,85,0.15);
    transform: translateY(-2px);
    box-shadow: 0 8px 32px rgba(0,0,0,0.3);
}}
.card .title {{
    font-weight: 600;
    color: #f8f8f2;
    margin-bottom: 6px;
    font-size: 15px;
}}
.card .title .hash {{
    color: rgba(98,114,164,0.7);
    font-family: monospace;
    font-size: 12px;
    font-weight: 400;
}}
.card .meta {{
    font-size: 12px;
    color: rgba(98,114,164,0.7);
    display: flex;
    gap: 14px;
    flex-wrap: wrap;
    align-items: center;
}}
.card .meta .tag {{
    display: inline-block;
    padding: 3px 10px;
    border-radius: 6px;
    font-size: 10px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border: 1px solid rgba(255,255,255,0.08);
}}
.tag-abandoned {{
    background: rgba(255,85,85,0.1);
    color: #ff5555;
    border-color: rgba(255,85,85,0.2) !important;
    box-shadow: 0 0 12px rgba(255,85,85,0.05);
}}
.tag-stale {{
    background: rgba(255,184,108,0.1);
    color: #ffb86c;
    border-color: rgba(255,184,108,0.2) !important;
    box-shadow: 0 0 12px rgba(255,184,108,0.05);
}}
.tag-merged {{
    background: rgba(98,114,164,0.1);
    color: #6272a4;
    border-color: rgba(98,114,164,0.2) !important;
}}
.tag-active {{
    background: rgba(80,250,123,0.1);
    color: #50fa7b;
    border-color: rgba(80,250,123,0.2) !important;
}}
.tag-stash {{
    background: rgba(139,233,253,0.1);
    color: #8be9fd;
    border-color: rgba(139,233,253,0.2) !important;
}}
.tag-revert {{
    background: rgba(255,121,198,0.1);
    color: #ff79c6;
    border-color: rgba(255,121,198,0.2) !important;
}}
.commits {{
    margin-top: 10px;
    padding-left: 16px;
    border-left: 2px solid rgba(255,255,255,0.06);
}}
.commits .commit {{
    font-size: 11px;
    color: rgba(98,114,164,0.6);
    margin-bottom: 3px;
    font-family: monospace;
}}
.commits .commit .hash {{
    color: rgba(68,71,90,0.7);
}}
.empty {{
    text-align: center;
    padding: 40px;
    color: rgba(68,71,90,0.6);
    font-size: 14px;
    background: rgba(255,255,255,0.02);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    border-radius: 12px;
    border: 1px solid rgba(255,255,255,0.04);
}}
.empty .big {{
    font-size: 48px;
    display: block;
    margin-bottom: 8px;
}}
</style>
</head>
<body>
<div id="three-container"></div>
<script>
(function() {{
    const container = document.getElementById('three-container');
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(75, window.innerWidth / window.innerHeight, 0.1, 1000);
    const renderer = new THREE.WebGLRenderer({{ alpha: true, antialias: true }});
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    container.appendChild(renderer.domElement);

    const geometry = new THREE.BufferGeometry();
    const count = 2000;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count * 3; i++) {{
        positions[i] = (Math.random() - 0.5) * 50;
    }}
    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));

    const material = new THREE.PointsMaterial({{
        color: 0xff5555,
        size: 0.05,
        transparent: true,
        opacity: 0.08,
        blending: THREE.AdditiveBlending,
        sizeAttenuation: true,
    }});

    const particles = new THREE.Points(geometry, material);
    scene.add(particles);

    camera.position.z = 15;

    const mouse = {{ x: 0, y: 0 }};
    document.addEventListener('mousemove', (e) => {{
        mouse.x = (e.clientX / window.innerWidth) * 2 - 1;
        mouse.y = -(e.clientY / window.innerHeight) * 2 + 1;
    }});

    function animate() {{
        requestAnimationFrame(animate);
        particles.rotation.x += 0.0003;
        particles.rotation.y += 0.0005;
        particles.rotation.x += mouse.y * 0.0002;
        particles.rotation.y += mouse.x * 0.0002;
        renderer.render(scene, camera);
    }}
    animate();

    window.addEventListener('resize', () => {{
        camera.aspect = window.innerWidth / window.innerHeight;
        camera.updateProjectionMatrix();
        renderer.setSize(window.innerWidth, window.innerHeight);
    }});
}})();
</script>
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
            html += f'''
        <div class="card">
            <div class="title">{b['name']} <span class="hash">({b['ahead']} ahead, {b['behind']} behind)</span></div>
            <div class="meta">
                <span class="tag tag-{b['status']}">{b['status']}</span>
                <span>{b['last_commit_date']}</span>
                <span>{b['days_stale']} days stale</span>
                <span>{b['author']}</span>
            </div>
'''
            if b['commits']:
                html += '            <div class="commits">\n'
                for c in b['commits'][:10]:
                    d = datetime.datetime.fromtimestamp(c['ts']).strftime('%m-%d %H:%M')
                    html += f'                <div class="commit"><span class="hash">{c["hash"]}</span> {d} — {c["subject"][:60]}</div>\n'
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
            d = datetime.datetime.fromtimestamp(s['ts']).strftime('%Y-%m-%d %H:%M') if s['ts'] else 'unknown'
            html += f'''
        <div class="card">
            <div class="title">{s['subject'][:80]}</div>
            <div class="meta">
                <span class="tag tag-stash">stash</span>
                <span>{s['ref']}</span>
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
            d = datetime.datetime.fromtimestamp(r['ts']).strftime('%Y-%m-%d %H:%M') if r['ts'] else 'unknown'
            html += f'''
        <div class="card">
            <div class="title">{r['subject'][:80]}</div>
            <div class="meta">
                <span class="tag tag-revert">revert</span>
                <span class="hash">{r['hash']}</span>
                <span>{d}</span>
                <span>{r['author']}</span>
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
            <div class="title">{f['file']}</div>
            <div class="meta">
                <span>{f['date']}</span>
                <span class="hash">{f['hash']}</span>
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
            <div class="title">{d['file']}:{d['line']}</div>
            <div class="meta">
                <span class="tag tag-{d['kind'].lower()}">{d['kind']}</span>
                <span>{d['content'][:60]}</span>
            </div>
        </div>
'''
        if len(self.dead_code) > 30:
            html += f'<p style="color:#44475a;font-size:12px;text-align:center;">... and {len(self.dead_code) - 30} more</p>'
        html += '''
    </div>
</div>
<script>
document.addEventListener('DOMContentLoaded', () => {{
    const cards = document.querySelectorAll('.card');
    const stats = document.querySelectorAll('.stat');
    const header = document.querySelector('.header h1');

    gsap.from(header, {{
        opacity: 0,
        y: -30,
        duration: 1,
        ease: 'power3.out'
    }});

    gsap.from(stats, {{
        opacity: 0,
        y: 30,
        duration: 0.8,
        stagger: 0.1,
        ease: 'power3.out',
        delay: 0.3
    }});

    gsap.from(cards, {{
        opacity: 0,
        y: 40,
        duration: 0.6,
        stagger: 0.05,
        ease: 'power2.out',
        delay: 0.6
    }});
}});
</script>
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
    args = parser.parse_args()
    try:
        graveyard = Graveyard(args.path).analyze()
        graveyard.save(args.output)
    except ValueError as e:
        print(f"[!] Error: {e}", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError:
        print("[!] Not a git repository or git not installed", file=sys.stderr)
        sys.exit(1)
