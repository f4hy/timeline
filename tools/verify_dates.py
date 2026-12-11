#!/usr/bin/env python3
"""Check data.csv against Wikidata.

  python3 tools/verify_dates.py --resolve   # fill the wikidata column for rows without one, via their English
                                            # Wikipedia article (optional `wiki` column, else the name)
  python3 tools/verify_dates.py             # compare years, write tools/verification.md

Years follow the page's convention: negative = BCE, no year zero (-44 is 44 BCE), the same as Wikidata.
People are compared on birth/death (P569/P570); rulers on the start/end of any position they held
(P39/P97 qualifiers P580/P582); empires on inception/dissolution (P571/P576) or start/end time
(P580/P582); buildings on inception (P571) and opening (P1619); events on point in time (P585),
publication date (P577) or start/end time.
"""
import csv, json, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data.csv"
REPORT = ROOT / "tools" / "verification.md"
API = "https://www.wikidata.org/w/api.php"
WIKI = "https://en.wikipedia.org/w/api.php"
UA = "timeline-date-check/0.1 (personal history timeline)"
PEOPLE = {"sci", "phi", "mat", "art"}


def get(url, params):
    params["format"] = "json"
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            wait = int(e.headers.get("retry-after") or 5 * 2 ** attempt)
            print(f"  HTTP {e.code}, waiting {wait}s", file=sys.stderr)
            time.sleep(wait + 1)
        except Exception:
            time.sleep(5 * 2 ** attempt)
    raise RuntimeError("request failed: " + str(params))


def api(**params):
    return get(API, params)


def load():
    with open(CSV, newline="") as f:
        rows = list(csv.DictReader(f))
    return rows


def save(rows):
    with open(CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def resolve(rows):
    """Map each row's English Wikipedia article (the `wiki` column, else the name) to its Wikidata id."""
    todo = [r for r in rows if not r["wikidata"].strip()]
    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        title = lambda r: (r.get("wiki") or "").strip() or r["name"]
        d = get(WIKI, dict(action="query", titles="|".join(title(r) for r in chunk), redirects=1,
                           prop="pageprops|description", ppprop="wikibase_item|disambiguation"))["query"]
        norm = {x["from"]: x["to"] for x in d.get("normalized", [])}
        redir = {x["from"]: x["to"] for x in d.get("redirects", [])}
        pages = {p["title"]: p for p in d["pages"].values()}
        for r in chunk:
            t = title(r); t = norm.get(t, t); t = redir.get(t, t)
            pg = pages.get(t, {}); pp = pg.get("pageprops", {})
            if "missing" in pg or "disambiguation" in pp or "wikibase_item" not in pp:
                print(f'UNRESOLVED {r["lane"]:4} {r["name"]:30} -> {t} {"(disambiguation)" if "disambiguation" in pp else "(missing)"}')
                continue
            r["wikidata"] = pp["wikibase_item"]
            print(f'{r["lane"]:4} {r["name"]:30} -> {r["wikidata"]:10} {t}: {pg.get("description", "")}')
        time.sleep(1)
    save(rows)


def tval(snak, rank=None):
    """(year, remark, rank) from a time snak, or None."""
    dv = snak.get("datavalue")
    if not dv or dv.get("type") != "time":
        return None
    v = dv["value"]
    t = v["time"]  # e.g. "+1643-01-04T00:00:00Z" or "-0469-00-00T00:00:00Z"
    y = int(t[: t.index("-", 1)])
    prec = v.get("precision", 9)
    cal = "julian" if v.get("calendarmodel", "").endswith("Q1985786") else ""
    if prec < 9:  # decade/century/millennium: note the precision
        cal = (cal + " " if cal else "") + {8: "decade", 7: "century", 6: "millennium"}.get(prec, f"p{prec}")
    return (y, cal, rank)


def years(claims, prop):
    out = [x for c in claims.get(prop, []) if (x := tval(c.get("mainsnak", {}), c.get("rank")))]
    out.sort(key=lambda x: x[2] != "preferred")  # preferred-rank values first
    return out


def held(claims, qual):
    """Start (P580) or end (P582) years of every 'position held' (P39) or 'noble title' (P97) statement."""
    out = []
    for prop in ("P39", "P97"):
        for c in claims.get(prop, []):
            for q in c.get("qualifiers", {}).get(qual, []):
                if (x := tval(q, c.get("rank"))) and x not in out:
                    out.append(x)
    return out


def pick(claims, props):
    for p in props:
        ys = years(claims, p)
        if ys:
            return p, ys
    return None, []


def verdict(ours, found):
    if ours is None:
        return "ok", ""
    if not found:
        return "missing", "no value"
    best = min(found, key=lambda x: abs(x[0] - ours))
    d = abs(best[0] - ours)
    txt = ", ".join(f"{y}{' (' + c + ')' if c else ''}" for y, c, _ in found[:3])
    if d == 0:
        return "ok", txt
    if d <= 2:
        return "close", txt
    return "differs", txt


def verify(rows):
    ids = [r["wikidata"] for r in rows if r["wikidata"].strip()]
    ents = {}
    for i in range(0, len(ids), 50):
        data = api(action="wbgetentities", ids="|".join(ids[i:i + 50]), props="claims|labels|descriptions", languages="en")
        ents.update(data.get("entities", {}))
    lines = ["# Date check against Wikidata", "",
             "Generated by `tools/verify_dates.py`. `ok` = same year, `close` = within 2 years, `differs` = more, "
             "`reviewed` = differs but explained in the row's `check` column.", "",
             "| lane | name | ours | Wikidata start | Wikidata end | entity | status |", "|---|---|---|---|---|---|---|"]
    counts = {}
    for r in rows:
        q = r["wikidata"].strip()
        live = r["end"].strip() == "present"  # still alive / ongoing: Wikidata should have no end
        s = int(r["start"]); e = int(r["end"]) if r["end"].strip() and not live else None
        if not q or q not in ents:
            status, ws, we, label = "no id", "", "", ""
            q = q or ""
        else:
            ent = ents[q]; cl = ent.get("claims", {})
            label = ent.get("labels", {}).get("en", {}).get("value", "") + " — " + ent.get("descriptions", {}).get("en", {}).get("value", "")
            if r["lane"] in PEOPLE:
                sp, sv = pick(cl, ["P569"]); ep, ev = pick(cl, ["P570"])
            elif r["lane"] == "rul":  # reigns: any office held whose start/end matches
                sp, sv = "P39", held(cl, "P580"); ep, ev = "P39", held(cl, "P582")
            elif r["lane"] == "bld":  # construction: inception/start, then completion/opening
                sp, sv = pick(cl, ["P571", "P580", "P1619"])
                ep, ev = pick(cl, ["P1619", "P582", "P729"]) if e is not None else (None, [])
            elif r["lane"] == "emp":
                sp, sv = pick(cl, ["P571", "P580"]); ep, ev = pick(cl, ["P576", "P582"])
            else:
                if e is not None:  # a span (war, voyage): start/end time first
                    sp, sv = pick(cl, ["P580", "P571", "P585"]); ep, ev = pick(cl, ["P582", "P576"])
                else:  # a moment: point in time, publication date, then start
                    sp, sv = pick(cl, ["P585", "P577", "P580", "P571"]); ep, ev = None, []
            a, ws = verdict(s, sv); b, we = verdict(e, ev)
            if live:
                b, we = ("differs", verdict(0, ev)[1]) if ev else ("ok", "")
            order = ["differs", "missing", "close", "ok"]
            status = next(x for x in order if x in (a, b))
        if status != "ok" and r.get("check", "").strip():
            status = "reviewed"
            label += " — " + r["check"].strip()
        counts[status] = counts.get(status, 0) + 1
        ours = f"{s}" + (" to present" if live else f" to {e}" if e is not None else "") + (" (approx)" if r["approx"].strip() else "")
        lines.append(f"| {r['lane']} | {r['name']} | {ours} | {ws} | {we} | {q} {label} | **{status}** |" if status != "ok"
                     else f"| {r['lane']} | {r['name']} | {ours} | {ws} | {we} | {q} | ok |")
    lines[2] += "  Totals: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
    REPORT.write_text("\n".join(lines) + "\n")
    print("Totals:", counts, "->", REPORT)


if __name__ == "__main__":
    rows = load()
    if "--resolve" in sys.argv:
        resolve(rows)
    else:
        verify(rows)
