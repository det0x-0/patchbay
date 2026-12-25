# Patchbay

Ask a question in plain English. Patchbay chooses the right free public APIs, calls them live, writes a short answer, and shows the proof for every sentence.

It is built on the community list [public-apis](https://github.com/public-apis/public-apis).

![Patchbay](docs/screenshot.png)

*The data in this picture is real. The sentences come from a test stand-in, not from an AI model. The yellow number is a real catch: the points of the story had changed between two calls.*

## Install (Windows PowerShell)

You need Python 3.11 or newer. Node.js is needed only to change the interface, because the built interface is included.

```powershell
cd patchbay
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

If PowerShell refuses `Activate.ps1`, run `Set-ExecutionPolicy -Scope Process Bypass` first. It applies to this window only.

In `.env`, replace `your_existing_omniroute_api_key` with your OmniRoute key and save. The public APIs need no key. Then check everything, with real calls to all nine APIs and to the AI:

```powershell
python scripts\check_setup.py
```

## Start

```powershell
python -m uvicorn backend.main:app --port 8030
```

Open <http://localhost:8030>. Stop it with Ctrl+C.

## The four pages

| Page | What it does | Uses AI |
|---|---|---|
| **Ask** | Answers a question from live API data, with sources | Yes |
| **Market snapshot** | One page about a country: economy, exchange rate, holidays, weather, background | No |
| **API catalogue** | Search the whole public-apis list, check whether a link works, find APIs for an app idea | Only for the app idea |
| **Connections** | The nine connected APIs, with a live test | No |

## How an answer is made

1. The AI reads the question and chooses API calls. It can only choose from the nine connectors, and Patchbay checks every input.
2. Patchbay calls the APIs, all at the same time.
3. The AI writes the answer from those results only, and names the source of every sentence. It may ask for more calls once.
4. Fixed code, not AI, checks the result:
   - A sentence without a real source is removed.
   - Every number is searched in the API answers. A number that is not there is marked in yellow.

The check shows that a number is in the data. It cannot show that the sentence uses the number correctly, so open the API answer for anything important.

## Connected APIs

| Source | Data | Limit |
|---|---|---|
| World Bank | GDP, growth, population, inflation, unemployment, internet users | Yearly, often one or two years old |
| Frankfurter | Exchange rates | One rate per day |
| Nager.Date | Public holidays | Not every country |
| Open-Meteo | Weather | Free for non-commercial use only |
| CoinGecko | Cryptocurrency prices | About 5 calls a minute without a key |
| Hacker News | Top technology stories | The current top 80 |
| Arbeitnow | Job listings, mostly in Europe | The first page of listings |
| Wikipedia | Background texts | Anyone can edit it |
| GitHub | Open source projects | About 10 searches a minute without a key |

Answers of the APIs are reused for five minutes to respect these limits. To add an API, write an input model and a function in `backend/connectors.py` and add it to the list at the end of that file. The AI and the interface pick it up from there.

## Folders

| Path | Content |
|---|---|
| `backend/connectors.py` | The nine APIs |
| `backend/agent.py` | The steps from question to answer |
| `backend/evidence.py` | The check of the numbers |
| `backend/catalogue.py` | The public-apis list, link check, API finder |
| `backend/ai.py` | The connection to OmniRoute |
| `backend/main.py` | Endpoints. Documentation: <http://localhost:8030/docs> |
| `frontend/src/` | React interface |
| `data/catalogue.json` | Copy of the list (MIT licence, see `PUBLIC-APIS-LICENSE.txt`) |
| `data/store/` | Your questions and an updated list. Created on the first start |

To change the interface: `cd frontend`, `npm install`, `npm run build`.

## Tests

```powershell
python -m pytest
```

The tests use stand-ins with invented values for the APIs and for OmniRoute. They say nothing about the quality of a real model. `scripts\check_setup.py` tests the real services.

## Privacy and limits

- Your question goes to the AI model through OmniRoute, and search words from it go to the APIs. Do not enter confidential information.
- Before you use Patchbay for a company, check the terms of each API. Open-Meteo, for example, needs a paid plan for commercial use.
- **Check link** opens the page of an API. It does not test the API itself.
- The list is written by its community. Patchbay does not verify its descriptions.
- One user, one computer. Other websites cannot send commands to Patchbay.
