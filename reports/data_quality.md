# Data-quality report

- Created (UTC): 2026-12-07T11:02:04+00:00  
- Git commit: `80116602467cb242c75e2098317decb24049f18c`  
- Provider: yfinance; data through 2026-12-07  
- Universe: survivorship-biased (current NIFTY 50 constituents, not point-in-time)  
- Tickers stored: 53 of 53

## Missing symbols

None.

## Issue counts

| check | count |
|---|---|
| gap | 243 |
| large_move | 3 |
| large_move_explained | 7 |
| off_calendar_date | 458 |
| zero_volume_filler | 65 |

Reviewed event days and dropped bars are listed in `config/data_events.csv`.

## Unexplained moves over the threshold

| ticker | date | detail |
|---|---|---|
| ADANIENT.NS | 2019-05-20 | adjusted move +27.4% |
| SBIN.NS | 2017-10-25 | adjusted move +27.7% |
| TMPV.NS | 2019-10-29 | adjusted move +35.9% |

## Per-ticker coverage

| ticker | first | last | rows | issues |
|---|---|---|---|---|
| ADANIENT.NS | 2015-01-01 | 2026-12-07 | 2935 | 18 |
| ADANIPORTS.NS | 2015-01-01 | 2026-12-07 | 2934 | 16 |
| APOLLOHOSP.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| ASIANPAINT.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| AXISBANK.NS | 2015-01-01 | 2026-12-07 | 2935 | 15 |
| BAJAJ-AUTO.NS | 2015-01-01 | 2026-12-07 | 2934 | 16 |
| BAJAJFINSV.NS | 2015-01-01 | 2026-12-07 | 2935 | 15 |
| BAJFINANCE.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| BEL.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| BHARTIARTL.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| BSE.NS | 2017-02-03 | 2026-12-07 | 2420 | 14 |
| CIPLA.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| COALINDIA.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| DRREDDY.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| EICHERMOT.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| ETERNAL.NS | 2021-07-23 | 2026-12-07 | 1319 | 14 |
| GRASIM.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| HCLTECH.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| HDFCBANK.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| HDFCLIFE.NS | 2017-11-17 | 2026-12-07 | 2226 | 13 |
| HINDALCO.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| HINDUNILVR.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| ICICIBANK.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| INDIGO.NS | 2015-11-10 | 2026-12-07 | 2723 | 14 |
| INFY.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| ITC.NS | 2015-01-01 | 2026-12-07 | 2936 | 12 |
| JIOFIN.NS | 2023-08-21 | 2026-12-07 | 808 | 8 |
| JSWSTEEL.NS | 2015-01-01 | 2026-12-07 | 2933 | 18 |
| KOTAKBANK.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| LT.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| M&M.NS | 2015-01-01 | 2026-12-07 | 2934 | 16 |
| MARUTI.NS | 2015-01-01 | 2026-12-07 | 2934 | 16 |
| MAXHEALTH.NS | 2020-08-21 | 2026-12-07 | 1550 | 9 |
| NESTLEIND.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| NIFTYBEES.NS | 2015-01-01 | 2026-12-07 | 2932 | 18 |
| NTPC.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| ONGC.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| POWERGRID.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| RELIANCE.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| SBILIFE.NS | 2017-10-03 | 2026-12-07 | 2257 | 14 |
| SBIN.NS | 2015-01-01 | 2026-12-07 | 2935 | 15 |
| SHRIRAMFIN.NS | 2015-01-01 | 2026-12-07 | 2930 | 24 |
| SUNPHARMA.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| TATACONSUM.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| TATASTEEL.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| TCS.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| TECHM.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| TITAN.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| TMPV.NS | 2015-01-01 | 2026-12-07 | 2935 | 16 |
| TRENT.NS | 2015-01-01 | 2026-12-07 | 2935 | 15 |
| ULTRACEMCO.NS | 2015-01-01 | 2026-12-07 | 2935 | 14 |
| ^INDIAVIX | 2015-01-01 | 2026-12-07 | 2919 | 26 |
| ^NSEI | 2015-01-02 | 2026-12-07 | 2930 | 14 |
