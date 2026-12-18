# Instagram Reels Autopilot (free)

Every day, GitHub wakes up on its own, makes one Hindi stick-man video (voice, captions, cover, caption text),
and posts it to your Instagram through Instagram's official API. You do nothing after setup.

**Cost: Rs 0.** (GitHub Actions + GitHub Pages + Instagram API + free local voice.)
**Setup: about 1 hour, once.** No coding. You only click and copy-paste.

> Honest note: I tested the video maker end to end, and the posting step against a simulated Instagram.
> I could not test it against the real Instagram, so the very first live post may need a small fix.
> That is why Step 5 is a dry run first.

---

## What it does each day
1. Picks today's script from `scripts/scripts.json` (15 ready: Mulank 1-9, money, love, motivation).
2. Makes the Hindi voice (male and female alternate), draws the video in that day's look, makes the cover and caption.
3. Puts the video on a free public web address (GitHub Pages), because Instagram must download it.
4. Posts it as a Reel with the AI label turned on.

The list repeats after 15 days. To add more videos, ask Claude: "Write 15 more scripts in the same format as scripts.json",
then paste them into `scripts/scripts.json` (edit the file on GitHub with the pencil icon).

---

## Video looks (rotate day by day)
The look changes every day in this order. The same script gets a different look each time it comes around.
| Look | What you see |
|---|---|
| `paper` | Black stick man on cream paper (your original style) |
| `chalk` | White stick man on a dark blackboard |
| `outfit` | Stick man with outfits and props on peach paper: cape and crown (Mulank), top hat, tie and glasses (money), scarf and blush (love), headband and cape (motivation) |
| `whiteboard` | White board with blue marker text that **writes itself** with a pen dot, red underlines on key words |
| `kinetic` | Big bouncy captions that pop in, on a bold sunrise gradient |

- Remove a look: delete its name from `"styles"` in `config.json`. Add nothing else; those are the five that exist.
- Test one look: Actions > Daily reel > Run workflow, type the look in the **style** box (and a video number in **index**).

---

## Setup

### Step 1. Instagram account (5 min)
Instagram app > Settings > Account type and tools > **Switch to professional account** > Creator.
(The API does not work with personal accounts.)

### Step 2. GitHub repository (10 min)
1. Make a free account at github.com.
2. Click **New repository**. Name it `reels-autopilot`. Choose **Public** (needed for free hosting of the video). Create.
3. Click **uploading an existing file**. Unzip this folder on your computer, then drag **everything inside it** into the page
   (including the `.github` folder). Click **Commit changes**.
4. Check that the repo shows `.github/workflows/daily.yml`. If the `.github` folder did not upload (hidden folders sometimes
   get skipped): click **Add file > Create new file**, type the name `.github/workflows/daily.yml`, paste the contents of
   that file from the zip, and commit.

### Step 3. Meta developer app and token (20-30 min)
Menu names at Meta change from time to time. If something looks different, look for the closest name.
1. Go to **developers.facebook.com**, log in, and register as a developer.
2. **My Apps > Create App**. Add the **Instagram** product and choose **API setup with Instagram login**.
3. Add your Instagram professional account (you may first need to add yourself under **App roles > Roles > Instagram testers**
   and accept the invite in the Instagram app under Settings > Website permissions > Apps and websites > Tester invites).
4. Next to your account, click **Generate token**. Allow the permissions `instagram_business_basic` and
   `instagram_business_content_publish`.
5. Copy two things: the **token** (long text) and your **Instagram account ID** (a number on the same page).
   The token lasts about 60 days. Step 4 shows how to renew it automatically.

### Step 4. Save your secrets in GitHub (5 min)
Repo > **Settings > Secrets and variables > Actions > New repository secret**. Add:
| Name | Value |
|---|---|
| `IG_USER_ID` | your Instagram account ID |
| `IG_TOKEN` | the token from Step 3 |
| `GH_PAT` (optional, recommended) | a GitHub token that renews `IG_TOKEN` for you every Sunday: GitHub > Settings > Developer settings > Fine-grained tokens > Generate. Select only this repo, set **Secrets: Read and write**. |

Without `GH_PAT`, put a reminder in your calendar every 50 days to generate a new token and replace `IG_TOKEN`.

### Step 5. Test run, then go live (15 min)
1. Repo > **Actions** tab > **Daily reel** > **Run workflow**. Leave **dry_run = true**. Wait 5-10 minutes.
   This makes a video and creates a branch called `media`. It does **not** post to Instagram.
2. Repo > **Settings > Pages** > Source: **Deploy from a branch** > Branch: **media** / (root) > Save.
3. Run the workflow again (still dry_run = true). When it finishes, open the run, click **today-reel** under Artifacts,
   download and **watch the video with sound**. Also open the `video :` link printed in the log. It should play in your browser.
4. Happy? Run it once more with **dry_run = false**. Your first reel should appear on Instagram.
5. From now on it runs by itself every day.

---

## Everyday facts
- **Posting time:** edit the `cron:` line in `.github/workflows/daily.yml`. It uses UTC. India time = UTC + 5:30
  (the default `20 13 * * *` is 6:50 PM IST). GitHub can start a few minutes late.
- **Which video:** counted from `start_date` in `config.json`. Change that date to shift the order.
- **Stop everything:** Actions > Daily reel > the three dots > **Disable workflow**.
- **Look of every video:** a date stamp (today's date) shows at the top, so scripts never say "today's date" aloud.

## If something fails
| Symptom | Fix |
|---|---|
| "video is not reachable" | Pages is not on. Do Step 5.2 and wait a few minutes. |
| Token / "OAuth" / permission error | Token expired (60 days). Generate a new one and replace `IG_TOKEN`. |
| Parameter error about AI label | The code retries without it. Open the log to see it, and tell Claude. |
| No run for a long time | GitHub pauses scheduled runs in a public repo with no activity for 60 days. Click **Enable workflow**. |
| Video has a wrong or odd Hindi word | Edit that line's `hi` text in `scripts/scripts.json` (spelling it differently often fixes it). |

## Please read: no human reviews these videos
- The voice is AI. I could not listen to the Hindi audio while building this, so **watch the dry-run video first**,
  and spot-check the next ones. A mispronounced word posts like any other.
- The scripts are written as motivation and entertainment. Captions carry a short note (numerology is for
  motivation, money is not financial advice). Please keep it.
- Posting 15 near-identical templates on repeat can limit reach. Refresh scripts every few weeks.
- Use only the official API. Do not add "follower bots" or unofficial Instagram libraries. They can get an account restricted.
