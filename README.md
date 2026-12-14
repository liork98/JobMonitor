# Job Monitor

Sends a Telegram message to your group as soon as a company you follow posts a new position.
It runs on GitHub Actions every hour.

## Adding companies

**From Telegram.** Send any of these in the group:

| Command | What it does |
|---|---|
| `/add Wiz` | Tracks Wiz. The job board is found automatically. |
| `/add NVIDIA https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite` | Tracks a company from its careers link. |
| `/remove Wiz` | Stops tracking Wiz. |
| `/list` | Shows the companies being tracked. |

Commands are applied on the next run, which can take up to an hour. The bot replies with the board it found.

**From GitHub.** Edit `companies.txt` and add one company name per line.

## How companies are detected

| ATS | Name is enough? |
|---|---|
| Greenhouse, Lever, Ashby, Workable, Recruitee | Yes. The tool tries likely board IDs against each ATS's public API. |
| Comeet, Workday, SmartRecruiters | No. Add a careers link: either the ATS link or the company's careers page if it links to the ATS. |

When a company is first added, its current openings are recorded silently. After that, only new postings
are announced. If a company's board fails 3 runs in a row, you'll get a warning in the group.

## Setup

1. Add the repository secrets `TELEGRAM_TOKEN` (from @BotFather) and `CHAT_ID` (the group's ID).
2. Add the bot to the group.

To test detection locally:

```
python main.py --check "Company Name"
```
