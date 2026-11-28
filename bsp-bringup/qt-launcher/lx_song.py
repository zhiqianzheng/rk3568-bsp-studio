"""Resolve the title for LX's native music/play URI; retain native search as fallback."""
import json
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen


def song_uri(title):
    try:
        req = Request("https://music.163.com/api/search/get/web?type=1&limit=5&s=" + quote(title),
                      headers={"Referer": "https://music.163.com/", "User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=6) as response:
            songs = json.loads(response.read(262144))["result"]["songs"]
        song = next((s for s in songs if s["name"].casefold() == title.casefold()), songs[0])
        data = dict(name=song["name"], singer="、".join(a["name"] for a in song["artists"]),
                    source="wy", songmid=song["id"], albumName=song["album"]["name"],
                    types=[{"type":"128k"}])
        return "lxmusic://music/play?data=" + quote(json.dumps(data, ensure_ascii=False), safe="")
    except (KeyError, ValueError, IndexError, OSError, TypeError):
        return "lxmusic://music/searchPlay/" + quote(title, safe="")


if __name__ == "__main__":
    print(song_uri(sys.argv[1]))
