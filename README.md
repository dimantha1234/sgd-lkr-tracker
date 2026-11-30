# SGD → LKR tracker (Sampath Bank)

A free, self-updating chart of Sampath Bank's SGD T/T buying rate. GitHub Actions
collects a reading three times each weekday and saves it to `data/rates.json`;
GitHub Pages shows the chart.

## Setup (about 10 minutes)

1. **Create a public repo** (e.g. `sgd-lkr-tracker`) and upload everything in this
   folder, keeping the structure — including the hidden `.github/workflows` folder.
2. **Add your API key.** Settings → Secrets and variables → Actions → *New repository secret*:
   - `ALLRATESTODAY_API_KEY` — your free key from allratestoday.com
   - `SAMPATH_URL` *(optional)* — Sampath's own JSON endpoint, if you found it in
     DevTools (Network → Fetch/XHR on Sampath's exchange-rates page). It's tried first,
     and it doesn't use up your AllRatesToday quota.
3. **Allow the workflow to save data.** Settings → Actions → General → Workflow
   permissions → *Read and write permissions* → Save.
4. **First run with history.** Actions tab → *Update rates* → *Run workflow*, and enter
   `180` in the backfill box. This loads six months of mid-market history so the chart
   has context immediately.
5. **Turn on the website.** Settings → Pages → Source: *Deploy from a branch* →
   `main` / `(root)`. Your chart will be at
   `https://<your-username>.github.io/sgd-lkr-tracker/`.

## Optional: Telegram alert when your target rate is reached

1. In Telegram, message **@BotFather**, send `/newbot`, and copy the token.
2. Send any message to your new bot, then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
3. Add secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
4. Under the *Variables* tab, add `TARGET_RATE` (e.g. `256`) and `AMOUNT` (e.g. `850`).

You'll get at most one alert per 20 hours while the rate is at or above your target.

## How it works

| File | Job |
| --- | --- |
| `scripts/fetch_rates.py` | Gets Sampath's T/T buying/selling rate and the mid-market rate, appends a row |
| `scripts/seed_history.py` | One-time backfill of daily mid-market history |
| `.github/workflows/update-rates.yml` | Runs the fetcher weekdays at 10:00, 13:00, 16:00 SL time |
| `index.html` | The chart page; reads `data/rates.json` |

Older history is mid-market only (no free source keeps Sampath's past rates). Once real
Sampath readings arrive, the page measures the bank's typical gap below mid-market and
draws a dotted "estimated Sampath" line for the backfilled period.

## Notes

- **Quota:** 3 runs × ~22 weekdays ≈ 66 AllRatesToday calls a month. To change the
  schedule, edit the `cron` line (it's in UTC; Sri Lanka is UTC+5:30).
- **If no Sampath rate is saved**, open the latest run in the Actions tab. The log
  prints the raw API response, so you can see what came back.
- GitHub can delay scheduled runs by several minutes, and pauses schedules on repos
  with no activity for 60 days. The bot's own commits normally keep it active.
- **Preview locally:** `python -m http.server` in this folder, then open
  `http://localhost:8000`.
