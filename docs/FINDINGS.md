# Findings: Bay Wheels, November 2025 to October 2026

Every number here is produced by `make results` and can be found in
[results/RESULTS.md](results/RESULTS.md) (CSV per table in the same folder). Data: 12 Lyft
monthly trip files, the GBFS station feed as of 3 December 2026, and Open-Meteo hourly weather
for San Francisco, Oakland and San Jose.

## 1. Coverage and data quality

| | |
|---|---|
| Raw trip rows | 5,982,216 in 12 files, no file rejected, no unreadable CSV lines |
| Valid trips | 5,872,140 |
| Quarantined | 110,076 (1.84%), every row with a reason code |
| Complete days | 365 (2025-11-01 to 2026-10-31) |
| Stations | 665 physical stations; 45 renamed during the year |

- **Sub-minute trips are almost all of the rejects.** 108,275 rows (1.81% of all rows) last under
  60 seconds: undocking and re-docking straight away. Trips over 24 hours add 1,710. No row had a
  missing id or an unreadable timestamp, so no file came near the quality gate.
- **Re-delivered trips exist.** 32 trips from the April file appear again in the May file. The
  load keeps the April copy, so they are counted once.
- **The timestamps are local wall-clock time.** On 8 March 2026 (clocks jump from 02:00 to 03:00)
  there are zero trip starts between 02:00 and 03:00, against 115 in that hour a week later. On
  2 November 2025 (01:00 happens twice) the 01:00 hour has 290 starts against 143 a week later.
  All 41 trips with a non-positive duration started on 2 November: they cross the repeated hour.
  Durations around a clock change are off by an hour, and analyses at hourly grain should not
  trust those two nights.
- **Station history matters.** 163,747 trips (2.8%) were recorded under a station name that is no
  longer current. The type 2 station dimension keeps them on the right version.
- **Capacity coverage is 97%.** 620 stations match GBFS on `short_name`. 27 more match only by name,
  and all 27 are "VIRTUAL STATION" entries (event and park drop zones without physical docks). 18
  stations are not in today's feed; their targets are left empty instead of guessed.

## 2. Demand

- **Ridership grew steadily.** Average trips per day rose from 12,600 in November 2025 to 21,483 in
  October 2026 (+70%), with a dip to 9,087 in December.
- **The system is overwhelmingly electric and member-driven.** 81% of trips are on e-bikes and 77%
  are by members. Members ride shorter trips (median 8.8 minutes vs 11.2 for casual riders);
  e-bike share is the same for both (81%).
- **It is a San Francisco system.** 89.5% of trips start in San Francisco, 8.0% in the East Bay and
  2.5% in San Jose.
- **Commute peak on weekdays, afternoon peak on weekends.** Weekday starts peak at 17:00 and
  weekend starts at 15:00. A weekday averages 16,952 trips and a weekend or holiday day 14,233.
- **Rain cuts trip starts by more than half.** Comparing rain hours with dry hours at the same
  region, day type and hour of day, starts fall 55.5% overall (San Francisco −55.9%, East Bay −54.2%,
  San Jose −44.1%) across 1,170 rain hours. The same method recovers the planted −50% on the
  synthetic sample, so it is not an artefact of the comparison.

## 3. Rebalancing

**Where bikes pile up and where they run out.** On weekdays, 68 stations drain (median daily net
flow at or below −3 bikes) and 54 fill. The extremes are all in San Francisco and form a clear
pattern:

| Drains (bikes lost per weekday) | | Fills (bikes gained per weekday) | |
|---|---|---|---|
| Haight St at Lyon St | −26.5 | Natoma St at 1st St | +20 |
| Page St at Masonic Ave | −17 | Minna St at 1st St | +18.5 |
| Lyon St at Fell St | −17 | Mechanics Monument Plaza | +18.5 |
| Bush St at Leavenworth St | −16.5 | SF Caltrain Station, Townsend St | +16.5 |
| Leavenworth St at Broadway | −16 | Montgomery St BART | +14.5 |

The draining stations are on the hills of the Haight, the Panhandle and Nob / Russian Hill; the
filling ones are around the Transbay Terminal, Caltrain and BART in SoMa and the Financial
District. This fits riders going downhill to downtown and transit and getting home another way.
That is an interpretation; the data shows only the flows.

**No start level can fix some stations.** For 124 of 647 stations with known capacity (119 of them
in San Francisco), the bikes needed to survive an 80th-percentile weekday plus the free docks
needed exceed the dock count. Haight St at Lyon St needs 42 bikes at the start of a bad weekday
and has 27 docks. Those stations need a mid-day visit whatever the overnight plan does.

**Backtest.** Start-of-day targets were fit on 8 weeks (9 August to 3 October 2026) and scored on
the following 4 weeks (4 to 31 October), 17,956 station-days:

| Policy | Station-days that run empty or full | Bikes to move mid-day |
|---|---|---|
| Start every station half full | 22.7% | 35,000 |
| **Fitted targets** | **15.6%** | **13,876 (−60%)** |
| Perfect foresight (lower bound) | 5.3% | 6,390 (−82%) |

The fitted targets remove 60% of the mid-day moves that a half-full start would need, out of
sample. The gap to perfect foresight (13,876 vs 6,390 bikes) is the room left for a day-ahead
demand forecast.

## 4. Text-to-SQL

40 questions with gold SQL ([eval/questions.yml](../eval/questions.yml)), run on this warehouse
with local models through Ollama. Full runs: [results/TEXT2SQL_RUNS.md](results/TEXT2SQL_RUNS.md).

| Model | Config | Strict | 95% CI | Lenient | Easy | Medium | Hard | SQL ran | Median latency |
|---|---|---|---|---|---|---|---|---|---|
| Qwen2.5-Coder 7B | docs + examples | **57.5%** | 42–71% | **65.0%** | 60.0% | 68.8% | 33.3% | 92.5% | 4.7 s |
| Qwen2.5-Coder 3B | docs + examples | 40.0% | 26–55% | 42.5% | 53.3% | 43.8% | 11.1% | 70.0% | 2.7 s |
| Qwen2.5-Coder 3B | no column docs | 40.0% | 26–55% | 42.5% | 60.0% | 37.5% | 11.1% | 70.0% | 2.3 s |
| Qwen2.5-Coder 3B | no worked examples | 32.5% | 20–48% | 37.5% | 40.0% | 31.2% | 22.2% | 70.0% | 3.2 s |

- **Read these with their error bars.** With 40 questions the 95% interval on a single score is
  about ±15 points (7B: 42–71%; 3B: 26–55%), and paired comparisons need several questions to
  flip before they mean anything.
- **7B beats 3B, borderline significant.** On the same questions, 7B gets 9 right that 3B
  misses and 3B gets 2 that 7B misses (exact McNemar p = 0.065). 7B also writes SQL that runs
  far more often (92.5% vs 70%). Both run on an 8 GB laptop.
- **The ablations do not show a measurable effect at 3B.** Removing worked examples costs 3
  questions net (p = 0.45) and removing column descriptions costs none (p = 1.0). The 3B
  model's errors are structural (invented columns, wrong table grain), so this is plausible,
  but this benchmark is too small to claim it. A larger question set is the fix.
- **What the 7B model still gets wrong is the modelling, not the SQL.** It counts station
  *versions* instead of stations (forgetting `is_current` on the type 2 dimension), counts rows
  of the zero-filled station-hour grid instead of trips, treats the integer `date_key`
  (yyyymmdd) as a date, and reports a reduction as a negative number. Those point at the next
  changes: a current-stations view, and real date columns next to every integer date key.
- **The guard does not cost accuracy.** Across all four runs, every remaining failure is a
  binder, catalog or type error from DuckDB or a wrong result; none is a guard rejection.

The prompt was frozen before these four runs; the benchmark was not used for tuning beyond the
two generic rules described in [DESIGN.md](DESIGN.md) §10.

## 5. Caveats

- Demand is censored: an empty station records no departures, so the stations that run out most
  often look less busy than they are, and their targets are conservative.
- "Start half full" is a naive baseline, not Lyft's actual practice, which is not public. The
  60% is the gain over that baseline; against perfect foresight the fitted targets close
  74% of the gap ((35,000 − 13,876) / (35,000 − 6,390)).
- Capacity is today's GBFS value applied to the whole year.
- Planning is at hourly resolution and covers start-of-day levels only, not truck routes.
- The daily trips-vs-temperature correlation (0.61 on weekdays) mixes weather with season and
  ridership growth; the rain estimate above is the controlled one.

## 6. Next

- Day-ahead station-hour forecast (weather, calendar, recent trend) in place of the trailing
  8-week profile, measured on the same backtest.
- A `core.current_station` view and real date columns beside the integer keys, then re-run the
  Text-to-SQL benchmark to measure whether they remove the 7B model's main error classes.
- Pair draining and filling stations into rebalancing routes.
- Handle the clock-change nights explicitly instead of quarantining the negative durations.
