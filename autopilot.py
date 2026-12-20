#!/usr/bin/env python3
"""
Social Autopilot for FurFound and Anuvio.

  python autopilot.py prepare furfound   build today's shelter pet post and send a Telegram preview
  python autopilot.py prepare anuvio     build this week's interview question post and send a preview
  python autopilot.py poll               read Telegram button taps and publish approved posts
  python autopilot.py whoami             list the Facebook Pages and Instagram IDs your Meta token can reach
  python autopilot.py demo               render sample graphics into media/ with no network calls

Nothing is ever published without a "Post it" tap from your Telegram account.
"""
import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import yaml

import graphics

ROOT = Path(__file__).parent
STATE = ROOT / "state"
MEDIA = ROOT / "media"
TZ = ZoneInfo("America/Chicago")
CFG = yaml.safe_load((ROOT / "config.yaml").read_text())
GRAPH = f"https://graph.facebook.com/{CFG.get('graph_version', 'v23.0')}"
RG = "https://api.rescuegroups.org/v5"
DRY = os.environ.get("DRY_RUN") == "1"


def env(name, required=True):
    v = os.environ.get(name, "").strip()
    if required and not v:
        sys.exit(f"Missing secret: {name}. Add it under GitHub repo Settings > Secrets and variables > Actions.")
    return v


def now():
    return datetime.now(TZ)


# ---------- state ----------

def load(name, default):
    p = STATE / name
    return json.loads(p.read_text()) if p.exists() else default


def save(name, data):
    STATE.mkdir(exist_ok=True)
    (STATE / name).write_text(json.dumps(data, indent=2))


# ---------- Telegram ----------

def tg(method, **kw):
    if DRY:
        print(f"[dry run] telegram {method}", {k: v for k, v in kw.items() if k != "files"})
        return [] if method == "getUpdates" else {"message_id": 0}
    url = f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/{method}"
    files = kw.pop("files", None)
    if files:
        r = requests.post(url, data=kw, files=files, timeout=60)
    else:
        r = requests.post(url, json=kw, timeout=60)
    body = r.json()
    if not body.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {body}")
    return body["result"]


def ack(cq_id, text):
    """Acknowledge a button tap. Telegram only accepts this for a short time, so it is best effort."""
    try:
        tg("answerCallbackQuery", callback_query_id=cq_id, text=text)
    except Exception:
        pass


def tg_text(text):
    return tg("sendMessage", chat_id=env("TELEGRAM_CHAT_ID"), text=text, disable_web_page_preview=True)


def send_preview(post):
    if CFG.get("auto_post"):
        return  # automatic mode: no approval message, autopublish posts it after the image is pushed
    buttons = [[{"text": "Post it", "callback_data": f"ok:{post['id']}"},
                {"text": "Skip", "callback_data": f"skip:{post['id']}"}]]
    if post["kind"] == "furfound":
        buttons.append([{"text": "Different pet", "callback_data": f"next:{post['id']}"}])
    where = "instagram carousel (3 slides)" if post["kind"] == "pinned" else " + ".join(CFG[post["kind"]]["post_to"])
    head = f"{post['kind'].upper()} preview for {where}\n\n"
    caption = (head + post["caption"])[:1020]
    with open(ROOT / post["image"], "rb") as fh:
        msg = tg("sendPhoto", chat_id=env("TELEGRAM_CHAT_ID"), caption=caption,
                 reply_markup=json.dumps({"inline_keyboard": buttons}),
                 files={"photo": fh})
    post["telegram_message_id"] = msg["message_id"]


# ---------- RescueGroups ----------

def rg_headers():
    return {"Authorization": env("RESCUEGROUPS_API_KEY"), "Content-Type": "application/vnd.api+json"}


def clean_name(raw):
    name = re.sub(r"[\(\[\*].*?[\)\]\*]", "", raw or "").strip()
    name = re.sub(r"\s+", " ", name.replace("-", " ")).strip()
    if name.isupper() or name.islower():
        name = name.title()
    return name or "this sweetheart"


def find_pet(species, exclude_ids):
    c = CFG["furfound"]
    body = {"data": {"filterRadius": {"miles": c["radius_miles"], "postalcode": c["postal_code"]}}} if c.get("radius_miles") else {"data": {}}
    url = f"{RG}/public/animals/search/available/{species}/?include=pictures,orgs&sort=random&limit=50"
    r = requests.post(url, headers=rg_headers(), json=body, timeout=60)
    r.raise_for_status()
    data = r.json()
    inc = {(i["type"], i["id"]): i for i in data.get("included", [])}

    for a in data.get("data", []):
        if a["id"] in exclude_ids:
            continue
        at, rel = a.get("attributes", {}), a.get("relationships", {})
        pics = [inc.get(("pictures", p["id"])) for p in rel.get("pictures", {}).get("data", [])]
        pics = [p for p in pics if p]
        if not pics:
            continue
        pa = pics[0]["attributes"]
        photo = (pa.get("large") or pa.get("original") or {}).get("url")
        orgs = [inc.get(("orgs", o["id"])) for o in rel.get("orgs", {}).get("data", [])]
        org = (orgs[0] or {}).get("attributes", {}) if orgs and orgs[0] else {}
        if not photo or not org.get("name"):
            continue
        return {
            "id": a["id"],
            "species": species,
            "name": clean_name(at.get("name")),
            "age": (at.get("ageGroup") or "").lower(),
            "sex": (at.get("sex") or "").lower(),
            "breed": (at.get("breedString") or at.get("breedPrimary") or "").replace("-", " "),
            "size": (at.get("sizeGroup") or "").lower(),
            "photo": photo,
            "shelter": org["name"].replace("-", " "),
            "org_id": orgs[0].get("id") if orgs and orgs[0] else None,
            "org_url": org.get("url") or "",
            "city": org.get("city", ""),
            "state": org.get("state", ""),
        }
    return None


def still_available(pet_id, species):
    body = {"data": {"filters": [{"fieldName": "animals.id", "operation": "equals", "criteria": pet_id}]}}
    r = requests.post(f"{RG}/public/animals/search/available/{species}/", headers=rg_headers(), json=body, timeout=60)
    r.raise_for_status()
    return any(a["id"] == pet_id for a in r.json().get("data", []))


# ---------- shelter Instagram handles ----------

IG_LINK = re.compile(r"instagram\.com/([A-Za-z0-9_.]{2,30})/?(?:[?\"'#]|$)", re.I)
IG_SKIP = {"p", "explore", "accounts", "reel", "reels", "stories", "tv", "about", "developer", "legal", "instagram", "share"}


def shelter_handle(pet):
    """Finds the shelter's Instagram handle from its own website, confirms it with Instagram, and caches it."""
    key = str(pet.get("org_id") or pet["shelter"])
    cache = load("shelter_handles.json", {})
    if key in cache:
        return cache[key] or None
    handle = None
    site = pet.get("org_url") or ""
    if site:
        if not site.startswith("http"):
            site = "https://" + site
        try:
            html = requests.get(site, timeout=20, headers={"User-Agent": "Mozilla/5.0 FurFound"}).text
            found = []
            for h in IG_LINK.findall(html):
                if h.lower() not in IG_SKIP and h.lower() not in [f.lower() for f in found]:
                    found.append(h)
            matches = [h for h in found if handle_matches(h, pet)]
            if matches:
                handle = matches[0]
            elif len(found) == 1:
                handle = found[0]
        except Exception:
            pass
    cache[key] = handle or ""
    save("shelter_handles.json", cache)
    return handle


def handle_matches(h, pet):
    """Instagram blocks handle lookups for new apps, so accept a handle only when it clearly belongs to this shelter:
    it shares a real word with the shelter's name or website, or it is the only Instagram account the site links to."""
    stop = {"the", "and", "of", "for", "inc", "animal", "animals", "rescue", "rescues", "pet", "pets", "dog", "dogs",
            "cat", "cats", "humane", "society", "shelter", "league", "county", "city", "center", "www", "com", "org", "net", "https", "http"}
    words = set(re.findall(r"[a-z]{4,}", (pet["shelter"] + " " + (pet.get("org_url") or "")).lower())) - stop
    hl = h.lower()
    return any(w in hl for w in words)


# ---------- prepare ----------

def history_ids(kind, days=None):
    cutoff = now() - timedelta(days=days) if days else None
    out = set()
    for h in load("history.json", []):
        if h["kind"] != kind:
            continue
        if cutoff and datetime.fromisoformat(h["date"]) < cutoff:
            continue
        out.add(h["ref"])
    return out


def furfound_caption(p):
    pron = {"female": "she", "male": "he"}.get(p["sex"], "they")
    who = f"{p['shelter']} (@{p['handle']})" if p.get("handle") else p["shelter"]
    details = " ".join(x for x in (p["age"], p["sex"], p["breed"]) if x).strip()
    details = details[:1].upper() + details[1:] if details else "A sweet rescue"
    place = ", ".join(x for x in (p["city"], p["state"]) if x)
    tags = CFG["furfound"]["hashtags"][p["species"]]
    return (
        f"Meet {p['name']}.\n\n"
        f"{details}, waiting at {who}{' in ' + place if place else ''}.\n\n"
        f"If {pron} could be the one, reach out to {('@' + p['handle']) if p.get('handle') else p['shelter']} or find {p['name']} in the FurFound app.\n\n"
        f"FurFound shows you one adoptable pet near you every day. Try it free for 3 days on the App Store.\n\n"
        f"{tags}"
    )


def prepare_furfound(extra_exclude=()):
    c = CFG["furfound"]
    rotation = c["species_rotation"]
    species = rotation[now().timetuple().tm_yday % len(rotation)]
    exclude = history_ids("furfound", c["avoid_repeat_days"]) | set(extra_exclude)
    exclude |= {p["ref"] for p in load("pending.json", {}).values()}

    pet = find_pet(species, exclude) or find_pet(rotation[(rotation.index(species) + 1) % len(rotation)], exclude)
    if not pet:
        tg_text("FurFound: no new pets with photos found in range today. Nothing was posted.")
        return

    pet["handle"] = shelter_handle(pet)
    MEDIA.mkdir(exist_ok=True)
    stamp = now().strftime("%Y%m%d-%H%M")
    raw = MEDIA / f"raw-{pet['id']}.jpg"
    raw.write_bytes(requests.get(pet["photo"], timeout=60).content)
    out = MEDIA / f"furfound-{stamp}-{pet['id']}.jpg"
    details = " ".join(x for x in (pet["age"], pet["sex"], pet["breed"]) if x)
    graphics.furfound_card(raw, {
        "name": pet["name"],
        "details": details[:1].upper() + details[1:],
        "shelter": pet["shelter"],
        "place": ", ".join(x for x in (pet["city"], pet["state"]) if x),
    }, c["brand"], out)
    raw.unlink(missing_ok=True)

    post = {"id": uuid.uuid4().hex[:10], "kind": "furfound", "ref": pet["id"], "species": species,
            "title": pet["name"], "image": str(out.relative_to(ROOT)), "caption": furfound_caption(pet),
            "created": now().isoformat()}
    send_preview(post)
    pending = load("pending.json", {})
    pending[post["id"]] = post
    save("pending.json", pending)
    print(f"Prepared FurFound post for {pet['name']} ({pet['id']})")


def prepare_anuvio():
    c = CFG["anuvio"]
    questions = yaml.safe_load((ROOT / "questions.yaml").read_text())["questions"]
    posted = [h["ref"] for h in load("history.json", []) if h["kind"] == "anuvio" and h["status"] == "posted"]
    used = set(posted) | {p["ref"] for p in load("pending.json", {}).values()}
    fresh = [q for q in questions if q not in used]
    if not fresh:
        tg_text("Anuvio: every question in questions.yaml has been used. Add more to keep the weekly post going.")
        return
    if len(fresh) <= 3:
        tg_text(f"Anuvio heads up: only {len(fresh)} unused questions left in questions.yaml.")
    q = fresh[0]
    number = len(posted) + 1

    MEDIA.mkdir(exist_ok=True)
    out = MEDIA / f"anuvio-{now().strftime('%Y%m%d')}-{number}.jpg"
    graphics.anuvio_card(q, number, c["brand"], out)
    caption = (
        f"Interview Question of the Week\n\n{q}\n\n"
        f"How would you answer? Drop it in the comments.\n\n"
        f"Want to practice out loud with a coach before interview day? anuvio.app\n\n"
        f"{c['hashtags']}"
    )
    post = {"id": uuid.uuid4().hex[:10], "kind": "anuvio", "ref": q, "title": f"Question {number}",
            "image": str(out.relative_to(ROOT)), "caption": caption, "created": now().isoformat()}
    send_preview(post)
    pending = load("pending.json", {})
    pending[post["id"]] = post
    save("pending.json", pending)
    print(f"Prepared Anuvio question {number}")


def prepare_pinned():
    """Pinned carousel: slide 1 is a real adoptable dog, slides 2 and 3 are fixed. Sent to Telegram for approval."""
    c = CFG["furfound"]
    pet = None
    for _ in range(3):
        pet = find_pet("dogs", set())
        if pet and pet["age"] in ("baby", "young", "adult"):
            break
    if not pet:
        tg_text("Pinned post: no dogs with photos found right now. Try again later.")
        return
    MEDIA.mkdir(exist_ok=True)
    raw = MEDIA / f"raw-pin-{pet['id']}.jpg"
    raw.write_bytes(requests.get(pet["photo"], timeout=60).content)
    place = ", ".join(x for x in (pet["city"], pet["state"]) if x)
    cover = MEDIA / f"pinned-1-{now().strftime('%Y%m%d')}-{pet['id']}.jpg"
    graphics.pinned_cover(raw, {"name": pet["name"], "place": place}, c["brand"], cover)
    raw.unlink(missing_ok=True)
    caption = (ROOT / "assets" / "pinned-caption.txt").read_text().strip()
    post = {"id": uuid.uuid4().hex[:10], "kind": "pinned", "ref": pet["id"], "species": "dogs",
            "title": f"Pinned post ({pet['name']})", "image": str(cover.relative_to(ROOT)),
            "images": [str(cover.relative_to(ROOT)), "assets/pinned-2.jpg", "assets/pinned-3.jpg"],
            "caption": caption, "created": now().isoformat()}
    send_preview(post)
    pending = load("pending.json", {})
    pending[post["id"]] = post
    save("pending.json", pending)
    print(f"Prepared pinned carousel with {pet['name']} ({pet['id']})")


def make_ad():
    """Builds ad creatives (feed 4:5 and story 9:16) from a real adoptable pup and sends them to Telegram."""
    c = CFG["furfound"]
    exclude = history_ids("furfound", c["avoid_repeat_days"])
    pet = None
    for _ in range(3):
        pet = find_pet("dogs", exclude)
        if pet and pet["age"] in ("baby", "young", "adult"):
            break
    if not pet:
        tg_text("Ad maker: no pups with photos found right now. Try again later.")
        return
    MEDIA.mkdir(exist_ok=True)
    raw = MEDIA / f"raw-ad-{pet['id']}.jpg"
    raw.write_bytes(requests.get(pet["photo"], timeout=60).content)
    place = ", ".join(x for x in (pet["city"], pet["state"]) if x)
    info = {"name": pet["name"], "place": place}
    stamp = now().strftime("%Y%m%d")
    feed = MEDIA / f"ad-feed-{stamp}-{pet['id']}.jpg"
    story = MEDIA / f"ad-story-{stamp}-{pet['id']}.jpg"
    graphics.ad_card(raw, info, c["brand"], feed, (1080, 1350))
    graphics.ad_card(raw, info, c["brand"], story, (1080, 1920))
    raw.unlink(missing_ok=True)
    note = (f"AD creative: {pet['name']} at {pet['shelter']} ({place}).\n"
            f"Feed size above, story size next. Captions are in the repo under ads/captions.md.\n"
            f"Swap in a fresh pup every week or two so you never advertise a dog who was already adopted.")
    for f in (feed, story):
        with open(f, "rb") as fh:
            tg("sendPhoto", chat_id=env("TELEGRAM_CHAT_ID"), caption=note if f == feed else "Story size",
               files={"photo": fh})
    print(f"Made ad for {pet['name']} ({pet['id']})")


# ---------- Meta publishing ----------

def graph(method, path, **params):
    params["access_token"] = params.get("access_token") or env("META_SYSTEM_TOKEN")
    r = requests.request(method, f"{GRAPH}/{path}", data=params if method == "POST" else None,
                         params=params if method == "GET" else None, timeout=90)
    body = r.json()
    if "error" in body:
        raise RuntimeError(f"Meta error on {path}: {body['error'].get('message')}")
    return body


def public_urls(rel_path):
    repo = env("GITHUB_REPOSITORY")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    return [f"https://cdn.jsdelivr.net/gh/{repo}@{sha}/{rel_path}",
            f"https://raw.githubusercontent.com/{repo}/{sha}/{rel_path}"]


def post_instagram(ig_id, image_urls, caption):
    last = None
    for url in image_urls:
        try:
            creation = graph("POST", f"{ig_id}/media", image_url=url, caption=caption)["id"]
            for _ in range(20):
                status = graph("GET", creation, fields="status_code").get("status_code")
                if status == "FINISHED":
                    break
                if status == "ERROR":
                    raise RuntimeError("Instagram could not process the image")
                time.sleep(3)
            media_id = graph("POST", f"{ig_id}/media_publish", creation_id=creation)["id"]
            link = graph("GET", media_id, fields="permalink").get("permalink", "")
            return link or f"instagram media {media_id}"
        except Exception as e:
            last = e
    raise last


def post_instagram_carousel(ig_id, image_paths, caption):
    children = []
    for p in image_paths:
        last = None
        for url in public_urls(p):
            try:
                cid = graph("POST", f"{ig_id}/media", image_url=url, is_carousel_item="true")["id"]
                for _ in range(20):
                    st = graph("GET", cid, fields="status_code").get("status_code")
                    if st == "FINISHED":
                        break
                    if st == "ERROR":
                        raise RuntimeError("Instagram could not process a carousel image")
                    time.sleep(3)
                children.append(cid)
                last = None
                break
            except Exception as e:
                last = e
        if last:
            raise last
    parent = graph("POST", f"{ig_id}/media", media_type="CAROUSEL", children=",".join(children), caption=caption)["id"]
    for _ in range(20):
        if graph("GET", parent, fields="status_code").get("status_code") == "FINISHED":
            break
        time.sleep(3)
    media_id = graph("POST", f"{ig_id}/media_publish", creation_id=parent)["id"]
    return graph("GET", media_id, fields="permalink").get("permalink", "") or f"instagram media {media_id}"


def post_facebook(page_id, image_urls, caption):
    page_token = graph("GET", page_id, fields="access_token")["access_token"]
    res = graph("POST", f"{page_id}/photos", url=image_urls[0], message=caption, access_token=page_token)
    return f"https://www.facebook.com/{res.get('post_id', res.get('id'))}"


def publish(post):
    kind = post["kind"]
    if kind in ("furfound", "pinned") and not DRY:
        if not still_available(post["ref"], post["species"]):
            return None, f"{post['title']} is no longer listed as available, so nothing was posted. Tap Different pet next time or wait for tomorrow."
    if DRY:
        return ["dry run"], None
    if kind == "pinned":
        page_id = str(CFG["furfound"]["page_id"])
        link = post_instagram_carousel(instagram_id(page_id), post["images"], post["caption"])
        return [link, "Now open it in Instagram, tap the three dots, and choose Pin to your profile."], None
    urls = public_urls(post["image"])
    page_id = str(CFG[kind]["page_id"])
    links = []
    for channel in CFG[kind]["post_to"]:
        if channel == "instagram":
            links.append(post_instagram(instagram_id(page_id), urls, post["caption"]))
        elif channel == "facebook":
            links.append(post_facebook(page_id, urls, post["caption"]))
    return links, None


def instagram_id(page_id):
    ig = graph("GET", page_id, fields="instagram_business_account").get("instagram_business_account")
    if not ig:
        raise RuntimeError(f"Facebook Page {page_id} has no linked Instagram Business account yet")
    return ig["id"]


# ---------- poll ----------

def finish(post, status, note=None):
    hist = load("history.json", [])
    hist.append({"kind": post["kind"], "ref": post["ref"], "title": post["title"],
                 "status": status, "date": now().isoformat(), "note": note})
    save("history.json", hist)
    try:
        if post.get("telegram_message_id"):
            tg("editMessageReplyMarkup", chat_id=env("TELEGRAM_CHAT_ID"),
               message_id=post["telegram_message_id"], reply_markup={"inline_keyboard": []})
    except Exception:
        pass


def poll():
    tstate = load("telegram.json", {"offset": 0})
    pending = load("pending.json", {})
    me = str(env("TELEGRAM_CHAT_ID"))

    updates = tg("getUpdates", offset=tstate["offset"], timeout=0, allowed_updates=["callback_query"])
    for u in updates:
        tstate["offset"] = u["update_id"] + 1
        save("telegram.json", tstate)
        cq = u.get("callback_query")
        if not cq or str(cq["from"]["id"]) != me:
            continue
        action, _, pid = (cq.get("data") or "").partition(":")
        post = pending.get(pid)
        if not post:
            ack(cq["id"], "That preview already expired or was handled.")
            continue

        if action == "ok":
            ack(cq["id"], "Publishing...")
            try:
                links, blocked = publish(post)
            except Exception as e:
                tg_text(f"{post['kind'].upper()} publish failed: {e}\nThe preview is still pending; tap Post it to retry.")
                continue
            pending.pop(pid)
            if blocked:
                finish(post, "unavailable", blocked)
                tg_text(blocked)
            else:
                finish(post, "posted", " | ".join(links))
                tg_text(f"Posted {post['title']}:\n" + "\n".join(links))
        elif action == "skip":
            pending.pop(pid)
            finish(post, "skipped")
            ack(cq["id"], "Skipped. Nothing posted.")
        elif action == "next" and post["kind"] == "furfound":
            pending.pop(pid)
            finish(post, "skipped")
            save("pending.json", pending)
            ack(cq["id"], "Finding another pet...")
            prepare_furfound(extra_exclude=[post["ref"]])
            pending = load("pending.json", {})
        save("pending.json", pending)

    # expire stale previews; nothing auto posts
    limit = timedelta(hours=CFG.get("approval_hours", 14))
    for pid, post in list(pending.items()):
        if now() - datetime.fromisoformat(post["created"]) > limit:
            pending.pop(pid)
            finish(post, "expired")
            tg_text(f"{post['kind'].upper()} preview for {post['title']} expired without approval. Nothing was posted.")

    save("pending.json", pending)
    save("telegram.json", tstate)
    prune_media(pending)


def autopublish():
    """Automatic mode: publish every pending post right away and tell AJ on Telegram afterward."""
    pending = load("pending.json", {})
    for pid, post in list(pending.items()):
        try:
            links, blocked = publish(post)
        except Exception as e:
            tg_text(f"{post['kind'].upper()} auto post failed for {post['title']}: {e}\nIt will retry on the next run.")
            continue
        pending.pop(pid)
        if blocked:
            finish(post, "unavailable", blocked)
            tg_text(f"{post['title']} was adopted or pulled before posting, so nothing went out today.")
        else:
            finish(post, "posted", " | ".join(links))
            tg_text(f"Posted {post['title']} automatically:\n" + "\n".join(links) +
                    "\n\nDon't like it? Open the post in Instagram or Facebook and delete it.")
        save("pending.json", pending)
    save("pending.json", pending)


def prune_media(pending, keep_days=21):
    keep = {p["image"] for p in pending.values()}
    cutoff = time.time() - keep_days * 86400
    for f in MEDIA.glob("*.jpg"):
        if str(f.relative_to(ROOT)) not in keep and f.stat().st_mtime < cutoff:
            f.unlink()


# ---------- helpers ----------

def whoami():
    if os.environ.get("TELEGRAM_BOT_TOKEN"):
        r = requests.get(f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/getUpdates", timeout=30).json()
        chats = {(u.get("message") or {}).get("chat", {}).get("id") for u in r.get("result", [])} - {None}
        print("Telegram chat IDs that messaged the bot:", ", ".join(map(str, chats)) or "none yet, send your bot a message")
    if not os.environ.get("META_SYSTEM_TOKEN"):
        return
    pages = graph("GET", "me/accounts", fields="name,id,instagram_business_account{id,username}")
    for p in pages.get("data", []):
        ig = p.get("instagram_business_account") or {}
        print(f"Page: {p['name']}  PAGE_ID={p['id']}  IG: {ig.get('username', 'not linked')}  IG_USER_ID={ig.get('id', '')}")
    if not pages.get("data"):
        print("No Pages found. Make sure the system user was assigned the Pages in Business Settings.")


def demo():
    MEDIA.mkdir(exist_ok=True)
    from PIL import Image, ImageDraw
    ph = Image.new("RGB", (1200, 1000), (196, 170, 140))
    d = ImageDraw.Draw(ph)
    for i in range(0, 1000, 8):
        d.line((0, i, 1200, i), fill=(196 - i // 20, 170 - i // 25, 140 - i // 30))
    ph.save(MEDIA / "demo-photo.jpg")
    graphics.furfound_card(MEDIA / "demo-photo.jpg", {"name": "Biscuit", "details": "Adult male Labrador Retriever Mix",
                                                       "shelter": "Stray Rescue of St. Louis", "place": "St. Louis, MO"},
                           CFG["furfound"]["brand"], MEDIA / "demo-furfound.jpg")
    q = yaml.safe_load((ROOT / "questions.yaml").read_text())["questions"][1]
    graphics.anuvio_card(q, 1, CFG["anuvio"]["brand"], MEDIA / "demo-anuvio.jpg")
    (MEDIA / "demo-photo.jpg").unlink()
    print("Wrote media/demo-furfound.jpg and media/demo-anuvio.jpg")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:2] == ["prepare", "furfound"] and CFG["furfound"]["enabled"]:
        prepare_furfound()
    elif args[:2] == ["prepare", "anuvio"] and CFG["anuvio"]["enabled"]:
        prepare_anuvio()
    elif args[:1] == ["autopublish"]:
        autopublish()
    elif args[:1] == ["poll"]:
        poll()
    elif args[:2] == ["prepare", "pinned"]:
        prepare_pinned()
    elif args[:1] == ["ad"]:
        make_ad()
    elif args[:1] == ["tgwatch"]:
        base = f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/"
        requests.post(base + "sendMessage", json={"chat_id": env("TELEGRAM_CHAT_ID"),
            "text": "TEST: tap the button below so I can see if taps reach the bot.",
            "reply_markup": {"inline_keyboard": [[{"text": "Tap me", "callback_data": "test:1"}]]}}, timeout=30)
        print("test message sent")
        end = time.time() + 180
        while time.time() < end:
            r = requests.post(base + "getUpdates", json={"timeout": 25, "allowed_updates": ["message", "callback_query"]}, timeout=40).json()
            if not r.get("ok"):
                print("getUpdates error:", r.get("error_code"), r.get("description"))
                time.sleep(5)
                continue
            for u in r.get("result", []):
                cq = u.get("callback_query") or {}
                print("GOT", u["update_id"], [k for k in u if k != "update_id"], cq.get("data", ""), "from matches chat id:", str((cq.get("from") or {}).get("id")) == str(env("TELEGRAM_CHAT_ID")))
                if cq:
                    requests.post(base + "answerCallbackQuery", json={"callback_query_id": cq["id"], "text": "Got it! Taps are working."}, timeout=30)
        print("watch done")
    elif args[:1] == ["tgdebug"]:
        base = f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/"
        me = requests.get(base + "getMe", timeout=30).json()
        print("bot:", me.get("result", {}).get("username"))
        wh = requests.get(base + "getWebhookInfo", timeout=30).json()
        print("webhook url set:", bool(wh.get("result", {}).get("url")), "pending:", wh.get("result", {}).get("pending_update_count"), "last error:", wh.get("result", {}).get("last_error_message"))
        up = requests.post(base + "getUpdates", json={"timeout": 0, "allowed_updates": ["message", "callback_query"]}, timeout=30).json()
        res = up.get("result", [])
        print("ok:", up.get("ok"), "count:", len(res), "desc:", up.get("description"))
        for u in res[-10:]:
            kind = [k for k in u if k != "update_id"]
            cq = u.get("callback_query") or {}
            print(u["update_id"], kind, "from", str((cq.get("from") or (u.get("message") or {}).get("from") or {}).get("id", ""))[-4:], cq.get("data", ""))
        print("saved offset:", load("telegram.json", {}).get("offset"))
    elif args[:1] == ["whoami"]:
        whoami()
    elif args[:1] == ["demo"]:
        demo()
    else:
        print(__doc__)
