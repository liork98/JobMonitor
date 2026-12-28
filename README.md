# Job Monitor

Sends a Telegram message to your group as soon as a company you follow posts a new position.
It runs on GitHub Actions every 30 minutes.

**📊 Dashboard:** run `python main.py --serve` to open it in your browser.

## Dashboard

A small website that runs on your computer and shows:

- Whether the monitor is healthy: when the last check ran and when the next one is due. The dot turns red
  if GitHub Actions hasn't run for over 1.5 hours.
- **New roles:** every role announced in the last 30 days.
- **All open roles:** every open role at your companies, newest first, with search and filters by company,
  location and "new this week".
- **Companies:** each company's job board, open roles, new roles this week, and status. Click a company to
  see its roles.
- Companies that need attention, such as one whose careers page wasn't found, with the `/add` command to fix it.

### Running it

From the project folder:

```
pip install -r requirements.txt   # first time only
python main.py --serve
```

Your browser opens http://localhost:8000. Leave the terminal running while you use it, and press Ctrl+C to
stop it. If port 8000 is busy, the next free port is used, and the terminal shows which one. You can also choose
the port yourself: `python main.py --serve 9000`.

### Where the data comes from

GitHub Actions checks the companies every 30 minutes and commits the results (`state.json`) to the repo. The
dashboard fetches the latest results from GitHub when it starts and every 5 minutes after that. It reads them
directly from GitHub's copy and never changes your local files, so local edits don't get in the way.
**↻ Sync** fetches immediately. **Run check now ↗** opens GitHub Actions, where **Run workflow** starts a check
right away.

## Adding companies

**From Telegram.** Send any of these in the group:

| Command | What it does |
|---|---|
| `/add Wiz` | Tracks Wiz. The job board is found automatically. |
| `/add NVIDIA https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite` | Tracks a company from its careers link. |
| `/add Remilk https://www.remilk.com/careers` | Tracks a company's own (custom) careers page. |
| `/remove Wiz` | Stops tracking Wiz. |
| `/list` | Shows the companies being tracked. |

`https://` is optional (`/add Remilk www.remilk.com/careers` works), and one `/add` can hold several companies,
one per line.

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
   page, skipping pages such as Benefits, Culture and "All jobs".
4. **Custom careers pages** (only when you send a link). If none of the above works, the page itself is read:
   job data, "Apply" buttons and job titles. Pages that load their jobs with JavaScript are opened in headless
   Chrome, which GitHub's Ubuntu runners include (locally, set `CHROME_PATH` if it isn't found). When no roles
   can be recognized, you get an alert when the page's text changes instead.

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
python main.py --serve                  # open the dashboard website
```

Running `python main.py` with no arguments does a full check, like GitHub Actions does. Without the Telegram
variables set, it prints alerts instead of sending them. Don't push the `state.json` it produces: the alerts
it printed are marked as already sent.
