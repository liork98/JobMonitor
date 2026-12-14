# Job Monitor

Sends a Telegram message to your group as soon as a company you follow posts a new position.
It runs on GitHub Actions every 30 minutes.

**📊 [Open the dashboard](DASHBOARD.md)** to see tracked companies, open roles, and what's new. It's regenerated
on every run, and `/list` in Telegram links to it too.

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

To test detection locally:

```
python main.py --check "Company Name"
```
