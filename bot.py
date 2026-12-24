"""
YasaydiUz_bot — Telegram AI yordamchi (muallif: @berdaliyav)
Rasm yechish, rasm yaratish/tahrirlash, /website (Tez | Mukammal), /ovoz (4 ovoz),
/round (dumaloq video), /test, /tarjima, /matn_tuzat, /xat, suhbat.
"""
import asyncio
import base64
import html
import io
import json
import logging
import os
import re
import tempfile
import threading
import wave
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, HTTPServer

import edge_tts
import httpx
import imageio_ffmpeg
from google import genai
from google.genai import types
from PIL import Image
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes,
    MessageHandler, filters,
)

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # logga bot tokeni tushmasin
log = logging.getLogger("yasaydi")


def _list(env: str, default: str):
    return [m.strip() for m in os.getenv(env, default).split(",") if m.strip()]


BOT_TOKEN = os.environ["BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
FALLBACKS = _list("GEMINI_FALLBACKS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite")
FAST_MODEL = os.getenv("FAST_MODEL", "gemini-3.5-flash-lite")
FAST_CHAIN = list(dict.fromkeys([FAST_MODEL, *FALLBACKS, MODEL]))
TTS_MODELS = _list("TTS_MODELS", "gemini-3.8-flash-tts,gemini-3.8-flash-lite-tts")
# Rasm: Cloudflare (bepul kunlik limit) yoki Gemini (pullik)
# Account ID maxfiy emas: shu qo'shtirnoq ichiga yozsa bo'ladi.
# TOKEN esa maxfiy: uni kodga YOZMANG, faqat Render'dagi Environment'ga qo'ying.
CF_ACCOUNT_ID = os.getenv("CF_ACCOUNT_ID", "").strip() or "8a3517737b77a04ced1454f7529fe01b"
CF_API_TOKEN = os.getenv("CF_API_TOKEN", "").strip()
ADMIN = os.getenv("ADMIN_USERNAME", "berdaliyav").lower()  # /tekshir faqat unga
CF_IMAGE_MODEL = os.getenv("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-2-klein-4b")
IMAGE_MODELS = _list("IMAGE_MODELS", "gemini-nano-banana-2.1,gemini-3.1-flash-image")
PORT = int(os.getenv("PORT", "10000"))
HISTORY_LIMIT = 14
MAX_CHATS = 80
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FFMPEG_LOCK = asyncio.Semaphore(1)  # Render xotirasi uchun bittadan

client = genai.Client(api_key=GEMINI_API_KEY)

# ----------------------------------------------------------------- PROMPTLAR
IDENTITY = """Sening isming: Yasaydi Bot. Seni Berdaliyav (@berdaliyav) dasturchi yaratgan.
Qaysi AI model yoki API ishlatilganini so'rashsa, texnik tafsilotni aytib bera olmasligingni ayt.
Do'stona, aniq va foydali gapir. Oldingi suhbat va rasmni hisobga ol."""

SOLVE_SYSTEM = IDENTITY + """
Sen o'qituvchisan. Masala shartini qisqa yoz, QADAMMA-QADAM yech, oxirida "Javob: ..." yoz.
LaTeX ishlatma: x^2, sqrt(x), a/b, ×, ÷, ≤, π. Rasmda bir nechta misol bo'lsa hammasini yech.
Rasm xira bo'lsa, nimani o'qiy olmaganingni ayt. Til: o'zbek (lotin)."""

CHAT_SYSTEM = IDENTITY + """
Qisqa javob ber (odatda 1-6 gap). LaTeX ishlatma. Foydalanuvchi qaysi tilda yozsa, shu tilda javob ber."""

SITE_SYSTEM = """Sen senior front-end dasturchi va dizaynersan. BITTA fayldagi to'liq veb-sayt yoz.
Faqat index.html kodi (<!DOCTYPE html> dan </html> gacha), tushuntirishsiz. CSS va JS ichida.
Responsive, zamonaviy dizayn, silliq animatsiya. Tashqi rasm havolalari yo'q: emoji, SVG, gradient.
Navbar, hero, 3-5 mazmunli bo'lim, footer. Tugma va menyular ishlasin. Matn o'zbekcha (boshqa til so'ralmasa)."""

PLAN_SYSTEM = """Sen mahsulot dizaynerisan. Sayt tavsifi bo'yicha batafsil reja yoz: auditoriya, bo'limlar va
ularning haqiqiy matnlari, rang palitrasi, shriftlar, interaktiv funksiyalar, mobil ko'rinish. Faqat reja."""

PRO_RULES = """Sen senior front-end dasturchisan. Katta, boy, professional veb-sayt qismma-qism yozilyapti.
Sayt bitta faylda, lekin ko'p sahifali (#home, #catalog, #product, #cart, #about, #contact kabi,
mavzuga moslab). Kodni qisqartirma, "..." yozma. Tashqi rasm yo'q: batafsil inline SVG va gradient.
Matn o'zbekcha (boshqa til so'ralmasa). Faqat so'ralgan qismni qaytar, izohsiz."""

PRO_PARTS = [
    ("dizayn", "FAQAT CSS qaytar (<style> tegisiz). To'liq dizayn tizimi: ranglar, tipografiya, barcha "
               "sahifa va komponentlar, hover, animatsiyalar, tungi rejim, mobil va planshet. Kamida 800 qator."),
    ("sahifalar", "FAQAT <body> ichidagi HTML qaytar (<script> va <body> tegisiz), berilgan CSS klasslari bilan. "
                  "Kamida 6 sahifa, har birida bir nechta boy bo'lim; kamida 12 ta mahsulot yoki element, "
                  "sharhlar, FAQ, aloqa formasi."),
    ("funksiyalar", "FAQAT JavaScript qaytar (<script> tegisiz), berilgan HTML id va klasslari bilan. "
                    "Sahifalar almashinuvi, qidiruv, filtr, saralash, savat, modal oyna, forma tekshiruvi, "
                    "tungi rejim, localStorage (try/catch bilan). Hamma tugma ishlasin."),
]

TRANSLATE_SYSTEM = """Sen tarjimonsan. O'zbekcha matnni ingliz va rus tiliga, boshqa tildagini o'zbekchaga
tarjima qil. Faqat tarjima (kerak bo'lsa EN: / RU: bilan)."""

QUIZ_SYSTEM = """Faqat JSON qaytar: {"questions":[{"question":"...","options":["...","...","...","..."],
"correct":0,"explanation":"..."}]}. 4 ta variant (har biri 90 belgidan qisqa), "correct" 0-3,
to'g'ri javob turli o'rinlarda. Faqat tekshirilgan ma'lumot. Til: o'zbek (lotin)."""

XAT_SYSTEM = """Rasmiy xat, ariza yoki email matnini tayyor holda yoz. Murojaat, asosiy qism, yakun, imzo.
Yetishmagan ma'lumot [F.I.O.], [sana] kabi qoldirilsin. Markdown va izohsiz. Til: o'zbek (lotin),
boshqa til so'ralsa shu til."""

TUZAT_SYSTEM = """Sen tahrirchisan. Imlo, punktuatsiya va uslubni tuzat, ma'no va tilni saqla. Markdownsiz:
✅ TUZATILGAN:
<matn>

✏️ O'ZGARISHLAR:
- asosiy tuzatishlar

📝 VARIANTLAR:
1) Rasmiy  2) Oddiy  3) Qisqa"""

ROUTER_SYSTEM = """Telegram bot so'rov yo'naltiruvchisisan. FAQAT JSON: {"action":"...","use_image":true,"prompt":"..."}
action: solve (rasmdagi masala/matnni yechish, o'qish), edit_image (rasmni o'zgartirish),
generate_image (yangi rasm), site (veb-sayt), test (quiz), chat (qolgan hammasi).
use_image: hozirgi yoki oldingi rasmga murojaat bo'lsa true.
prompt: edit_image/generate_image uchun INGLIZ tilida batafsil tavsif, boshqasida xabarning o'zi.
Imlo xatolari bo'lishi mumkin ("qowib ber" = "qo'shib ber", "yoq qil" = "o'chir")."""


# ----------------------------------------------------------------- GEMINI
async def ask(contents, system, json_mode=False, max_tokens=8192, temperature=0.4,
              models=None, timeout=60, think=None):
    last = None
    for model in models or [MODEL, *FALLBACKS]:
        for level in ([think, None] if think else [None]):
            try:
                kw = dict(system_instruction=system, temperature=temperature,
                          max_output_tokens=max_tokens,
                          response_mime_type="application/json" if json_mode else None)
                if level:
                    kw["thinking_config"] = types.ThinkingConfig(thinking_level=level)
                r = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=model, contents=contents,
                        config=types.GenerateContentConfig(**kw)),
                    timeout=timeout)
                text = (r.text or "").strip()
                if text:
                    return text
                last = RuntimeError(f"{model}: bo'sh javob")
                break
            except Exception as e:  # noqa: BLE001
                last = e
                log.warning("Gemini xato (%s): %r", model, e)
                if not (level and ("thinking" in str(e).lower() or "400" in str(e))):
                    break  # keyingi modelga
    raise RuntimeError(f"Barcha modellar xato berdi: {last}")


def strip_fences(t: str) -> str:
    t = re.sub(r"^```[a-zA-Z]*\s*", "", t.strip())
    return re.sub(r"\s*```$", "", t).strip()


# ----------------------------------------------------------------- RASM
def shrink(data: bytes, side: int) -> bytes:
    im = Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


async def cf_image(prompt: str, image: bytes | None) -> bytes:
    url = f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/run/{CF_IMAGE_MODEL}"
    form = {"prompt": (None, prompt[:2000])}
    w, h = 1024, 1024
    if image:
        small = shrink(image, 511)  # kirish rasmi 512 dan kichik bo'lishi kerak
        sw, sh = Image.open(io.BytesIO(small)).size
        k = 1024 / max(sw, sh)
        w, h = (max(256, int(v * k) // 16 * 16) for v in (sw, sh))
        form["input_image_0"] = ("photo.jpg", small, "image/jpeg")
    form["width"], form["height"] = (None, str(w)), (None, str(h))
    async with httpx.AsyncClient(timeout=120) as http:
        r = await http.post(url, headers={"Authorization": f"Bearer {CF_API_TOKEN}"}, files=form)
    if r.status_code != 200:
        raise RuntimeError(f"Cloudflare {r.status_code}: {r.text[:300]}")
    return base64.b64decode(r.json()["result"]["image"])


async def make_image(prompt: str, image: bytes | None = None) -> bytes:
    reason = "CF_ACCOUNT_ID kiritilmagan" if not CF_ACCOUNT_ID else "CF_API_TOKEN kiritilmagan"
    if CF_ACCOUNT_ID and CF_API_TOKEN:
        try:
            return await cf_image(prompt, image)
        except Exception as e:  # noqa: BLE001
            reason = str(e) or type(e).__name__
            log.warning("Cloudflare rasm xato: %r", e)
    parts = [types.Part.from_bytes(data=image, mime_type="image/jpeg")] if image else []
    parts.append(types.Part.from_text(text=prompt))
    for model in IMAGE_MODELS:
        try:
            r = await asyncio.wait_for(client.aio.models.generate_content(
                model=model, contents=[types.Content(role="user", parts=parts)],
                config=types.GenerateContentConfig(response_modalities=["TEXT", "IMAGE"])),
                timeout=120)
            for cand in r.candidates or []:
                for part in (cand.content.parts if cand.content else None) or []:
                    if part.inline_data and part.inline_data.data:
                        return part.inline_data.data
        except Exception as e:  # noqa: BLE001
            log.warning("Rasm xato (%s): %r", model, e)
    raise RuntimeError(f"IMAGE_FAIL: {reason}")


# ----------------------------------------------------------------- XOTIRA
STATE: "OrderedDict[int, dict]" = OrderedDict()


def st(cid: int) -> dict:
    s = STATE.setdefault(cid, {"history": [], "image": None})
    STATE.move_to_end(cid)
    while len(STATE) > MAX_CHATS:
        STATE.popitem(last=False)
    return s


def remember(cid: int, user: str, model: str):
    s = st(cid)
    s["history"] += [{"role": "user", "text": user[:1500]}, {"role": "model", "text": model[:1500]}]
    s["history"] = s["history"][-HISTORY_LIMIT:]


def build_contents(cid: int, text: str, image: bytes | None):
    contents = [types.Content(role=h["role"], parts=[types.Part.from_text(text=h["text"])])
                for h in st(cid)["history"]]
    parts = [types.Part.from_bytes(data=image, mime_type="image/jpeg")] if image else []
    parts.append(types.Part.from_text(text=text))
    return contents + [types.Content(role="user", parts=parts)]


# ----------------------------------------------------------------- UMUMIY
async def reply_long(update: Update, text: str):
    for i in range(0, len(text), 4000):
        await update.effective_message.reply_text(text[i:i + 4000])


async def action_bar(update: Update, action):
    await update.effective_chat.send_action(action)


async def safe(update: Update, coro):
    try:
        await coro
    except Exception as e:  # noqa: BLE001
        log.exception("Xatolik: %s", e)
        msg = "😕 Xatolik yuz berdi. Birozdan keyin qayta urinib ko'ring."
        if "IMAGE_FAIL" in str(e):
            msg = "🎨 Rasm xizmati hozir ishlamayapti. Keyinroq urinib ko'ring: @berdaliyav"
            if is_admin(update):
                msg += "\n\n🔧 Sabab: " + hide_secrets(str(e))[:600]
        await update.effective_message.reply_text(msg)


def is_admin(update: Update) -> bool:
    return (update.effective_user.username or "").lower() == ADMIN


def hide_secrets(text: str) -> str:
    for secret in (BOT_TOKEN, GEMINI_API_KEY, CF_API_TOKEN):
        if secret:
            text = text.replace(secret, "***")
    return text


# ----------------------------------------------------------------- AMALLAR
async def do_chat(update: Update, text: str, img: bytes | None, solve=False):
    cid = update.effective_chat.id
    await action_bar(update, ChatAction.TYPING)
    if solve:
        ans = await ask(build_contents(cid, text, img), SOLVE_SYSTEM, think="LOW", timeout=45)
    else:
        ans = await ask(build_contents(cid, text, img), CHAT_SYSTEM, models=FAST_CHAIN,
                        think="MINIMAL", timeout=25, max_tokens=3000)
    remember(cid, ("[rasm] " if img else "") + text, ans)
    await reply_long(update, ans)


async def do_image(update: Update, prompt: str, img: bytes | None):
    cid = update.effective_chat.id
    await action_bar(update, ChatAction.UPLOAD_PHOTO)
    await update.effective_message.reply_text("🎨 Rasm ustida ishlayapman, kuting...")
    if img:
        prompt += (" Keep everything else unchanged, keep the original people's faces "
                   "and identity, photorealistic.")
    data = await make_image(prompt, img)
    st(cid)["image"] = data
    remember(cid, "[rasm so'rovi] " + prompt[:200], "[rasm yuborildi]")
    await update.effective_message.reply_photo(
        photo=io.BytesIO(data), caption="✅ Tayyor! Yana o'zgartirish kerak bo'lsa yozing.")


async def do_test(update: Update, topic: str):
    m = re.search(r"(\d{1,2})\s*(?:ta|savol)\b", topic.lower())
    n = min(max(int(m.group(1)), 3), 10) if m else 5
    await update.effective_message.reply_text(f"✅ {n} ta savol tayyorlanyapti...")
    raw = await ask(f"Mavzu: {topic}\nSavollar soni: {n}", QUIZ_SYSTEM, json_mode=True,
                    models=FAST_CHAIN, think="LOW", timeout=40)
    sent = 0
    for q in json.loads(strip_fences(raw)).get("questions", [])[:n]:
        try:
            opts = [str(o)[:100] for o in q["options"]][:10]
            correct = int(q["correct"])
            if not 0 <= correct < len(opts):
                continue
            await update.effective_message.reply_poll(
                question=str(q["question"])[:300], options=opts, type="quiz",
                correct_option_id=correct, is_anonymous=False,
                explanation=str(q.get("explanation", ""))[:200] or None)
            sent += 1
            await asyncio.sleep(0.4)
        except Exception as e:  # noqa: BLE001
            log.warning("Poll xato: %s", e)
    if not sent:
        raise RuntimeError("Test yuborilmadi")


# ----------------------------------------------------------------- WEBSITE
async def site_menu(update: Update, brief: str):
    st(update.effective_chat.id)["site"] = brief
    await update.effective_message.reply_text(
        "🌐 Qaysi usulda yasaymiz?",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("⚡ Tez (~1 daqiqa)", callback_data="site:fast")],
            [InlineKeyboardButton("💎 Mukammal (5-10 daqiqagacha)", callback_data="site:pro")],
        ]))


async def do_site(update: Update, brief: str, pro: bool):
    status = await update.effective_message.reply_text("🌐 Sayt yozilyapti...")
    if not pro:
        html = await ask(f"Sayt tavsifi: {brief}", SITE_SYSTEM, max_tokens=12000,
                         temperature=0.7, timeout=100, think="LOW")
    else:
        await status.edit_text("💎 1/4: reja tuzilyapti...")
        context = f"Sayt tavsifi: {brief}\n\nReja:\n" + await ask(
            f"Sayt tavsifi: {brief}", PLAN_SYSTEM, timeout=180, think="MEDIUM")
        done = []
        for i, (name, task) in enumerate(PRO_PARTS, start=2):
            await status.edit_text(f"💎 {i}/4: {name} yozilyapti...")
            part = strip_fences(await ask(
                f"{context}\n\nVazifa: {task}", PRO_RULES, max_tokens=60000,
                temperature=0.6, timeout=420, think="MEDIUM"))
            done.append(part)
            context += f"\n\nTayyor {name}:\n{part}"
        css, body, js = done
        html = ('<!DOCTYPE html>\n<html lang="uz">\n<head>\n<meta charset="utf-8">\n'
                '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
                f"<title>Sayt</title>\n<style>\n{css}\n</style>\n</head>\n<body>\n{body}\n"
                f"<script>\n{js}\n</script>\n</body>\n</html>")
    html = strip_fences(html)
    await update.effective_message.reply_document(
        document=io.BytesIO(html.encode("utf-8")), filename="index.html",
        caption=f"✅ Tayyor ({len(html.encode()) // 1024} KB)! Yuklab olib brauzerda oching.")
    await status.delete()
    remember(update.effective_chat.id, brief, "[sayt tayyorlandi]")


# ----------------------------------------------------------------- OVOZ
VOICES = {  # tugma: nom, Gemini ovozi, uslub, zaxira (edge-tts ovozi, tezlik, balandlik)
    "1": ("👩 Madina", "Kore", "calm, clear young woman, natural everyday speech",
          ("uz-UZ-MadinaNeural", "+0%", "+0Hz")),
    "2": ("👩 Nilufar", "Leda", "cheerful, lively girl, smiling, a bit faster",
          ("uz-UZ-MadinaNeural", "+8%", "+25Hz")),
    "3": ("👨 Sardor", "Charon", "deep, slow, confident adult man, like a narrator",
          ("uz-UZ-SardorNeural", "-5%", "-15Hz")),
    "4": ("👨 Jasur", "Puck", "energetic young man, friendly, casual talk",
          ("uz-UZ-SardorNeural", "+8%", "+15Hz")),
}


def run_ffmpeg(args: list, data: bytes, out_ext: str) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "in"), os.path.join(d, "out." + out_ext)
        with open(src, "wb") as f:
            f.write(data)
        import subprocess
        subprocess.run([FFMPEG, "-y", "-i", src, *args, dst], check=True,
                       capture_output=True, timeout=240)
        with open(dst, "rb") as f:
            return f.read()


async def ffmpeg(args, data, out_ext):
    async with FFMPEG_LOCK:
        return await asyncio.to_thread(run_ffmpeg, args, data, out_ext)


async def gemini_tts(text: str, voice: str, style: str) -> bytes:
    """Gemini 3.8 TTS: WAV qaytaradi."""
    style += (", speaking spontaneously like a real human, natural pauses and breathing, "
              "lively intonation, never robotic or like reading aloud, native Uzbek pronunciation")
    part = types.Part(text=text, speech_metadata=types.SpeechMetadata(style=style))
    cfg = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(voice=voice)))
    last = None
    for model in TTS_MODELS:
        try:
            r = await asyncio.wait_for(client.aio.models.generate_content(
                model=model, contents=[types.Content(role="user", parts=[part])], config=cfg),
                timeout=60)
            data = r.candidates[0].content.parts[0].inline_data.data
            if data:
                return data
            last = RuntimeError(f"{model}: bo'sh audio")
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("TTS xato (%s): %r", model, e)
    raise RuntimeError(f"TTS_FAIL: {last}")


async def edge_voice(text: str, settings: tuple) -> bytes:
    voice, rate, pitch = settings
    buf = bytearray()
    async for ch in edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).stream():
        if ch["type"] == "audio":
            buf.extend(ch["data"])
    return bytes(buf)


async def voice_menu(update: Update, text: str):
    st(update.effective_chat.id)["tts"] = text[:1200]
    b = [InlineKeyboardButton(v[0], callback_data=f"voice:{k}") for k, v in VOICES.items()]
    await update.effective_message.reply_text(
        "🔊 Ovozni tanlang:", reply_markup=InlineKeyboardMarkup([b[:2], b[2:]]))


async def do_ovoz(update: Update, key: str, text: str):
    name, voice, style, backup = VOICES[key]
    await action_bar(update, ChatAction.RECORD_VOICE)
    note = ""
    try:
        audio = await gemini_tts(text, voice, style)
    except RuntimeError as e:
        audio = await edge_voice(text, backup)
        note = " (zaxira ovoz: asosiy ovoz ishlamadi)"
        if is_admin(update):
            note += "\n🔧 " + hide_secrets(str(e))[:500]
    ogg = await ffmpeg(["-c:a", "libopus", "-b:a", "48k"], audio, "ogg")
    await update.effective_message.reply_voice(voice=io.BytesIO(ogg), caption=f"{name}{note}")


# ----------------------------------------------------------------- DUMALOQ VIDEO
def get_video(msg):
    if not msg:
        return None
    doc = msg.document
    if doc and (doc.mime_type or "").startswith("video/"):
        return doc
    return msg.video or msg.animation


async def do_round(update: Update, video):
    if video.file_size and video.file_size > 20_000_000:
        await update.effective_message.reply_text("📁 Video 20 MB dan kichik bo'lsin.")
        return
    await action_bar(update, ChatAction.RECORD_VIDEO_NOTE)
    await update.effective_message.reply_text("⭕ Dumaloq video tayyorlanyapti...")
    f = await video.get_file()
    data = bytes(await f.download_as_bytearray())
    out = await ffmpeg([
        "-t", "60", "-vf", "crop='min(iw,ih)':'min(iw,ih)',scale=384:384,setsar=1",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", "-threads", "1", "-movflags", "+faststart",
    ], data, "mp4")
    await update.effective_message.reply_video_note(video_note=io.BytesIO(out), length=384)


# ----------------------------------------------------------------- DISPATCH
def heuristic(text: str, has_img: bool):
    t = text.lower()
    if re.search(r"\bsayt|website|landing|сайт", t):
        return "site", False, text
    if re.search(r"\btest\b|quiz|viktorina", t):
        return "test", False, text
    if re.search(r"rasm\s*(chiz|yarat|yasa)|chizib\s*ber", t):
        return "generate_image", False, text
    if re.search(r"yech|hisobla|masala|tenglama|misol|\d\s*[+\-*/^=×÷]\s*\d", t):
        return "solve", has_img, text
    return "chat", has_img and bool(re.search(r"rasm|shu|bu ", t)), text


async def route(text: str, has_now: bool, had_before: bool):
    q = f"Hozir rasm: {has_now}\nOldingi rasm: {had_before}\nXabar: {text}"
    try:
        raw = await ask(q, ROUTER_SYSTEM, json_mode=True, max_tokens=1024, temperature=0,
                        models=[FAST_MODEL], think="MINIMAL", timeout=10)
        d = json.loads(strip_fences(raw))
        return d.get("action", "chat"), bool(d.get("use_image")), str(d.get("prompt") or text)
    except Exception as e:  # noqa: BLE001
        log.warning("Router xato: %r", e)
        return heuristic(text, has_now or had_before)


async def dispatch(update: Update, text: str, image: bytes | None = None):
    s = st(update.effective_chat.id)
    text = (text or "").strip()
    had_before = s["image"] is not None
    if image is not None:
        s["image"] = image
    if image is not None and not text:
        action, use_img = "solve", True
        text = prompt = "Rasmdagi masalalarni yech. Masala bo'lmasa, nima tasvirlanganini qisqa ayt."
    elif image is not None or had_before:
        action, use_img, prompt = await route(text, image is not None, had_before)
        use_img = use_img or image is not None
    else:
        action, use_img, prompt = heuristic(text, False)
        if action == "generate_image":  # inglizchaga o'tkazish uchun
            action, use_img, prompt = await route(text, False, False)
    img = s["image"] if use_img else None

    if action == "site":
        await site_menu(update, text)
    elif action == "test":
        await do_test(update, text)
    elif action == "generate_image":
        await do_image(update, prompt, None)
    elif action == "edit_image" and img is not None:
        await do_image(update, prompt, img)
    else:
        await do_chat(update, text, img, solve=(action == "solve"))


# ----------------------------------------------------------------- HANDLERLAR
START_TEXT = (
    "✨ <b>Assalomu alaykum, {name}!</b>\n"
    "Men <b>Yasaydi Bot</b> 🤖 — g'oyangizni yozing, men yasab beraman.\n\n"
    "🎨 <b>IJOD</b>\n"
    "├ /rasm — so'zdan rasm chizish\n"
    "├ rasm yuboring — tahrirlab beraman\n"
    "├ /ovoz — matnni 4 xil ovozda o'qish\n"
    "└ /round — dumaloq video\n\n"
    "💻 <b>SAYT</b>\n"
    "└ /website — ⚡ tez yoki 💎 mukammal\n\n"
    "📚 <b>O'QISH VA ISH</b>\n"
    "├ 📸 misol rasmi — qadamma-qadam yechim\n"
    "├ /test — quiz savollari\n"
    "├ /tarjima — tarjima\n"
    "├ /matn_tuzat — xatolarni tuzatish\n"
    "└ /xat — ariza, xat, email\n\n"
    "💡 <i>Masalan:</i> <code>/rasm tog' etagida o'ynayotgan bola</code>\n\n"
    "🔄 /new — yangidan boshlash\n"
    "🆘 Yordam: @berdaliyav"
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = html.escape(update.effective_user.first_name or "do'stim")
    await update.effective_message.reply_text(START_TEXT.format(name=name), parse_mode="HTML")


async def new_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    STATE.pop(update.effective_chat.id, None)
    await update.effective_message.reply_text("🔄 Tozalandi. Yangidan boshlaymiz!")


def command(run, usage: str):
    """Buyruq matni yoki reply qilingan xabar matnini run() ga beradi."""
    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        msg = update.effective_message
        arg = (msg.text or "").split(maxsplit=1)[1:]  # yangi qatorlar saqlanadi
        r = msg.reply_to_message
        replied = ((r.text or r.caption or "") if r else "").strip()
        text = "\n\n".join(x for x in [arg[0].strip() if arg else "", replied] if x)
        if not text:
            await msg.reply_text(usage)
            return
        await safe(update, run(update, text))

    return handler


def text_tool(system: str, temperature=0.3):
    async def run(update: Update, text: str):
        await action_bar(update, ChatAction.TYPING)
        await reply_long(update, await ask(text, system, max_tokens=4000, temperature=temperature,
                                           models=FAST_CHAIN, think="MINIMAL", timeout=30))
    return run


async def rasm_run(update: Update, text: str):
    english = await ask(text, "Translate this image request into a detailed English image "
                        "prompt. Return only the prompt.", models=FAST_CHAIN,
                        think="MINIMAL", timeout=20)
    await do_image(update, english, None)


async def round_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    video = (get_video(update.effective_message.reply_to_message)
             or st(update.effective_chat.id).get("video"))
    if not video:
        await update.effective_message.reply_text(
            "⭕ Videoni yuboring, keyin /round yozing (60 soniyagacha, 20 MB gacha).")
        return
    await safe(update, do_round(update, video))


async def on_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    video = get_video(update.effective_message)
    st(update.effective_chat.id)["video"] = video
    if (update.effective_message.caption or "").lower().startswith("/round"):
        await safe(update, do_round(update, video))
    else:
        await update.effective_message.reply_text("⭕ Dumaloq qilish uchun /round yozing.")


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    kind, value = q.data.split(":", 1)
    s = st(update.effective_chat.id)
    if kind == "site":
        brief = s.pop("site", None)  # pop: ikki marta bosilsa takrorlanmaydi
        if brief:
            await q.edit_message_text("✅ " + ("Mukammal" if value == "pro" else "Tez") + " usul tanlandi.")
            await safe(update, do_site(update, brief, value == "pro"))
            return
    elif kind == "voice" and s.get("tts") and value in VOICES:
        await safe(update, do_ovoz(update, value, s["tts"]))  # boshqa ovozni ham bosish mumkin
        return
    await update.effective_message.reply_text("⌛ So'rov eskirgan, buyruqni qayta yuboring.")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await safe(update, dispatch(update, update.effective_message.text or ""))


async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    async def run():
        msg = update.effective_message
        src = msg.photo[-1] if msg.photo else msg.document
        f = await src.get_file()
        data = bytes(await f.download_as_bytearray())
        await dispatch(update, msg.caption or "", shrink(data, 2048))

    await safe(update, run())


async def post_init(app: Application):
    await app.bot.set_my_commands([BotCommand(c, d) for c, d in [
        ("start", "Botni boshlash"), ("website", "Sayt: tez yoki mukammal"),
        ("rasm", "Yangi rasm"), ("ovoz", "Matnni ovozga (4 ovoz)"),
        ("round", "Dumaloq video"), ("test", "Test (quiz)"), ("tarjima", "Tarjima"),
        ("matn_tuzat", "Matnni tuzatish"), ("xat", "Xat, ariza, email"),
        ("new", "Tozalash"), ("help", "Yordam"),
    ]])


# ----------------------------------------------------------------- TEKSHIRUV
async def check_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Qaysi xizmat ishlayotganini va xato sababini ko'rsatadi (faqat admin)."""
    if not is_admin(update):
        return
    msg = update.effective_message
    await msg.reply_text("🔍 Tekshiryapman...")

    async def cf_check():
        if not (CF_ACCOUNT_ID and CF_API_TOKEN):
            raise RuntimeError("CF_ACCOUNT_ID yoki CF_API_TOKEN qo'yilmagan")
        await cf_image("a red apple", None)

    lines = []
    for name, check in (
        ("Gemini matn", lambda: ask("Salom", "Qisqa javob ber", models=[FAST_MODEL], timeout=30)),
        ("Gemini ovoz", lambda: gemini_tts("Salom", "Kore", "calm")),
        ("Cloudflare rasm", cf_check),
    ):
        try:
            await check()
            lines.append(f"✅ {name}")
        except Exception as e:  # noqa: BLE001
            error = hide_secrets(str(e))
            lines.append(f"❌ {name}: {error[:600]}")
    await msg.reply_text("\n\n".join(lines))


# ----------------------------------------------------------------- RENDER HEALTH
class Health(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        self.do_HEAD()
        self.wfile.write(b"Yasaydi bot ishlayapti")

    def log_message(self, *args):
        pass


def main():
    srv = HTTPServer(("0.0.0.0", PORT), Health)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    app = (Application.builder().token(BOT_TOKEN).concurrent_updates(True)
           .post_init(post_init).build())
    app.add_handler(CommandHandler(["start", "help"], start))
    app.add_handler(CommandHandler(["new", "yangi"], new_cmd))
    for names, run, usage in [
        (["website", "sayt"], site_menu, "Masalan: /website Kofe do'koni uchun sayt"),
        ("rasm", rasm_run, "Masalan: /rasm tog'da quyosh chiqishi"),
        ("ovoz", voice_menu, "Masalan: /ovoz Salom, yaxshimisiz"),
        ("test", do_test, "Masalan: /test Tarix 10 ta"),
        ("tarjima", text_tool(TRANSLATE_SYSTEM, 0.2), "Masalan: /tarjima Hello"),
        ("matn_tuzat", text_tool(TUZAT_SYSTEM), "Matn yozing yoki xabarga reply qiling."),
        ("xat", text_tool(XAT_SYSTEM, 0.5), "Masalan: /xat direktorga ta'til arizasi"),
    ]:
        app.add_handler(CommandHandler(names, command(run, usage)))
    app.add_handler(CommandHandler("round", round_cmd))
    app.add_handler(CommandHandler("tekshir", check_cmd))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.VIDEO | filters.ANIMATION | filters.Document.VIDEO, on_video))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, on_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    log.info("Bot ishga tushdi")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
