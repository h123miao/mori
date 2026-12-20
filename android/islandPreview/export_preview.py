"""Create one offline HTML from the same public files used in the APK."""
import base64
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'src/main/assets'
ART = ROOT.parent / 'app/src/main/res/drawable-nodpi'


def render():
    html = (WEB / 'index.html').read_text(encoding='utf8')
    art = []
    for name in ('residents', 'island_map', 'wishing_tree', 'meadow', 'forest', 'bay', 'valley'):
        data = base64.b64encode((ART / (name + '.png')).read_bytes()).decode('ascii')
        art.append(f'--art-{name}:url(data:image/png;base64,{data});')
        html = html.replace('url(' + name + '.png)', 'var(--art-' + name + ')')
    html = html.replace('<style>', '<style>\n:root{' + ''.join(art) + '}\n')
    for name in ('cast.js', 'ui.js'):
        src = (WEB / name).read_text(encoding='utf8')
        src = re.sub(r'--bg:url\(([^\n]+?)\.png\)', r'--bg:var(--art-\1)', src)
        src = src.replace('url(wishing_tree.png)', 'var(--art-wishing_tree)')
        html = re.sub(r'<script src="' + re.escape(name) + r'">\s*</script>',
                      lambda _: '<script>\n' + src + '\n</script>', html)
    assert '<script src=' not in html and '.png)' not in html
    return html


if __name__ == '__main__':
    Path(sys.argv[1]).write_text(render(), encoding='utf8')
