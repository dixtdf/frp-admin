"""Fetch pinned browser-only modules once on the Actions runner. No runtime CDN."""
import base64
import hashlib
import io
from pathlib import Path
import tarfile
import urllib.request


def bundle(folder):
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)

    def fetch(name, version, digest):
        url = f'https://registry.npmjs.org/{name}/-/{name}-{version}.tgz'
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(8 << 20)
        if hashlib.sha512(data).digest() != base64.b64decode(digest):
            raise ValueError(f'Bad archive digest for {name}')
        archive = tarfile.open(fileobj=io.BytesIO(data), mode='r:gz')

        def read(path):
            with archive.extractfile('package/' + path) as member:
                return member.read().decode('utf-8')
        (folder / (name + '.LICENSE')).write_text(read('LICENSE'))
        return read

    cm = fetch('codemirror', '5.65.20', 'i5dLDDxwkFCbhjvL2pNjShsojoL3XHyDwsGv1jqETUoW+lzpBKKqNTUWgQwVAOa0tUm4BwekT455ujafi8payA==')
    diff = fetch('diff', '8.0.4', 'DPi0FmjiSU5EvQV0++GFDOJ9ASQUVFh5kD+OzOnYdi7n3Wpm9hWWGfB/O2blfHcMVTL5WkQXSnRiK9makhrcnw==')
    # Isolate from CodeMirror versions loaded by unrelated LuCI applications.
    source = ['(function(){function load(factory){const m={exports:{}};factory(m,m.exports);return m.exports;}',
              'const cm=load(function(module,exports){', cm('lib/codemirror.js'), '});',
              'const require=()=>cm;']
    for path in ['mode/toml/toml.js', 'addon/search/searchcursor.js']:
        source += ['load(function(module,exports){', cm(path), '});']
    source += ['const diff=load(function(module,exports){', diff('dist/diff.js'), '});',
               'window.frpEditor={cm,diff};})();']
    (folder/'editor.js').write_text('\n'.join(source))
    (folder/'editor.css').write_text(cm('lib/codemirror.css'))


if __name__ == '__main__':
    bundle('work/router-editor')
