# Harvest Tracker

**Software that runs Hemja Agro, a cold-storage business in Nepal: bookkeeping you can do by talking to it in English or Nepali, sell-or-hold advice from market prices, cold-room monitoring, and season planning.**

I run Hemja Agro Private Limited in Hemja, Kaski. We store seed potatoes and apples in five 200 MT cold chambers (1,000 MT in total), trade our own stock, and rent storage space to 700+ farmers a year. 

## Try it

**▶ Live demo: https://hemja-agro-harvest-tracker.onrender.com**. No sign-in needed. It runs on a free server that sleeps when idle, so the first visit can take about a minute to wake up.

**Or run your own copy:** [![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/SafalThapa17/hemja-agro-harvest-tracker?quickstart=1). Sign in, wait about 2 minutes, and the app opens in your browser.

The demo uses made-up records, so add, edit and delete freely: it resets every few hours. Good things to try:
- Press **/** and type *"Sold 20 sacks red potato to Kalimati Wholesale Traders at 45, on credit"* or *"भीम सापकोटाले बीस बोरा निकाले, दस हजार तिरे"* (Bhim Sapkota took out twenty sacks, paid ten thousand).
- Open **Cold Rooms**: Chamber 2 is developing rot. Then see how **When to Sell** changes its advice for that room.
- Ask *"who owes us rent?"* and open **How I found this**.

![Dashboard with the daily brief](docs/screenshots/dashboard.png)

---

## The problems it solves

| Problem in the business | What the app does |
|---|---|
| Every morning I have to work out what matters across stock, money owed, bills and the rooms | **What to do today** ranks every action from every part of the app into *Act now / Today / This week* |
| Deciding whether to sell now or hold stock for a better price is guesswork | **When to Sell** forecasts Kalimati wholesale prices 1–4 weeks ahead and says whether holding is likely to pay after weight loss and costs, with a tested track record |
| Rot is found too late, after it has spread through a stack | **Cold Rooms** watches temperature, humidity, CO₂, ethylene and rot gases, and overrides the price advice when stock is at risk |
| Typing records into forms is slow, so records get skipped, especially by staff in the store | **Just tell it**: type or say "भीम सापकोटाले २० बोरा निकाले, १०००० तिरे" and the right form opens already filled in, ready to check and save |
| Answering simple questions ("who owes us rent?") means digging through ledgers | **Ask**: questions in English or Nepali are answered straight from the records, showing every query used |
| Planning next season (how many farmer sacks to accept, how much to buy) is done on paper | **Season Planner** projects occupancy, room allocation, electricity and profit month by month from past seasons |
| Typing up electricity bills | **Bill reader**: upload an NEA bill PDF or photo and Claude fills in the form *(built; needs an Anthropic API key)* |

Plus the basics the business runs on: purchases, sales (cash and credit), farmer storage intake and withdrawals with rent, expenses, wages, losses, electricity, and profit and cash-flow reports.

### Where AI is used, and what kind

| Feature | Technique | Runs without internet or a paid account? | Status |
|---|---|---|---|
| Just tell it | Claude (structured output) for free-form sentences, plus a built-in English/Nepali reader; browser speech recognition for voice | Built-in reader: yes. Claude and voice: no | Working; Claude switches on with an API key |
| When to Sell | Gradient-boosted quantile regression on 13 years of prices, walk-forward backtested | Yes | Working |
| Cold Rooms | Rules from published storage guidance, plus trend detection | Yes | Working on simulated sensors |
| What to do today | Ranks signals from every other feature | Yes | Working |
| Season Planner | Projections from past seasons; electricity model fitted on past bills | Yes | Working |
| Ask | Built-in question reader over read-only SQL; Claude version with SQL tools | Built-in: yes | Built-in working; Claude version ready for an API key |
| Bill reader | Claude reads NEA bill PDFs and photos | No | Ready for an API key |

AI is used where it fits: language models handle messy human input (sentences, voice, scanned bills), statistics handle the money decisions, and every number is still checked by a person or shown with its track record.

---

## Features

### Just tell it: entries by voice or text
![Just tell it](docs/screenshots/just-tell-it.png)

Press **/** (or the green button at the top of any page) and type or speak one sentence in English or Nepali, the way you'd tell a colleague. Some examples:
- *"Sold 20 sacks red potato to Kalimati Wholesale Traders at 45, on credit"*
- *"Spent 4500 on diesel for the generator yesterday"*
- *"भीम सापकोटाले २० बोरा निकाले, १०००० तिरे"* (Bhim Sapkota took out 20 sacks and paid Rs. 10,000)

How it works:
- **Reads the sentence:** works out the record type (sale, purchase, expense, loss, wage, storage intake or withdrawal), the product, quantity (sacks, kg, MT, quintal), price, payment method and date (including "yesterday" or "हिजो"). Names are matched against your records, including names written in Nepali.
- **Fills the form, saves nothing:** it opens the app's normal form with the filled-in fields highlighted, so a person always checks the entry and the usual rules apply (stock, rent calculation, new customers).
- **Two ways to read:**
  - Claude with structured output, for free-form and mixed-language sentences and nicknames.
  - A built-in reader that works offline for common phrasings.

  If Claude isn't available, the result says so and the built-in reader is used.
- **Voice:** a microphone button with an English / नेपाली switch. It uses the browser's own speech recognition (Chrome or Edge), and the browser sends the audio to its speech service.
- **Demo link:** `http://127.0.0.1:5001/?tell=Sold 20 sacks red potato at 45` opens the window with that sentence already read.

### What to do today
A ranked list built from cold-room alerts (one per room, even when a room holds two products), the sell forecast, unpaid rent, unpaid credit sales, bills due, whether this month's income covers fixed costs, low stock and stale market data. Each item links to the page where you act on it. If one source fails, the rest still show.

### When to Sell: price forecasts with an honest track record
![When to Sell](docs/screenshots/when-to-sell.png)

- **Data:** 280,000+ daily Kalimati market prices from 2013 to today. 2013–2023 comes from an archive; recent years are scraped from kalimatimarket.gov.np, and each page's printed date is checked against the date requested.
- **Model:** gradient-boosted quantile regression (scikit-learn), pooled across products, predicting the 10th–90th percentile price move 7, 14, 21 and 28 days ahead from recent price movement and the time of year.
- **Decision:** holding gain = expected future price × (1 − weight loss) − storage and interest costs − today's price. The app advises **hold** only when the gain beats a minimum *and* there's at least a 60% chance holding beats selling today.
- **Second opinion:** every product also shows what the last 3 years' price moves suggest, with how that simple rule did in testing.
- **Quality override:** if a room's sensors show a problem, that room's advice becomes *inspect and sell*, whatever the price forecast says.

### Cold Rooms: what to measure, and why
![Cold Rooms](docs/screenshots/cold-rooms.png)

Target ranges come from published post-harvest guidance:

| Reading | Seed potato | Apple (Fuji) | Sources |
|---|---|---|---|
| Temperature | 2.8–4.4 °C | −1 to 1.5 °C | UC IPM, Univ. of Idaho, UC Davis |
| Humidity | 90–96 % | 90–96 % | FAO, AAFC, UC Davis |
| CO₂ | below 5,000 ppm | below 5,000 ppm | AHDB (potato stores 3,000–5,000 ppm); UC Davis (Fuji browning above 0.5%) |
| Ethylene | below 1 ppm | below 1 ppm | Set by me: sources say "keep as low as possible" |
| Rot gases (VOCs) | below 5 ppm | below 5 ppm | Set by me: Warwick and AHDB research shows gas sensors detect soft rot before it is visible |

Each room is rated **Good / Watch / Act** on the median of the last 2 hours, so a defrost-cycle spike doesn't raise an alarm. CO₂, rot gases or ethylene doubling in 3 days counts as *Watch* even inside the range. Room stock is worked out from the inventory and farmer-storage records. Potatoes and apples are never placed in the same room, because apples give off ethylene.

> **There are no physical sensors yet.** Readings are simulated, with two staged problems (early rot in Chamber 2, ethylene build-up in Chamber 5), and the page says so. Real sensors can post to `POST /monitor/api/readings` and nothing else needs to change.

### Ask your business
![Ask](docs/screenshots/ask.png)

A chatbot built into the app that works out the topic, product, room and time period from a question in English or Nepali, runs the matching read-only queries, and shows them under "How I found this". It runs locally at no cost. It answers only the question types it was built for and says so otherwise; it is not a language model. A Claude-based version (`assistant.py`, read-only SQL tools, phone numbers hidden) is written and can be switched on once there is an API key.

### Season Planner
![Season Planner](docs/screenshots/season-planner.png)

Projects next season from past seasons:
- **When stock comes and goes:** farmer intake and withdrawal months, and buying and selling months, follow past seasons.
- **Sale prices:** Kalimati's 3-year average for the months we usually sell, times the share of Kalimati we actually get.
- **Weight loss:** from the usual time in store.
- **Electricity:** a model fitted on past bills against how full the rooms were each month (explains 73% of the month-to-month variation on the demo data).

It shows occupancy month by month, which chamber holds what, room for more farmers, and expected profit with a "prices 15% lower" scenario. It warns about over-capacity, mixing apples and potatoes, and products expected to lose money.

---

## Results: how good is the price forecast?

Walk-forward backtest, 2020–2026: each year is predicted by a model trained only on earlier years.

**Forecast error, 28 days ahead (Rs./kg, lower is better):**

| Product | Model | Assume no change | Copy last 3 years | Direction right on big moves |
|---|---|---|---|---|
| Potato Red | **5.90** | 8.11 | 6.12 | 90 % |
| Potato White | **5.71** | 7.13 | 6.37 | 85 % |
| Apple (Fuji) | 20.61 | **15.95** | 23.77 | 50 % |
| Apple (Local) | 26.46 | **20.92** | 33.00 | 52 % |

**Earnings per kg per week from following each sell/hold rule (weekly decisions, after weight loss and costs):**

| Product | Model | Copy last 3 years | Always hold 4 weeks | Perfect hindsight |
|---|---|---|---|---|
| Potato Red | +1.03 | **+2.03** | −1.91 | +4.37 |
| Potato White | **+0.62** | +0.20 | −3.27 | +3.49 |
| Apple (Fuji) | −0.80 | −2.52 | −6.82 | +9.47 |

What this means:
- **Potatoes:** the model is about 20–27% more accurate than assuming the price won't change, and calls the direction of big moves right 85–90% of the time.
- **Selling decisions:** for Potato Red, the simple "copy the last 3 years" rule actually earned more than the model in this test. That's why the app shows both side by side instead of hiding the simpler rule.
- **Apples:** the model is worse than "no change", so the app shows **no signal** for apples instead of advice it can't back up.
- **Price ranges:** the 80% ranges contain the real price about 92% of the time, so they are wider than they need to be. That's safe, but there's room to improve.

---

## How it fits together

```mermaid
flowchart LR
    subgraph Inputs
      K[Kalimati daily prices<br/>scraper + 2013–23 archive]
      S[Cold-room sensors<br/>simulated for now]
      R[Daily records<br/>purchases, sales, storage,<br/>expenses, wages, bills]
    end
    K --> PM[Price model<br/>quantile forecasts + backtest]
    S --> SM[Room condition<br/>Good / Watch / Act]
    R --> DB[(SQLite)]
    PM --> SELL[When to Sell<br/>per-room advice]
    SM --> SELL
    DB --> SELL
    SELL --> BRIEF[What to do today]
    SM --> BRIEF
    DB --> BRIEF
    DB --> ASK[Ask: built-in chatbot]
    V[Sentence or voice<br/>English / Nepali] --> QE[Just tell it<br/>Claude or built-in reader]
    DB --> QE
    QE --> FORM[Pre-filled form<br/>person checks and saves]
    FORM --> DB
    DB --> PLAN[Season Planner]
    K --> PLAN
```

- **Stack:** Python 3.12, Flask, SQLite (no ORM), Chart.js, scikit-learn, pandas, the Anthropic SDK (bill reader, Claude assistant, Just tell it) and the browser's Web Speech API for voice.
- **Runs:** locally on one computer at the business; there is no cloud dependency for day-to-day use.

---

## Decisions and trade-offs

- **Gradient boosting, not a language model, for prices.** Selling a season's stock is a numbers decision with years of data behind it. A model that can be backtested and shows its uncertainty is more trustworthy than generated text.
- **Show where it fails.** The page publishes the backtest, the "no change" comparison and the simpler rule that sometimes wins. Apples get "no signal" rather than advice that doesn't beat a naive guess.
- **Quality beats price.** A falling-price forecast can be wrong; rotting stock always gets worse. Sensor alerts override hold advice.
- **Simulated sensors, real interface.** Hardware takes time to install. The rest of the system (thresholds, alerts, advice, API) is built and tested now with simulated readings that are labelled on every page.
- **AI fills in the form; a person saves it.** Quick entry never writes to the books by itself. Speech and language understanding make mistakes, and a wrong number in a ledger is worse than a slow one, so the AI does the typing and a person does the checking.
- **A built-in chatbot first, Claude second.** The built-in bot is instant, free, works offline and can't make up numbers. The Claude version can answer anything but needs a paid account and internet. Both can only read the database (enforced by SQLite itself), and phone numbers are never sent to Claude.
- **A separate demo database.** `data/demo.db` holds two made-up seasons for presentations, built with the app's own save functions so stock and dues follow the same rules. Every page shows a "Demo data" strip. Real records are in a separate file the demo never writes to.
- **Nepali context.** Bikram Sambat dates (switchable), NEA billing months, Kalimati's Nepali product names mapped to English, Nepali questions in Ask, and Nepali sentences, digits and names (राम थापाले → Ram Thapa) in Just tell it.

## Limitations and next steps

- Install real sensors (CO₂, ethylene and VOC sensors with temperature and humidity) and connect them to the existing API.
- The apple forecasts need other inputs, such as Indian and Chinese import volumes and festival calendars, before they beat "no change".
- Narrow the forecast ranges: they are currently wider than needed.
- Switch on Claude (one API key) for Ask, the bill reader and Just tell it. Without it, the built-in reader only handles common phrasings: a nickname like "Ram dai" becomes a new customer called "Ram" instead of an existing one.
- Voice input needs internet and hasn't been tested with store staff yet, so how well it recognises Nepali speech is still unknown.
- The planner doesn't yet include interest on money tied up in stock or price swings within a season.
- Add a login and HTTPS before running it anywhere but the local computer.

---

## Running it

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python app.py                 # real records: data/harvest.db
```
Then open http://127.0.0.1:5001. With no records yet, the app starts empty.

- **Public demo locally** (what the live link and Codespaces run): `HARVEST_PUBLIC=1 python app.py`. It unpacks `demo_data/demo.db.gz` (made-up records plus real Kalimati prices) into a temporary file and resets it every 6 hours. Claude features, price downloads and backup restore are switched off.
- **Demo data for presentations:** `python seed_demo.py`, then `./run_demo.sh` (or `HARVEST_DB=demo python app.py`). `python deploy/build_public_demo.py` refreshes the public bundle from it; it refuses to build if any name from the real records appears.
- **Market prices:** `python market_data.py update` fetches recent Kalimati days; `python market_data.py backfill 2023-09-01 2026-12-13` fetches a range.
- **Price model:** `python price_model.py train` and `python price_model.py evaluate`.
- **Bill reader / Claude assistant / Claude in "Just tell it":** need an Anthropic API key (`ant auth login`, or set `ANTHROPIC_API_KEY`).
- **Real sensors:** set `HARVEST_SENSOR_KEY` and send it as an `X-Sensor-Key` header to `POST /monitor/api/readings`.
- **Hosting:** the `Dockerfile` runs the public demo. `render.yaml` deploys it to Render's free tier, and `.devcontainer/` sets up Codespaces. (`deploy/push_to_hf.py` does the same for a Hugging Face Space, which needs a PRO account for Docker apps.)
- **Dates in the public demo:** on each reset the made-up records are moved forward so they end today. Kalimati prices are real market data and keep their true dates, marked as a demo snapshot.

The real business database is never in this repository. What is included: the made-up demo database (`demo_data/`) and the trained price models (`models/price/`, pinned to the library versions in `requirements.txt`). The 2013–2023 price archive came from an earlier project of mine; `backfill` can rebuild recent years from the Kalimati website.

## Project layout

```
app.py              Flask app, registers all pages
database.py         All bookkeeping tables and queries
market_data.py      Kalimati scraper and price archive
price_model.py      Forecasts, calibration, sell/hold rule, backtest
storage_monitor.py  Sensor readings, target ranges, room condition, room stock
daily_brief.py      "What to do today"
planner.py          Season planner
local_bot.py        Built-in "Ask" chatbot
quick_entry.py      "Just tell it": sentence → filled-in form (Claude or built-in)
assistant.py        Claude-based assistant (optional)
bill_reader.py      Claude reads NEA bills (optional)
seed_demo.py        Builds the demo database
db_path.py          Which database to use; public demo mode and its resets
deploy/             Public demo bundle builder, Hugging Face upload
demo_data/          Made-up demo database (compressed) for the public demo
models/price/       Trained forecast models and backtest results
routes/, templates/, static/   Pages
```

## Credits

- **Price data:** Kalimati Fruits and Vegetable Market Development Board.
- **Storage guidance:** UC Davis Postharvest Center, UC IPM, University of Idaho Extension, FAO, Agriculture and Agri-Food Canada, AHDB, University of Maryland Extension, University of Warwick.
- **Built with:** [Claude Code](https://claude.com/claude-code), as a pair programmer.
