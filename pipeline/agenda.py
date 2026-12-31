"""Writes VIDEOS.md, the page with the coming and the published videos. Runs after every change to the register or the topic list."""
import sys
from datetime import datetime, timedelta, timezone

from .db import DB
from .publish_file import entries
from .util import ROOT, log

DAYS = "segunda terça quarta quinta sexta sábado domingo".split()
SLOT = (16, 17)   # UTC, as in .github/workflows/daily.yml


def page(db, topics, at, external=()):
    rows = [dict(r) for r in db.c.execute("select topic, title, status, youtube_id, updated from videos order by created desc")]
    busy = [r["topic"] for r in rows if r["status"] in ("planned", "rendered")]
    todo, taken = [], [r["topic"] for r in rows if r["status"] != "failed"]
    for t in topics:
        if t not in todo and t not in taken and not db.duplicate_of(t):
            todo.append(t)
    day = at.replace(hour=SLOT[0], minute=SLOT[1])
    if at >= day:
        day += timedelta(days=1)
    out = ["# Vídeos do canal", "", "## Próximos", ""]
    out += [f"- **A ser feito agora:** {t}" for t in busy[:1]]
    for i, t in enumerate(todo):
        d = day + timedelta(days=i)
        out.append(f"{i + 1}. {t} ({DAYS[d.weekday()]}, {d:%d/%m})")
    if not todo:
        out.append("A lista está vazia: o sistema escolhe sozinho um tema novo em cada dia.")
    out += ["", "As datas são previsões, com um vídeo por dia às 16h17 (UTC). Se um tema não passar na revisão, avança o seguinte.",
            "", "Para mudar a ordem ou juntar temas, [edita a lista](../../edit/main/data/topics.txt).", "", "## Publicados", ""]
    done = [r for r in rows if r["youtube_id"]] + [dict(e, updated=e["at"]) for e in external if e["privacy"] == "public"]
    done.sort(key=lambda r: r["updated"], reverse=True)
    out += [f"- {r['updated'][8:10]}/{r['updated'][5:7]}: [{r['title']}](https://www.youtube.com/shorts/{r['youtube_id']})" for r in done] or ["Ainda nenhum."]
    return "\n".join(out) + "\n"


def main():
    f = ROOT / "data/topics.txt"
    topics = [x.strip() for x in f.read_text(encoding="utf-8").splitlines() if x.strip() and not x.strip().startswith("#")] if f.exists() else []
    (ROOT / "VIDEOS.md").write_text(page(DB(), topics, datetime.now(timezone.utc), entries()), encoding="utf-8")
    log("VIDEOS.md written")


if __name__ == "__main__":
    sys.exit(main())
