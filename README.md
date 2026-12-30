# Robust IP geolocation for Maltego (local transforms)

Two local Maltego transforms and a batch tool that combine nine free IP
geolocation sources into one robust estimate for a single IP — live, with no
server and no cache of answers. The offline sources never leave your machine; the web
services are queried from it directly:

| Transform | Input | Output |
|---|---|---|
| `robustgeolocate` | IPv4 Address entity | **one** Location entity: robust consensus location (line- and radius-weighted geometric median, "L1+b"), with the support concentration **S**, a calibrated **P(error > 100 km)** (two-branch: default / mobile, routed by the ip-api `mobile` flag), the number of effective lines, and warnings attached as properties/notes |
| `persourceestimates` | IPv4 Address entity | **one Location entity per source** (disagreement view): the raw per-source estimates with their lineage and line weight |

The entity weight of `robustgeolocate` is `S × 100` — so the graph shows at a
glance whether the sources support each other (S close to 1) or contradict
each other (S small). If fewer than 3 effective lines answer, S and P(miss)
are **withheld** (reported as such, with a warning) instead of showing a
number the consensus cannot support. *Effective lines*, not raw sources, are
what counts: three GeoLite2 redistributors answering is **one** line (k=1),
and the warning states both numbers. The threshold of 3 is measured, not
guessed: in an exhaustive line ablation,
S carries no skill at k=1, is a lottery at k=2 (out-of-fold BSS between
+0.02 and +0.63 depending on which pair of lines happens to answer), and is
consistently informative from k=3 on (every subset ≥ +0.10).

## Installation

```bash
git clone <this-repo> && cd <repo>
pip install -r requirements.txt -r maltego/requirements.txt
```

Test without Maltego (queries the sources live):

```bash
python maltego/geoloc.py 9.9.9.9
cd maltego && python project.py local robustgeolocate 9.9.9.9
```

## API keys / data sources (bring your own)

The transforms redistribute **no** geolocation data and no credentials — every
source is queried with the user's own accounts/downloads. Sources without a
key/database file simply drop out; the estimator keeps running on the
remaining lines (with a warning).

| Source | Requirement |
|---|---|
| ip-api.com, ipwho.is, geojs.io, reallyfreegeoip.org, ipapi.co | none (free endpoints, mind the rate limits). Known limitation: since October 2026 reallyfreegeoip.org answers with a Cloudflare challenge and regularly drops out; the GeoLite2 line then rests on the local database and geojs |
| ipinfo.io | free token ([sign up](https://ipinfo.io/signup)) → `IPINFO_TOKEN=...` in `.env` at the repo root |
| GeoLite2 (offline) | free MaxMind account ([sign up](https://www.maxmind.com/en/geolite2/signup)) → `MAXMIND_ACCOUNT_ID=...` and `MAXMIND_LICENSE_KEY=...` in `.env`, then `python data/fetch_geodbs.py --maxmind` |
| IP2Location Lite (offline) | free account ([sign up](https://lite.ip2location.com/sign-up)) → `IP2LOCATION_DOWNLOAD_TOKEN=...` in `.env`, then `python data/fetch_geodbs.py --ip2location` |
| DB-IP Lite (offline) | no account: `python data/fetch_geodbs.py --dbip` downloads it directly |

Complying with the sources' terms of service (in particular the commercial-use
clauses of the free tiers and the GeoLite2 license) is the user's
responsibility.

## Registering in Maltego

1. Maltego → **Transforms → New Local Transform**
2. Display name e.g. "Robust GeoIP (consensus + S)", input entity type: **IPv4 Address**
3. Command: `python` (or the full path to your venv's Python)
4. Parameters: `project.py local robustgeolocate`
5. Working directory: `<repo>/maltego`
6. Repeat once more with `project.py local persourceestimates`.

**macOS on Apple Silicon: `ImportError` from numpy when run from Maltego, but
the same command works in the terminal?** Maltego (an Intel/Java build running
under Rosetta) spawns your Python in x86_64 mode, where the arm64 numpy wheels
cannot load — numpy then shows a misleading "do not import from source
directory" error. Fix: force arm64 in the transform registration —
Command `/usr/bin/arch`, Parameters
`-arm64 /path/to/.venv/bin/python project.py local robustgeolocate`
(working directory unchanged). Verified on macOS with Maltego CE.

**No pin on the map view?** The transforms set `latitude`/`longitude` as
properties of the built-in `maltego.Location` entity. If the coordinates show
up in the entity's detail view but no pin is rendered on the map, your Maltego
version expects different property field IDs — check the actual field IDs of
`maltego.Location` under **Entities → Manage Entities** and adjust the
`addProperty` field names in `transforms/*.py` accordingly.

Note on the entity label: it shows the city/country of the *closest*
observation as a display heuristic — the actual result is the coordinate pair
(the weighted median), which can in principle fall into a different city.

## Batch mode (lists of IPs)

The transforms serve the single, interactive case. For lists (referral
batches, log extracts, login histories returned under a production order)
`maltego/batch.py` runs the identical method over a file of addresses:

```bash
python maltego/batch.py ips.txt out.csv                      # one IP per line, or a CSV with an `ip` column
python maltego/batch.py logins.csv out.csv --timestamp-column login_time --rdap   # dated records + whois
python maltego/batch.py ips.txt out.csv --as-of 2024-03-15 --stale-days 90        # one date for the whole file
python maltego/batch.py ips.csv out.csv --provenance out.jsonl --sleep 0.5
python maltego/batch.py ips.txt out.csv --sources maxmind_geolite2,dbip_lite,ip2location_lite   # offline lines only
```

One row per record (IP, optional timestamp): coordinates (L1+b), country vote
and its mass (line-weighted country mass inside the 50-km S core; nearest
source as fallback, flagged), the **registry country** (RIR delegation, see
below) as of the record's date and today, optionally the whois/RDAP country,
the **registry flag** (registry country ≠ vote, with the frozen wrong-country
rate `p_country_miss` of its flag × S-gate cell, see below), S, calibrated P(error > 100 km) with branch, effective lines, responding and
failed sources, warnings. `--provenance` additionally writes the full
per-source result per record as JSON lines. The run is **resumable**
((IP, timestamp) pairs already in the output are skipped), appends after every
record, and queries each distinct IP live only once. Free API tiers carry
daily quotas — use `--sleep`, or paid tiers, or the offline-only source set for
very large lists. The same caveats as for the transforms apply: triage lead,
not forensic evidence; below 3 effective lines S and P(miss) are withheld.

## Registry country and record timestamps

**GeoIP sources have no history.** Every source in the portfolio answers for
the *current* holder of an address; none of the nine can be queried as of a
past date, and the LITE databases are not published retroactively. A lookup
for a log line from two years ago therefore describes today's holder. This is
the main limitation for triage of historical holdings (log extracts, stored
referral lists, login histories) and the tools make it explicit rather than
silent:

* **Registry country (RIR delegation).** The five regional registries publish
  a daily *delegated-extended* file (RIR Statistics Exchange Format) that maps
  every allocated block to the country of the organisation holding it. These
  files are archived daily and publicly (APNIC since 2001, RIPE NCC, ARIN and
  LACNIC since 2003, AFRINIC since 2005), so the registry country is the one
  country statement that is reproducible *as of a date*. `registry.py`
  downloads a snapshot on demand (~50 MB per date, gzip, under
  `data/cache/rir/<YYYYMMDD>/`) and evaluates it offline — no IP leaves the
  machine. Records are bucketed to a monthly snapshot by default
  (`--rir-granularity day` for exact dates); the "today" snapshot is refreshed
  when the local one is older than 31 days. Pre-fetch with
  `python maltego/registry.py fetch 20240301 20240401 ...`, or run with
  `--no-fetch-rir` to use local snapshots only.
* **Whois/RDAP (most specific object).** `--rdap` (batch) and the transform
  additionally query the responsible registry's RDAP endpoint for the most
  specific network object — what `whois <ip>` shows an analyst. This exists for
  *today* only (RIPE offers public object history via `--list-versions`; APNIC
  an experimental Whowas API; ARIN's WhoWas requires an account and an approved
  request; LACNIC and AFRINIC have no public history we know of).
* **Warnings** (batch column `warnings`, transform UI messages), in this order:
  the record is older than `--stale-days` (default 30; the estimate and the
  whois describe today's holder, only the registry country is documentable
  for the date); the address was **re-delegated** since the record date
  (registry country then ≠ now — today's location is not usable for the
  record); the registry country **contradicts the country vote** (the registry
  flag, quoted with the frozen error rates of the reference population); the registry
  has no state for the address (unallocated/reserved/"EU").

What the registry country is and is not. It is the country of the organisation
the block was delegated to — authoritative for *whom* an order is addressed to,
not for where the user is. Measured on the study populations: the delegation-level registry country
matches the true country in 78–99 % of cases, the whois object in 91–97 %, the
aggregation's country vote in 98–100 %. Registry-country drift on the same
addresses: 0–2 % after one year, 1–4 % after two, 2–13 % after five, 8–36 %
after ten.

**Registry flag.** The tools raise `registry_flag` when the registry country
at the best available level (whois object with `--rdap`, otherwise today's
delegation; pre-specified) differs
from the country vote. Measured on the probe reference population (6,839
addresses, see *Frozen tables* below): with the whois
object, the country vote is wrong in 11.2 % of flagged addresses versus 0.7 %
of unflagged ones (risk ratio 15.9, 95 % CI [9.0; 25.7], ASN-cluster CI
[7.5; 30.6]); the flag fires on 2.6 % of addresses and catches 30 % of the
aggregation's country misses. The delegation level flags 7.5 % and catches
43 % (risk ratio 9.4). The S gate alone catches 16 % at 10 % flagged.
`p_country_miss` is the frozen wrong-country rate of the record's flag × S-gate
cell (`registry_rates.json`) — the country-level counterpart of `p_miss`. Two
limits, both measured: (1) the flag is mainly a country channel — for the
100-km city error it separates only weakly (risk ratio 1.4, 95 % CI
[1.0; 1.8], against 16 at country level); (2) misses where the vote follows the
registration (vote == registry, both wrong) are invisible to flag and gate
alike: 0.69 % of all addresses, the floor that no consensus or registry
signal can indicate. On the hosting-heavy anchors the flag carries far less
(risk ratio 3.0, CI includes 1) — the rates are a probe-population statement.

### Archive mode: the full method on historical records

The registry country is the only *public* statement that is reproducible as of
a date, and it is country-level only. City-level triage of old records with the
full method (L1+b, S, P(miss)) needs GeoIP databases from the record's month —
and no provider publishes those (MaxMind keeps archived builds for 30 days in
the customer portal; DB-IP LITE serves only the current month; IP2Location
sells history commercially; RIPEstat's `geoloc-history` data call was in
maintenance when checked). The workable path for an authority is to **build its
own archive going forward**: once a month, copy the three offline databases
(`GeoLite2-City.mmdb`, `dbip-city-lite-*.mmdb`, `IP2LOCATION-LITE-DB5.BIN`,
i.e. the files in `data/db/`) into a folder named `YYYY-MM/`. Licensing: these
are your own downloads under your own licence, not third-party mirrors.

```bash
python maltego/batch.py logins.csv out.csv --db-archive /archive/geoip-dbs
```

Dated records are then estimated from the databases of their month instead of
live (column `basis` = `archive:YYYY-MM`); the three offline lines are exactly
the minimum for S, so S and P(miss) are reported. If the exact month is
missing, the nearest month within ±1 is used (noted in `warnings`); if none is,
the record falls back to a live estimate (`basis` = `live`) with the
staleness warning. Two caveats stay visible: the radius table and the S
calibration are the frozen ones of the evaluation (database builds of June
2026), and their transfer to database builds that are years older has not been
measured (two months are covered); and an archive only helps for records dated after it was
started.

In Maltego, give the `IPv4Address` entity a dynamic property named `as_of`
(Detail View → Properties → +) with the record's date (`2024-03-15` or ISO
8601 with time); the transform then reports the registry country as of that
date next to today's and raises the warnings above. Without the property the
transform reports today's registry country and the whois object only.

## Method in brief

For each IP, all reachable sources are queried; sources with the same data
provenance (`lineage`, e.g. GeoLite2 redistributors) are collapsed into **one
effective line**. Each point is additionally weighted by
`1 / (accuracy radius + ε)` (MaxMind: the `accuracy_radius` it reports; other
sources: a frozen track-record radius from `radius_table.json`). The location
is the weighted geometric median. **S** is the line-weighted share of source
mass within 50 km of the estimate (city scale, pre-specified).

**P(error > 100 km)** maps S to a calibrated miss probability via a frozen
two-branch Platt layer (`s_calibration.json`, fitted on a mixed RIPE Atlas probe
population): a *default* branch and a *mobile* branch, routed by the ip-api
`mobile` flag (requested live via the `fields` parameter; if the flag is not
retrievable, the default branch is used and a warning is shown). The mobile
branch mainly contributes the honest base rate — on cellular connections
roughly a third of large errors are invisible to any consensus measure, so a
flagged IP gets a structural warning and a markedly higher floor on P(miss)
even at S = 1.

## Extending the source portfolio (please read before adding sources)

The line assignment (`lineage` token per source in `data/fetch_sources.SOURCES`)
is a **maintained, documented decision — nothing is computed at runtime.** A
newly added source you know nothing about must get its own `*_unverified`
token; but if it secretly replicates an existing line (many free APIs
redistribute GeoLite2; several regional providers share a common upstream),
the effective-line count k gets **overestimated** and S is reported as
reliable too early. Before trusting k with a new source:

```
python maltego/check_lineage.py --list              # current sources -> lines, evidence status
python maltego/check_lineage.py --ips my_ips.txt    # redundancy check on >= 30 common IPs
```

The check computes pairwise median distance and the share of bit-identical
coordinates on the common intersection (no ground truth needed). A useful
redundancy-screening signal is the **identical-coordinate rate**, not the
median alone: independent-but-accurate sources typically sit single-digit
kilometres apart and rarely share bit-identical coordinates (reference points
on the evaluation corpus: geojs↔GeoLite2 100 % identical — a live check may
show less due to database-build drift; reallyfreegeoip↔GeoLite2 0.05 km
median, 48 % identical; DB-IP↔IP2Location 2.6 km median, 0 % identical —
independent). Identical coordinates alone do not *prove* shared lineage,
however: independent providers may return the same city centroid, country
default, or other well-known coordinate. **The check is diagnostic rather
than a lineage classifier; lineage assignments remain provenance decisions**
— a replicate finding means: investigate the provenance, and if confirmed,
assign the shared lineage token and document the decision.

Two limits remain even with a verified lineage. First, independence says
nothing about **quality**: a new source without a track-record entry in
`radius_table.json` is weighted with the conservative fallback radius (56 km,
the strongest down-weighting) until you can measure one against ground truth.
Second, the shipped **P(miss) layer (`s_calibration.json`) was fitted on this
portfolio**; if you substantially change the source set, re-fit it (one
logistic curve of the large-error indicator on S per branch) — the S→P(miss)
mapping does not automatically transfer to a different portfolio.

## Limitations — please read before use

* **A triage aid and investigative lead, not forensic evidence.** The result
  is meant for prioritization and pre-sorting. It is not a court-ready
  determination of location and does not replace independent verification.
* **Calibration holds for the fitting population.** S itself was evaluated on
  RIPE Atlas anchors; the frozen P(miss) layer was fitted on a mixed RIPE
  *probe* population (residential/NAT/mobile), which is closer to arbitrary
  query IPs but still not identical to them. Treat P(miss) as a calibrated
  triage signal, not as a per-case guarantee; for a specific deployment
  population, refit the curve on a small labeled sample. That this refit is
  both necessary and sufficient under a strong population shift was observed
  on end-user school connections (the raw anchor calibration becomes actively
  misleading there, the per-population refit restores calibration).
* **The mobile flag is a live third-party signal.** ip-api may answer
  differently over time; a missing flag silently degrades to the default
  branch (with a warning), never to a crash.
* **Frozen pseudo-radii.** There is no ground truth at query time; the radius
  weighting therefore uses each source's global track record from the anchor
  evaluation (`radius_table.json`), not per-IP values.
* **No dataset-based hub detection.** The evaluation pipeline's dataset-based centroid/hub detection
  needs frequencies across many IPs. Live, the transform instead warns about
  country centroids when MaxMind reports `accuracy_radius ≥ 500 km`.
* **S measures precision (source consensus), not accuracy.** Sources can
  agree and still be wrong — for instance when several of them share the same
  outdated dataset.
* **IPv4 only.** The transforms take IPv4 Address entities, the registry
  context covers IPv4 blocks, and the frozen tables were fitted on IPv4
  addresses. The batch tool does not reject IPv6 addresses, but nothing in
  its result is calibrated for them.

## Frozen tables and the population behind them

The tools ship three frozen tables in `maltego/`. All three were measured on
RIPE Atlas addresses that pass one reference rule, fixed independently of the
sources under test: no location set automatically from a geolocation database
(`system-auto-geoip-*` tag), no disputed location on the query day, the
recorded country agrees with the coordinate within 10 km, and the device was
connected on the query day (anchors: under the queried address).

| File | Content | Population |
|---|---|---|
| `radius_table.json` | track-record radius per source (median error, km) | 973 of 1,077 anchors |
| `s_calibration.json` | S → P(error > 100 km), default and mobile branch | 838 of 1,074 probe addresses (754 default, 84 mobile) |
| `registry_rates.json` | wrong-country rate per cell registry flag × S gate | 6,839 probe addresses |

The scripts that produced these tables read address-level measurement data
that is not redistributed; they are not part of this repository.

### The earlier table set (`maltego/tables_2026-09/`)

Until December 2026 the tools shipped tables measured on the same sources
before the reference rule was applied: radii on all 1,077 anchors, the
calibration on 1,074 probe addresses, the country rates on a pool of 8,896
probe addresses. That set included addresses whose recorded location had been
set from a geolocation database. It is kept next to the current one so that
results and screenshots obtained with it remain reproducible:

```bash
ROBUSTGEO_TABLES=tables_2026-09 python maltego/geoloc.py 9.9.9.9
```

| | earlier set (`tables_2026-09`) | current set (default) |
|---|---|---|
| P(error > 100 km) at S = 3/7, default branch | 44 % | 43 % |
| P(error > 100 km) at S = 5/7, default branch | 19 % | 20 % |
| country vote wrong with / without registry flag (whois) | 8.1 % / 0.7 % | 11.2 % / 0.7 % |
| risk ratio of the registry flag (whois) | 11.5 | 15.9 |
| addresses with registry flag (whois) | 4.7 % | 2.6 % |

For Maltego, set the variable in the environment of the transform command.
Unless stated otherwise, the numbers in this README refer to the current set.

## Repository layout

```
maltego/      transforms, estimator (geoloc.py), registry context (registry.py), batch tool, frozen tables
              (current set next to the code, earlier set in tables_2026-09/)
data/         source adapters (fetch_sources.py), download of the offline databases (fetch_geodbs.py)
estimators/   geometric median
eval/         distance metric
tests/        pytest suite (runs offline)
notebook/     walkthrough.ipynb: what the transforms compute, step by step, on constructed answers (runs offline)
```

```bash
python -m pytest -q tests
```

The notebook additionally needs `pandas` and Jupyter.

## Use of AI tools

Claude (Anthropic), used through Claude Code, assisted in writing and testing
the code and in preparing this repository. The authors reviewed the results
and take full responsibility for the content.

## Licence

Code: MIT (see `LICENSE`). The repository redistributes no geolocation data;
the terms of each source apply to what you download or query yourself.

## How to cite

See `CITATION.cff`. 
Doi: 10.5281/zenodo.25658015 
