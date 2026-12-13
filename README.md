# Social Autopilot

Two bots that run free on GitHub Actions:

| Bot | When | Where it posts |
|---|---|---|
| FurFound daily pet | Every morning, about 7 AM Central | FurFound Instagram |
| Anuvio question of the week | Mondays, about 7 AM Central | Anuvio Instagram and Facebook Page |

**Nothing posts without your OK.** Each post shows up in Telegram first with buttons:

* **Post it** publishes it. Expect it within about 15 minutes, or right away if you run "Check Telegram approvals" by hand.
* **Skip** drops it.
* **Different pet** swaps in another shelter pet (FurFound only).

A preview you don't approve within 14 hours expires and is never posted. Before a FurFound post goes out, the bot checks with RescueGroups that the pet is still available.

---

## One time setup (about 45 minutes)

### 1. Instagram and Facebook accounts
Do this once for FurFound and once for Anuvio.

1. Create the Facebook Page, if you don't have one yet.
2. In the Instagram app, go to Settings > Account type and tools and switch to a **Business** account.
3. Link Instagram to the Page: Facebook Page settings > Linked accounts > Instagram.

FurFound only needs a Page so Meta allows the link. The bot posts FurFound to Instagram only, unless you add `facebook` to `post_to` in `config.yaml`.

### 2. Meta business portfolio and app
1. Go to **business.facebook.com** and create a business portfolio, or use the one you have.
2. Business settings > Accounts: add both Pages and both Instagram accounts.
3. Go to **developers.facebook.com** > My Apps > Create app. Choose the **Business** type and connect it to your portfolio.
4. In the app, add the **Instagram** product (the setup that uses Facebook Login).

### 3. Permanent Meta token
1. Business settings > Users > **System users** > Add. Name it `autopilot` and give it the Admin role.
2. Click **Assign assets** and give it full control of both Pages and both Instagram accounts.
3. Click **Generate token**, pick your app, and set expiration to **Never**. Check these permissions:
   `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `instagram_basic`, `instagram_content_publish`, `business_management`
4. Copy the token. This is `META_SYSTEM_TOKEN`.

### 4. Telegram approval bot
Use a **new** bot. Your existing FurFound alerts bot will clash if it uses a webhook.

1. In Telegram, message **@BotFather**, send `/newbot`, and follow the prompts. The token it gives you is `TELEGRAM_BOT_TOKEN`.
2. Send your new bot any message, like "hi".
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser. The number under `"chat":{"id":` is `TELEGRAM_CHAT_ID`.

The bot only accepts button taps from that ID. If anyone else taps, nothing happens.

### 5. GitHub repo
Make the repo **public**. That gives you unlimited free Actions minutes and lets Instagram fetch the images. No secrets live in the files.

```bash
cd ~/Downloads/social-autopilot
git init && git add . && git commit -m "Social Autopilot"
gh repo create social-autopilot --public --source . --push
```

No `gh`? Create the empty repo on github.com and follow its "push an existing repository" commands. Avoid drag and drop uploads, because Finder hides the `.github` folder.

### 6. Secrets
Repo > Settings > Secrets and variables > Actions > **New repository secret**. Add:

| Secret | Value |
|---|---|
| `RESCUEGROUPS_API_KEY` | your FurFound RescueGroups key |
| `TELEGRAM_BOT_TOKEN` | from step 4 |
| `TELEGRAM_CHAT_ID` | from step 4 |
| `META_SYSTEM_TOKEN` | from step 3 |

Next, go to the **Actions** tab > **Find my Meta IDs** > Run workflow. Open the log, then add the IDs it prints:

| Secret | Value |
|---|---|
| `FURFOUND_IG_USER_ID` | IG_USER_ID on the FurFound line |
| `ANUVIO_IG_USER_ID` | IG_USER_ID on the Anuvio line |
| `ANUVIO_PAGE_ID` | PAGE_ID on the Anuvio line |
| `FURFOUND_PAGE_ID` | optional, only if FurFound also posts to Facebook |

### 7. Test it
1. Actions > **FurFound daily pet** > Run workflow. A preview should land in Telegram within a minute.
2. Tap **Post it**.
3. Actions > **Check Telegram approvals** > Run workflow, so it publishes now instead of waiting up to 15 minutes.
4. Do the same with **Anuvio weekly question**.

---

## Changing things

| Want to change | Edit |
|---|---|
| Colors, wordmark, tagline, hashtags | `config.yaml` |
| Search area or radius | `config.yaml` > `furfound` |
| Interview questions | `questions.yaml` (add to the bottom; Telegram warns you when 3 are left) |
| Posting times | the `cron` line in `.github/workflows/*.yml` (times are UTC; Central is UTC minus 6 in winter) |
| Pause a bot | Actions tab > pick the workflow > ••• > Disable workflow |

## Good to know
* GitHub sometimes starts scheduled runs 5 to 30 minutes late. That's normal.
* `media/` keeps 21 days of images, and older ones are deleted automatically.
* `state/history.json` logs every post, skip, and expiration.
* If Meta ever says the app needs App Review, or a Meta error mentions the API version, bump `graph_version` in `config.yaml` and try again.
* The fonts are Fraunces and Manrope, both under the SIL Open Font License.
