# Pugh Stocks

Phone app (home-screen PWA) showing market and fund performance: Dow, S&P 500, Nasdaq, and every
fund held in Stephen's, Steph's, HHH's and the kids' accounts, over 1D / 1W / 1M / 3M / 6M / 1Y / 3Y / 5Y.

**Prices only. No balances, share counts, or account numbers are stored anywhere in this app or repo
(the repo is public).**

- Live: https://pepelespokane.github.io/pugh-stocks/
- Repo: github.com/pepelespokane/pugh-stocks
- Local: `C:\Users\sfpug\Projects\personal\PughStocks\`

## How it works
- `holdings.json` lists which funds sit in which account (tickers and labels only).
- `scripts/fetch_prices.py` (stdlib Python) pulls 5 years of daily prices from Yahoo Finance and writes
  `data/prices.json` with returns for every period.
- GitHub Actions (`.github/workflows/update-prices.yml`) runs it every 30 min during market hours, twice in
  the evening for mutual fund prices, then deploys to GitHub Pages. The late-evening run commits the data
  file so the schedule stays active.
- Fund returns use adjusted close (dividends reinvested). Index returns are price only.
- Year-end payouts: when a mutual fund drops >4% on a day it trails the S&P by >6 points, the script treats
  it as an unrecorded distribution and back-adjusts (Yahoo is often days late on December payouts).
  Flagged funds show a note in their detail view.

## Proxies
- Steph 401(k): the plan holds the collective-trust version of Vanguard Target 2050; tracked with VFIFX.
- Elle and Nora 529s: Vanguard Ohio Target Enrollment portfolios have no public ticker; shown with VFORX
  (Vanguard Target Retirement 2040) as the closest public fund.
- TIAA Traditional: fixed guaranteed rate, no market price.

## Changing funds
Edit `holdings.json`, commit and push. The push triggers a fresh price run and deploy.
To-do: add the Solo 401(k) funds once the 2026 contribution is invested.

## Install on a phone
Open the live URL in Safari, Share, Add to Home Screen. After an update, fully close and reopen the app.
Bump `CACHE_NAME` in `service-worker.js` when changing index.html.
