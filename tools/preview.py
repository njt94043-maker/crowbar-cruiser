"""Shows the page exactly as it will be, before anything is published: python tools/preview.py <apk> <notes.txt> <videos folder> <out folder>
A copy of public/ with this APK, these notes and these videos behind its buttons, all served from the same folder. Nothing leaves the computer.
Serve it with: python -m http.server 8897 --bind 127.0.0.1 --directory <out folder>. Feedback, votes and visits go to whatever config.js names: they are real."""
import datetime, hashlib, json, os, re, shutil, subprocess, sys
apk, notes, films, out = sys.argv[1:5]
site = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
version = re.match(r'(\d+(?:\.\d+)+)', os.path.basename(notes)).group(1)
if os.path.isdir(out):
    if not os.path.isfile(os.path.join(out, 'PREVIEW.txt')): sys.exit(f'{out} is not a preview made by this tool: left alone')
    shutil.rmtree(out)
shutil.copytree(os.path.join(site, 'public'), out)
open(os.path.join(out, 'PREVIEW.txt'), 'w').write('made by tools/preview.py\n')
rel = os.path.join(out, 'rel'); os.makedirs(rel); os.makedirs(os.path.join(out, 'video'), exist_ok=True)
def put(src, name):
    try: os.link(src, os.path.join(rel, name))      # no second copy on the disk
    except OSError: shutil.copyfile(src, os.path.join(rel, name))
    return {'name': name, 'size': os.path.getsize(src), 'download_count': 0, 'browser_download_url': 'rel/' + name}
names = ['promo-60s', 'promo-30s'] + [f'spoiler-{i}' for i in range(1, 9)] + ['credits', 'credits-shimmer-drop']
there = [n for n in names if os.path.isfile(os.path.join(films, n + '.mp4'))]
assets = [put(apk, f'CrowbarCruiser-{version}.apk')] + [put(os.path.join(films, n + '.mp4'), n + '.mp4') for n in there]
if 'promo-60s' in there: os.link(os.path.join(rel, 'promo-60s.mp4'), os.path.join(out, 'video', f'promo-{version}.mp4'))
sha = hashlib.sha256(open(apk, 'rb').read()).hexdigest()
json.dump({'tag_name': 'v' + version, 'published_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'assets': assets,
           'body': open(notes, encoding='utf8').read() + '\nSHA-256: ' + sha}, open(os.path.join(rel, 'latest.json'), 'w'))
def swap(name, old, new):
    p = os.path.join(out, name); s = open(p, encoding='utf8').read()
    if s.count(old) != 1: sys.exit(f'{name} has changed: preview.py needs "{old}" once')
    open(p, 'w', encoding='utf8').write(s.replace(old, new))
swap('index.html', "connect-src https://api.github.com", "connect-src 'self' https://api.github.com")
named = re.findall(r"repo: '[^']*'", open(os.path.join(out, 'config.js'), encoding='utf8').read())
if len(named) != 1: sys.exit('config.js has changed: preview.py needs one repo line')
swap('config.js', named[0], "repo: 'preview/preview'")      # whichever repository it names, the preview reads its own files
swap('releases.js', "('https://github.com/' + repo + '/releases/download/')", "('rel/')")
swap('releases.js', "'https://api.github.com/repos/' + repo + '/releases/latest'", "'rel/latest.json'")
swap('releases.js', 'var FRESH_MS = 10 * 60 * 1000;', 'var FRESH_MS = 0;')
print('preview', version, sha[:12], f'{len(there)} of 12 videos', 'missing: ' + ', '.join(n for n in names if n not in there) if len(there) < 12 else '')
