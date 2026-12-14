# Job Monitor

Sends a Telegram message to your group as soon as a company you follow posts a new position.
It runs on GitHub Actions every 30 minutes.

**📊 [Open the dashboard](DASHBOARD.md)**

## Dashboard

[`DASHBOARD.md`](DASHBOARD.md) is a page in this repo that shows:

- When the last check ran, and when the next one will.
- Companies that need attention, such as one whose careers page wasn't found.
- Every new role from the last 30 days, with links.
- Each company's job board, open roles, and new roles this week.
- All open roles per company, newest first.

### Opening it

Open [`DASHBOARD.md`](DASHBOARD.md) on GitHub, either on the website or in the GitHub mobile app. GitHub displays it
as a formatted page that only people with access to this private repo can see. You can also send `/list` in the
Telegram group: the reply includes a link to it.

### Updating it

You don't need to run anything. Every GitHub Actions run (every 30 minutes) checks for jobs, regenerates the
dashboard and commits it.

To refresh it right away, go to the **Actions** tab → **Job Monitor Scraper** → **Run workflow**. It updates
about a minute later.

### Viewing it on your computer

```
git pull                      # get the latest data from GitHub Actions
python main.py --dashboard    # rebuild DASHBOARD.md from state.json (doesn't check jobs or send messages)
```

Then open `DASHBOARD.md` in any Markdown viewer, such as PyCharm's or VS Code's preview. You only need
`--dashboard` after changing the dashboard's code: `git pull` alone already gets the latest version.

## Adding companies

**From Telegram.** Send any of these in the group:

| Command | What it does |
|---|---|
| `/add Wiz` | Tracks Wiz. The job board is found automatically. |
| `/add NVIDIA https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite` | Tracks a company from its careers link. |
| `/remove Wiz` | Stops tracking Wiz. |
| `/list` | Shows the companies being tracked. |

Commands are applied on the next run, within about 30 minutes. The bot then replies with the careers page it
found, or asks for a link.

**From GitHub.** Edit `companies.txt` and add one company name per line.

## How companies are detected

For each company name, the tool tries these in order:

1. **Common job boards.** It tries likely board IDs on Greenhouse, Lever, Ashby, Workable and Recruitee.
2. **The company's own website.** It tries `name.com`, `.io`, `.ai`, `.co`, `.co.il` and so on, finds the careers
   page, and follows it to the board behind it. That covers Comeet, Workday, SmartRecruiters and the five
   boards above.
3. **The careers page itself.** If no supported board is behind the page, it watches the job links listed on the
   page. Pages that load their jobs with JavaScript can't be watched this way.

If detection picks the wrong page, send `/add Company <careers link>`. Companies that aren't found are retried
once a day.

When a company is first added, its current openings are recorded silently. After that, only new postings
are announced. If a company's board fails 3 runs in a row, you'll get a warning in the group.

## Setup

1. Add the repository secrets `TELEGRAM_TOKEN` (from @BotFather) and `CHAT_ID` (the group's ID).
2. Add the bot to the group.

## Running locally

```
pip install -r requirements.txt
python main.py --check "Company Name"   # test detection for a company: prints its job board and a few roles
python main.py --dashboard              # rebuild DASHBOARD.md from the saved state
```

Running `python main.py` with no arguments does a full check, like GitHub Actions does. Without the Telegram
variables set, it prints alerts instead of sending them. Don't push the `state.json` it produces: the alerts
it printed are marked as already sent.
