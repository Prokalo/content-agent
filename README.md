# Content Agent

A daily AI content agent. Every weekday at 6:45 AM Central it reads AI lab blogs and newsletters, picks one story, and drafts a post for each platform scheduled that day: LinkedIn, X and Instagram (with a generated image). At 7 AM you open the approval page on your phone, edit if you like, and tap **Approve** or **Skip** on each post. Approved posts are published to that platform by the agent. Nothing is ever published without your approval.

```
sources ──> pick story ──> write drafts ───> image ──> approval page ──Approve──> LinkedIn / X / Instagram
 (RSS)      (Claude)        (Claude)         (Pillow)   (your phone)               (official APIs)
```

## How it works

| Piece | File | What it does |
| --- | --- | --- |
| Sources | `content_agent/sources.py` | Anthropic, OpenAI, Google DeepMind, Hugging Face, Simon Willison, Latent Space, Import AI, Interconnects, MarkTechPost. Last 72 hours, duplicates removed, stories already used are skipped. |
| Drafting | `content_agent/writer.py`, `content_agent/voice.md` | Claude picks the story, reads the full article and writes the three posts as validated JSON. Edit `voice.md` to change tone and rules. |
| Image | `content_agent/diagrams.py`, `content_agent/images.py`, `content_agent/fonts/` | A diagram of the story (architecture, workflow or comparison) when it suits one, otherwise the number card. Instagram always gets a JPEG, since its API only accepts JPEG. |
| Approval page | `content_agent/web.py` | Password-protected page: edit, include or leave out the picture, Approve, Skip. Shows a 280-character counter for X. |
| Publishers | `content_agent/publishers/` | LinkedIn Posts API, X API v2, Instagram API with Instagram Login. |
| Scheduler | `content_agent/scheduler.py` | Morning drafts, publishing approved posts, weekly Instagram token refresh. |

**Schedule.** Each platform has its own days and times (Central time), and the 6:45 AM run drafts only the platforms due that day:

| Day | X | LinkedIn | Instagram |
| --- | --- | --- | --- |
| Mon | 9 AM | | |
| Tue | 9 AM | 4 PM | 7 PM |
| Wed | 9 AM | 4 PM | |
| Thu | 9 AM | 4 PM | 9 AM |
| Fri | 9 AM | | |

That's 5 X, 3 LinkedIn and 2 Instagram posts a week; weekends are off. Change it with `SCHEDULE_X`, `SCHEDULE_LINKEDIN` and `SCHEDULE_INSTAGRAM` (for example `tue@19:00,thu@09:00`; leave one empty to turn that platform off).

**Diagrams.** Most mornings the picture is a diagram that explains the story at a glance, in one of three fixed templates:

| Template | Shows | Example |
| --- | --- | --- |
| Architecture | an input, the core component, and the parts around it, with an optional loop back | how a model acts by writing code into a Python kernel |
| Workflow | 3 to 6 steps, checks that branch off to a stop or a pause, an optional loop | how a computer-use agent reads, checks and acts |
| Comparison | two columns side by side, plus an optional 2 or 3 step flow | what a model will and won't help with |

Claude picks the template and writes short labels from the article (a third Claude call); the code lays them out, so the result is always tidy. If a label doesn't fit, Claude is asked to shorten it, and after three tries, or if the story doesn't suit a diagram, the run falls back to the number card below. Workflows also get a moving GIF (864x1080) that lights up each step in turn. LinkedIn and X show the GIF; Instagram gets the still JPEG, because its publishing API takes JPEG only. GIFs go to X through the chunked upload with `media_category=tweet_gif` ([limits](https://docs.x.com/x-api/media/quickstart/best-practices): 1280x1080, 350 frames, 15 MB) and to LinkedIn through the Images API (up to 250 frames). Turn diagrams off with `DIAGRAMS=false`, or just the motion with `ANIMATE=false`.

**Number card.** The fallback picture, in two sizes, and no video is made anywhere. Every card looks the same so people recognise it before reading: the prokalo.ai colors (near-black green `#080C0B`, ivory `#F3F5F2`, and the teal `#00BFA5` to emerald `#36F5A2` to lime `#C4FF70` gradient), a thin gradient frame with corner ticks, a topic label and issue number (`// AGENT HARNESSES`, `N.014`), one big number, a short headline, one line of proof, and the name and source at the bottom. Claude writes the label, number, headline and proof line with the posts; a story with no clear number gets a larger headline instead.

The fonts ship in `content_agent/fonts/` under the SIL Open Font License (license files alongside): Inter Display and Inter for the number, headline and text, Liberation Mono for the labels.

| Platform | Picture | Why |
| --- | --- | --- |
| Instagram | Always | Instagram posts need an image. |
| LinkedIn | On by default, untick on the approval page | Posts with an image take more room in the feed; the text still carries the post. |
| X | Off by default, tick on the approval page | Short text posts are the norm on X; a picture helps when the post leads with one striking number. |

On X a picture goes on the first post of a thread only. LinkedIn uploads it through the [Images API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/images-api) and X through [media upload](https://docs.x.com/x-api/media/upload-media).

**Safety switches.** `DRY_RUN=true` (the default) logs what would be posted and calls no social API. `PUBLISH_MODE=slots` (the default) holds each approved post until its time that day; if you approve after the time has passed, it goes out right away. `PUBLISH_MODE=immediate` publishes the moment you approve.

## Monthly cost (estimates, Dec 2026 prices)

| Item | Cost | Source |
| --- | --- | --- |
| Hosting on Railway (Hobby) | $5 a month, includes $5 of usage; a 1 GB volume adds about $0.15 | [Railway pricing](https://docs.railway.com/pricing/plans) |
| Claude API (Claude Opus 5.6, 3 calls per weekday) | About $7 to $8 a month (roughly 35K input and 9K output tokens a day at $4 / $20 per million); the diagram call adds about $2 to $3 | Claude API pricing |
| X API (pay per use) | Under $1 a month for 5 posts a week: $0.015 per post (about $0.05 a week for 2-part threads), $0.20 if a post contains a link, so drafts keep links off X. As of Dec 23, 2026 the pricing page lists no separate charge for uploading an image; check the Developer Console before turning pictures on for every X post | [X API pricing](https://docs.x.com/x-api/getting-started/pricing) |
| LinkedIn, Instagram, Telegram | Free | |
| **Total** | **About $12 to $14 a month** | |

Claude Opus 5.6 requires 30-day data retention on your Anthropic account. To spend less, set `CLAUDE_MODEL=claude-sonnet-5-6`.

## Setup, step by step

You do these steps yourself: each one signs in to your own accounts or creates keys. Put every value in your host's environment variables (or a local `.env` copied from `.env.example`). Never commit `.env`.

### 1. Run it locally first (10 minutes)

```bash
git clone https://github.com/Prokalo/content-agent && cd content-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # then edit REVIEW_PASSWORD and ANTHROPIC_API_KEY
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
pytest -q                       # all tests run offline
python -m content_agent draft   # one real drafting run (uses the Claude API)
python -m content_agent serve   # open http://127.0.0.1:8000 and log in
```

With `DRY_RUN=true`, approving a post marks it published with the id `dry-run` and calls no social API.

### 2. Claude API key

Create a key in the [Claude Console](https://platform.claude.com) under API keys and set `ANTHROPIC_API_KEY`. Add a few dollars of credit and, if you like, a monthly spend limit.

### 3. LinkedIn (free)

1. Go to the [LinkedIn Developer Portal](https://www.linkedin.com/developers/apps) and create an app. LinkedIn asks for a Company Page to associate the app with; you can use your Prokalo page.
2. On the app's **Products** tab, add **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect**. Both are self-serve ([LinkedIn access docs](https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access)).
3. Generate a member access token with the scopes `openid profile w_member_social`, for example with the portal's OAuth token tool. Set `LINKEDIN_ACCESS_TOKEN`.
4. Run `python -m content_agent linkedin-whoami` and put the printed `urn:li:person:...` in `LINKEDIN_AUTHOR_URN`.
5. Tokens last 60 days and self-serve apps get no refresh token ([LinkedIn token docs](https://learn.microsoft.com/en-us/linkedin/shared/authentication/programmatic-refresh-tokens)). Set a reminder for day 55 to generate a new one. A failed LinkedIn post shows the error on the approval page.
6. `LINKEDIN_VERSION` is the `YYYYMM` API version. `202611` is current today; LinkedIn retires old versions after about a year.

### 4. X (pay per use)

1. In the [X Developer Console](https://developer.x.com), create a project and app, and buy a small amount of API credit (pricing is pay per use).
2. In the app's **User authentication settings**, set permissions to **Read and write**.
3. Under **Keys and tokens**, copy the API Key and Secret into `X_API_KEY` / `X_API_SECRET`, then generate the **Access Token and Secret** for your own account into `X_ACCESS_TOKEN` / `X_ACCESS_TOKEN_SECRET`. Generate them after setting Read and write, or posting will be refused.

### 5. Instagram (free, needs a professional account)

1. In the Instagram app, switch your account to a **Creator** or **Business** account (Settings, Account type and tools). Instagram's API only publishes for professional accounts.
2. In [Meta for Developers](https://developers.facebook.com/apps), create an app and add the **Instagram** product, choosing **API setup with Instagram login**.
3. Add your Instagram account to the app and grant `instagram_business_basic` and `instagram_business_content_publish`. Generate a token in the app dashboard, or follow the [Business Login steps](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/business-login/) (code, then short-lived token, then a 60-day long-lived token).
4. Set `INSTAGRAM_ACCESS_TOKEN` and `INSTAGRAM_USER_ID` (the `user_id` from the token response).
5. The agent refreshes the token every Sunday and stores the newest one in its database, so it keeps working past 60 days as long as the app runs at least once every 60 days.
6. Instagram fetches the image from `PUBLIC_BASE_URL/media/...`, so publishing only works once the app is deployed at a public HTTPS address. Limit: 100 API posts per 24 hours ([content publishing docs](https://developers.facebook.com/docs/instagram-platform/content-publishing/)).

### 6. Morning notification on your iPhone (optional, free)

1. In Telegram, message **@BotFather**, send `/newbot`, and copy the token into `TELEGRAM_BOT_TOKEN`.
2. Send your new bot any message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and copy `chat.id` into `TELEGRAM_CHAT_ID`.

Each morning the bot sends you the story title and the approval link. Without Telegram, open the approval page yourself at 7 AM.

### 7. Deploy on Railway

1. Push this repo to GitHub (private).
2. In [Railway](https://railway.com), create a project from the GitHub repo. It builds the `Dockerfile`.
3. Add a **Volume** to the service mounted at `/data` (the database and images live there).
4. Under **Variables**, add everything from `.env.example`. Keep `DRY_RUN=true` for now.
5. Under **Settings, Networking**, generate a domain and put it in `PUBLIC_BASE_URL` (for example `https://content-agent-production.up.railway.app`).
6. Open the domain on your phone, log in with `REVIEW_USERNAME` / `REVIEW_PASSWORD`, and use Safari's **Share, Add to Home Screen** to get an app icon.
7. Run `python -m content_agent check` locally (or watch the deploy logs) to confirm every platform says `ready`.

Any host that runs a Docker container with a persistent disk works the same way (Fly.io, Render, a small VPS). Run exactly one worker process.

### 8. Go live

1. Leave `DRY_RUN=true` for a few mornings and approve posts to check the flow. To try a platform on a day it isn't scheduled, run `python -m content_agent draft --platforms linkedin,x,instagram`.
2. When ready, set `DRY_RUN=false`, approve one post per platform, and check each one on the platform.
3. From then on, approved posts publish for real.

## Commands

```bash
python -m content_agent check                    # schedule and what each platform still needs
python -m content_agent draft                    # run the morning job now (platforms due today)
python -m content_agent draft --platforms x      # draft specific platforms
python -m content_agent publish-due              # publish approved posts whose time has come
python -m content_agent linkedin-whoami          # print your LinkedIn author URN
python -m content_agent refresh-instagram-token  # extend the Instagram token by 60 days
python -m content_agent serve                    # local approval page + scheduler
```

## Notes

- Lab blogs are the source of truth. The writer may only use facts from the story it is given, and LinkedIn posts end with the source link.
- `voice.md` holds the hard rules: no invented experience or numbers, never name clients, no dashes, no emoji.
- The approval page is protected by HTTP Basic Auth over HTTPS plus a per-post token on every form. Only `/media/<random>.jpg` and `/healthz` are public.
- Some feeds (Latent Space, Import AI, Interconnects) were configured from their standard Substack feed addresses and couldn't be fetched from the build environment; if one stops returning items, the log says which.
