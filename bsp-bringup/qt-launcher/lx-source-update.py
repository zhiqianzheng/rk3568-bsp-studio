"""Update the bundled LX source in the SD profile before Electron starts."""
import json
import os
from pathlib import Path
import sys
import tempfile

profile = Path(sys.argv[1]) / "home/music/.config/lx-music-desktop/LxDatas/user_api.json"
if profile.exists():
    document = json.loads(profile.read_text())
    script = Path(__file__).with_name("lx-public-source.js").read_text()
    for entry in document.get("userApis", []):
        if entry.get("id") != "user_api_rk3568_public" or entry.get("script") == script:
            continue
        entry.update(script=script, name="公开音乐 · 自动换源", version="1.2.0", description="网易、QQ、Audius、塞壬唱片及 Incompetech")
        stat = profile.stat()
        with tempfile.NamedTemporaryFile(dir=profile.parent, delete=False) as out:
            temp = Path(out.name)
            try:
                os.fchown(out.fileno(), stat.st_uid, stat.st_gid)
                os.fchmod(out.fileno(), stat.st_mode & 0o777)
                out.write(json.dumps(document, ensure_ascii=False).encode())
                out.flush()
                os.fsync(out.fileno())
                temp.replace(profile)
            finally:
                temp.unlink(missing_ok=True)
        break
