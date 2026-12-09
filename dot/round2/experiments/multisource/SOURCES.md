# Phase 1 — multi-source acquisition and verification

Period: **July 2024**. Three public sources, all fetched 2026-12-09. Every file's URL,
byte size, row count and SHA-256 is below; `artifacts/data-files.json` is the machine
manifest and `artifacts/profile.json` the profile record.

## 1. Airport panel

The 15 busiest origins in the frozen BTS On-Time data for July 2024. Each one has its
own airport ASOS station in the NOAA ISD catalogue, so the panel is not a sample of
nearby stations. `artifacts/airports.json` is the first-class IATA ↔ ICAO ↔ USAF/WBAN
mapping with coordinates, the July UTC offset, the DOT airport id, the July flight and
T-100 departure counts, and weather coverage.

| IATA | ICAO | USAF | WBAN | station id | city/state | UTC−h | July flights | T-100 departures | weather hours | TS hours |
|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|
| ATL | KATL | 722190 | 13874 | 72219013874 | Atlanta, GA | 4 | 30,072 | 28,869 | 744/744 | 63 |
| DFW | KDFW | 722590 | 03927 | 72259003927 | Dallas/Fort Worth, TX | 5 | 29,084 | 29,639 | 744/744 | 11 |
| DEN | KDEN | 725650 | 03017 | 72565003017 | Denver, CO | 6 | 28,401 | 29,005 | 744/744 | 15 |
| ORD | KORD | 725300 | 94846 | 72530094846 | Chicago, IL | 5 | 24,531 | 28,762 | 744/744 | 16 |
| CLT | KCLT | 723140 | 13881 | 72314013881 | Charlotte, NC | 4 | 19,043 | 22,069 | 744/744 | 41 |
| LAX | KLAX | 722950 | 23174 | 72295023174 | Los Angeles, CA | 7 | 17,518 | 18,325 | 744/744 | 0 |
| LAS | KLAS | 723860 | 23169 | 72386023169 | Las Vegas, NV | 7 | 16,285 | 16,994 | 741/744 | 23 |
| SEA | KSEA | 727930 | 24233 | 72793024233 | Seattle, WA | 7 | 16,198 | 18,729 | 744/744 | 0 |
| PHX | KPHX | 722780 | 23183 | 72278023183 | Phoenix, AZ | 7 | 15,733 | 16,695 | 744/744 | 9 |
| LGA | KLGA | 725030 | 14732 | 72503014732 | New York, NY | 4 | 14,343 | 13,631 | 744/744 | 12 |
| MCO | KMCO | 722050 | 12815 | 72205012815 | Orlando, FL | 4 | 13,337 | 13,887 | 744/744 | 39 |
| BOS | KBOS | 725090 | 14739 | 72509014739 | Boston, MA | 4 | 12,953 | 15,113 | 744/744 | 6 |
| DCA | KDCA | 724050 | 13743 | 72405013743 | Washington, DC | 4 | 11,948 | 11,834 | 744/744 | 14 |
| SFO | KSFO | 724940 | 23234 | 72494023234 | San Francisco, CA | 7 | 11,828 | 12,013 | 743/744 | 0 |
| MSP | KMSP | 726580 | 14922 | 72658014922 | Minneapolis, MN | 5 | 11,786 | 13,358 | 744/744 | 22 |

Coverage gate: every panel airport has ≥ 741 of 744 July hours (≥ 99.6 %), so no airport
was dropped and no substitution was needed. Thunderstorm hours are July station-hours
with a thunderstorm present-weather code (MW1/AW1 17/29/95/96/97) or a `TS` token in the
ASOS remarks; four airports (LAX, SEA, SFO, and effectively none at ORD in code form but
16 in remarks) had no or almost no convective hours, which is why the question set uses
exposure ratios rather than raw storm counts.

## 2. Sources

### BTS On-Time Performance (already loaded, unchanged)

Frozen at `dot/round2/source/facts.duckdb`, 24 months of reporting and marketing
universes; 13,926,960 reporting and 14,825,707 marketing rows. July 2024 contributes
634,613 reporting rows. Hash and provenance are in
`dot/round2/evidence/source.json`; this round does not refetch it.

### NOAA ISD/ASOS hourly observations

- Catalogue: `https://www.ncei.noaa.gov/pub/data/noaa/isd-history.csv` — 2,914,601 B,
  29,661 data rows, sha256 `1994747ab4af1b97e63adb434b4d0d022f2daee76f0c144ea9ab46be2d906604`.
- Station-year files: `https://noaa-global-hourly-pds.s3.amazonaws.com/2024/<USAF><WBAN>.csv`
  (the `ncei.noaa.gov/data/global-hourly/...` path now redirects here). Full-year files
  are kept; the July extracts under `data/noaa-july/` are what the build loads.

| station | file | bytes | rows | sha256 |
|---|---|---:|---:|---|
| KATL | isd-KATL-72219013874-2024.csv | 789,936 | 1,240 | `9532b81f4efbfcd384fdbc8547300bf64a8a84abc87684229739beb5101d8ddf` |
| KBOS | isd-KBOS-72509014739-2024.csv | 686,783 | 1,162 | `85fc7516fbcea88d0df90683063dcbd70a8ac971e13b76875cbf166669591223` |
| KCLT | isd-KCLT-72314013881-2024.csv | 758,836 | 1,269 | `3b17242cf1c989caea83b2a0fba7baf442ba8e80eab180d10ed27dc826453738` |
| KDCA | isd-KDCA-72405013743-2024.csv | 721,382 | 1,225 | `74caa643759a03e7d1bf21349be9bd5cb7f93d7ae2318b49254d013b7f73f340` |
| KDEN | isd-KDEN-72565003017-2024.csv | 629,421 | 1,084 | `b66fb2e700798eb106c1057fbc005d49bf13585b9ca0b221d945d2721f72fa14` |
| KDFW | isd-KDFW-72259003927-2024.csv | 627,261 | 1,093 | `a8067e4876bae1f063c905a8c9d58ba757a8e1c64b42ef914a3cecb5b7cb0ee2` |
| KLAS | isd-KLAS-72386023169-2024.csv | 588,995 | 1,086 | `31ca1b4a3616330015358851031bb269403083b9241177ba70c4b719b4d8bae8` |
| KLAX | isd-KLAX-72295023174-2024.csv | 704,952 | 1,262 | `487aceaaa628f76276b73f6ba8b20d526e1ce90c7e96aba98b6dfaff74282c39` |
| KLGA | isd-KLGA-72503014732-2024.csv | 665,210 | 1,125 | `309a34e0ef6a79df4112d4ef5b28492a4a4fb61c5f479f57c27cee9f6c2d079e` |
| KMCO | isd-KMCO-72205012815-2024.csv | 659,003 | 1,114 | `b8c6873235d41e0df12922197c87c4bb52972999e3004e91b6da7b0619d50e36` |
| KMSP | isd-KMSP-72658014922-2024.csv | 711,985 | 1,190 | `8c37963262fe7c91934b9f63b96a52c63d27a469862f771a8c30a4fd7370fbf7` |
| KORD | isd-KORD-72530094846-2024.csv | 693,232 | 1,147 | `98946ab2afa6d511fd7746179f311a3ebe52dbe0e2a01f304a047dbd5a3c3ca8` |
| KPHX | isd-KPHX-72278023183-2024.csv | 609,876 | 1,063 | `5c3694c1b7b3f4a30f3630ee5b1a51bce32310b2f2a0e3edd90e9ca6d84cea16` |
| KSEA | isd-KSEA-72793024233-2024.csv | 576,415 | 1,085 | `f7ca3163deba4d6349edf83179c3972d9c04de408ade6e34104cd783ab258e52` |
| KSFO | isd-KSFO-72494023234-2024.csv | 590,286 | 1,067 | `cc4b6ccf90537d85d507842ee82ac6d11b0e2443a2c9e868f31391f18d9e3c58` |

Totals: 17,212 observations, 11,156 station-hours, 271 thunderstorm station-hours.
Timestamps are UTC; the packed ISD strings carry tenths of °C (TMP/DEW), m/s (WND),
metres (VIS/CIG) and tenths of mm (AA1). Null rates at observation level: TMP 3.0 %, DEW 3.0 %, VIS 3.0 %,
CIG 14.9 %, AA1 26.0 % (missing sentinels 9999/999999 mapped to NULL). After the
hourly aggregation the star fact has 0 null temperatures, 0 null visibilities and 29
null precipitation hours.

Station identity: each panel airport maps to its own airport ASOS station; there is no
outstation in the panel. `isd-history.csv` is the authority for USAF/WBAN/ICAO/name/
coordinates; the UTC offset is a July 2024 civil fact (AZ no DST) recorded per station.

### BTS T-100 Domestic Segment

- Query: TranStats `DL_SelectFields.aspx?gnoyr_VQ=FIM` for **2024, July, All geography**
  ("T-100 Domestic Segment (U.S. Carriers)", all reporting U.S. carriers including
  regional affiliates). The zip is as downloaded before unzipping.
- Zip: 1,351,175 B, sha256 `203f13f3f23a49d7a4ffc7f2953383fa17a73a4f6a4c574b6f5b950fa5c60c50`.
- CSV: `T_T100D_SEGMENT_US_CARRIER_ONLY.csv`, 10,530,617 B, 38,032 data rows,
  sha256 `bcdca57b33ce5e05c48efc4e4e5e3eb638a82204fcb913967b5828bedb78ac4c`.
- 104 carriers, 958 origin airports, 949 destinations. July totals: 790,376
  departures performed, 94,367,355 seats, 79,510,743 passengers, 28,331,667
  aircraft-miles, 83,457,362 air-minutes. No nulls in seats, passengers or aircraft type.
- Grain: carrier × origin × destination × aircraft type × service class, monthly. Carrier
  keys are the DOT `AIRLINE_ID` and the two-letter `CARRIER`; airport keys are the DOT
  `ORIGIN/DEST_AIRPORT_ID`. The segment/market distinction matters: T-100 Segment is
  what operated between an airport pair, while BTS On-Time is one row per scheduled
  flight.

## 3. Licence and attribution

- NOAA ISD/ASOS: U.S. Government work, public domain (NOAA NCEI Integrated Surface
  Database, Global Hourly). Attribution: NOAA National Centers for Environmental
  Information, ISD.
- BTS T-100 and On-Time Performance: U.S. Department of Transportation, Bureau of
  Transportation Statistics, public data. Attribution: BTS TranStats, Air Carrier
  Statistics (Form 41 Traffic).

## 4. Integrity

`artifacts/data-files.json` lists 34 files (15 annual station files, 15 July extracts,
the T-100 zip and CSV, and the two manifests) with byte size and SHA-256. No file was
edited after download; the July extracts are byte-for-byte subsets of the annual files.
The raw product (`source/raw-multisource.duckdb`) loads those columns as published
strings and adds no derived value.

## 5. Why this panel satisfies the gate

- Every panel airport appears in all three sources: BTS flights, NOAA hourly, T-100.
- The three key systems genuinely disagree: flights use IATA + DOT airport id + local
  time; T-100 uses DOT airport id + carrier DOT id + airline code; NOAA uses
  USAF/WBAN station id + UTC. A raw analyst must build all three bridges; the star
  carries them.
- Weather coverage never falls below 99.6 % of hours, so a null-weather row is a data
  fact, not a panel gap.
## 6. Local-time note

The NOAA extract is a UTC-month slice (2024-07-01T00:00Z to 2024-07-31T23:5xZ), which is
what the published station-month files contain. After conversion to station-local civil
time, a station observes 739 (CDT), 740 (EDT) or 741 (PDT/MST) hours whose local date is
in July. The star keeps both UTC and local keys; every question and every gold answer
uses in-fact denominators, so the boundary does not bias a rate. `fct_hourly_weather` has
11,156 rows; the tallest possible is 15 × 744 = 11,160, and the 4 missing rows are
genuine gaps in the LAS (3) and SFO (1) station feeds.
