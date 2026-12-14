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

With the Telegram bot set up (see below), the bot replies right away. About a minute later it confirms which
careers page it found. Without the bot, commands are applied on the next hourly run.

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

### Instant replies (optional, free)

The `worker/` folder is a small Cloudflare Worker that receives the group's commands. It replies immediately,
edits `companies.txt` and starts the workflow.

1. Create a [fine-grained GitHub token](https://github.com/settings/personal-access-tokens/new) for this repository
   only, with permissions **Contents: Read and write** and **Actions: Read and write**.
2. Deploy the worker. A free Cloudflare account is enough:
   ```
   cd worker
   npx wrangler login
   npx wrangler deploy
   npx wrangler secret put TELEGRAM_TOKEN
   npx wrangler secret put CHAT_ID
   npx wrangler secret put GITHUB_TOKEN     # the token from step 1
   npx wrangler secret put WEBHOOK_SECRET   # any random string, e.g. from: openssl rand -hex 20
   ```
3. Point the bot at the worker, using the URL that `wrangler deploy` printed:
   ```
   curl "https://api.telegram.org/bot<TELEGRAM_TOKEN>/setWebhook" \
        -d url=<WORKER_URL> -d secret_token=<WEBHOOK_SECRET>
   ```

To go back to hourly command polling, call `deleteWebhook` on the bot.

To test detection locally:

```
python main.py --check "Company Name"
```
