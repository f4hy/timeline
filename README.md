# Who lived when

A zoomable timeline of events, empires, rulers, buildings, philosophers, mathematicians, scientists and artists.

## Run

Browsers won't let a page opened from disk read `data.csv`, so serve the folder:

    python3 -m http.server 8000     # then open http://localhost:8000

`mobile.html` is a phone version that reads the same data: time runs down the screen; drag to move through it,
and the list beside the strip shows everyone alive in the year under the reading line. Tap a name for details.

## Data: `data.csv`

| column | meaning |
|---|---|
| lane | `evt`, `emp`, `rul` (rulers, dates are the reign), `bld` (buildings, dates are construction), `phi`, `mat`, `sci` or `art`; lane names, colours and order live in `index.html` |
| name | label shown on the timeline |
| start, end | years; negative = BCE, no year zero (-44 is 44 BCE). Leave `end` blank for a single moment, or write `present` for someone alive or something ongoing |
| approx | `y` if the dates are estimates (shown as "c." with a faded edge) |
| note | one line shown on hover |
| wikidata | Wikidata id used to check the dates, e.g. `Q935` |
| wiki | optional English Wikipedia title, when `name` alone finds the wrong article |
| check | why a date that differs from Wikidata is kept (or blank) |

## Verify dates

    python3 tools/verify_dates.py --resolve   # fill in `wikidata` for new rows (via their Wikipedia article)
    python3 tools/verify_dates.py             # compare against Wikidata -> tools/verification.md

Rows come out as `ok` (same year), `close` (within 2 years), `differs`, or `reviewed`
(differs, with a reason in `check`). After adding rows, look over the ids that `--resolve` prints:
a name can match the wrong entity, and the fix is to put the right article title in `wiki` and clear `wikidata`.
