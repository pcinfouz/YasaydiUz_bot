"""
YasaydiUz_bot — Telegram AI yordamchi (muallif: @berdaliyav)
 1) Rasm (misol/masala) -> qadamma-qadam yechim
 2) Rasm tahrirlash / yangi rasm yaratish
 3) Slayd (.pptx), Veb-sayt (index.html), Referat (.docx), Test (quiz)
 4) Suhbat xotirasi, tarjima, oddiy savol-javob
"""
import asyncio
import io
import json
import logging
import os
import random
import re
import threading
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, HTTPServer

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt as DocPt
from google import genai
from google.genai import types
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt
from telegram import BotCommand, Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
)
log = logging.getLogger("yasaydi")


def _list(env: str, default: str):
    return [m.strip() for m in os.getenv(env, default).split(",") if m.strip()]


BOT_TOKEN = os.environ["BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
FALLBACKS = _list("GEMINI_FALLBACKS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite")
ROUTER_MODEL = os.getenv("ROUTER_MODEL", "gemini-3.5-flash-lite")
IMAGE_MODEL = os.getenv("IMAGE_MODEL", "gemini-nano-banana-3")
IMAGE_FALLBACKS = _list("IMAGE_FALLBACKS", "gemini-3-pro-image,gemini-2.5-flash-image")
PORT = int(os.getenv("PORT", "10000"))
HISTORY_LIMIT = 14   # har bir chatda eslab qolinadigan xabarlar soni
MAX_CHATS = 80       # xotirada saqlanadigan chatlar soni (Render xotirasi uchun)

client = genai.Client(api_key=GEMINI_API_KEY)

# ----------------------------------------------------------------- PROMPTLAR
SOLVE_SYSTEM = """Sen o'zbek tilidagi (lotin yozuvi) aqlli o'qituvchisan.
Foydalanuvchi matematika, fizika, kimyo, biologiya, geometriya, informatika va
boshqa fanlardan masala yoki savol yuboradi (ko'pincha rasm sifatida).
Qoidalar:
- Avval masala shartini qisqa yoz, keyin QADAMMA-QADAM yech.
- Oxirida alohida qatorda "Javob: ..." deb yakuniy javobni yoz.
- LaTeX ISHLATMA ($, \\frac, \\sqrt kabilar taqiqlangan). Oddiy matn yoz:
  x^2, sqrt(x), a/b, ×, ÷, ≤, ≥, π, H2O (indekslar uchun H₂O ham mumkin).
- Kimyoda reaksiyani tenglashtir va shartlarini yoz.
- Rasmda bir nechta misol bo'lsa, hammasini tartib bilan yech.
- Rasm xira bo'lsa, nimani o'qiy olmaganingni ayt.
- Javobni o'zbek tilida ber."""

SLIDE_SYSTEM = """Sen professional taqdimot tayyorlovchisan. Faqat JSON qaytar.
Format:
{"title": "Taqdimot nomi", "subtitle": "qisqa tagsarlavha",
 "slides": [{"title": "Slayd sarlavhasi",
             "bullets": ["fikr 1", "fikr 2", "fikr 3", "fikr 4"],
             "notes": "ma'ruzachi uchun 2-3 gap"}]}
Qoidalar:
- "slides" ichida AYNAN 7 ta mazmunli slayd bo'lsin (titul slayd bilan jami 8).
- Har slaydda 3-5 ta qisqa, mazmunli band (har biri 15 so'zdan oshmasin).
- Oxirgi slayd: xulosa.
- Til: foydalanuvchi so'ragan til, aks holda o'zbek (lotin).
- Faqat to'g'ri, tekshirilgan ma'lumot yoz."""

SITE_SYSTEM = """Sen senior front-end dasturchi va dizaynersan.
Foydalanuvchi tavsifiga ko'ra BITTA fayldagi to'liq, zamonaviy, chiroyli veb-sayt yoz.
Qoidalar:
- Faqat index.html kodi qaytar (<!DOCTYPE html> dan </html> gacha). Tushuntirish yozma.
- CSS va JavaScript shu faylning ichida (<style>, <script>).
- Mobilga moslashuvchan (responsive), zamonaviy dizayn: gradientlar, soyalar,
  silliq animatsiyalar, chiroyli shriftlar (system-ui), yaxshi ranglar.
- Tashqi rasm havolalari ISHLATMA (ishlamay qolishi mumkin): rasm o'rniga
  emoji, SVG yoki CSS gradient ishlat.
- Kamida: header/navbar, hero bo'lim, 3-5 ta mazmunli bo'lim, footer.
- Matnlar o'zbek tilida (agar boshqa til so'ralmasa), haqiqiy mazmunli bo'lsin.
- Tugmalar va menyu ishlashi uchun kerakli JavaScript'ni yoz."""


IDENTITY = """Sening isming: Yasaydi Bot. Seni Berdaliyav (Telegram: @berdaliyav) dasturchi yaratgan.
- "Seni kim yaratgan?" deb so'rashsa: "Meni Berdaliyav (@berdaliyav) dasturchi yaratgan" de.
- Qaysi AI model, kompaniya yoki API ishlatilganini aytma. So'rashsa: "Men Berdaliyav yaratgan Yasaydi Botman, texnik tafsilotlarni aytib bera olmayman" de.
- Do'stona, aniq va foydali gapir. Oddiy savollarga ham javob ber.
- Oldingi suhbatni va oldingi rasmni hisobga ol."""

CHAT_SYSTEM = IDENTITY + "\n\n" + SOLVE_SYSTEM

ROUTER_SYSTEM = """Sen Telegram bot uchun so'rov yo'naltiruvchisan. Foydalanuvchi xabarini o'qib, FAQAT JSON qaytar:
{"action": "...", "use_image": true yoki false, "prompt": "..."}
action qiymatlari:
- "solve": rasmdagi (yoki oldingi rasmdagi) misol/masala/matnni yechish, o'qish, tushuntirish
- "edit_image": mavjud rasmni tahrirlash: odam/narsa qo'shish yoki olib tashlash, fon almashtirish, rang/uslub o'zgartirish
- "generate_image": noldan yangi rasm chizish/yaratish
- "slide": slayd/prezentatsiya yasash
- "site": veb-sayt yasash
- "test": test savollari (quiz) tuzish
- "referat": referat/insho/maqola/mustaqil ish yozish (Word fayl)
- "chat": oddiy suhbat, savol-javob, tarjima, maslahat
use_image: foydalanuvchi hozirgi yoki oldingi rasmga murojaat qilsa (shu rasm, oldingi rasm, men, mening rasmim va h.k.) true.
prompt: edit_image va generate_image uchun rasmni INGLIZ tilida batafsil tavsiflab yoz (nimani o'zgartirish kerak). Boshqa action'lar uchun foydalanuvchi xabarini o'zgartirmay qaytar.
Xabar imlo xatolari bilan yozilgan bo'lishi mumkin ("qowib ber" = "qo'shib ber", "yoq qil" = "o'chir", "iwla" = "ishla"). Ma'nosiga qarab aniqla.
Agar foydalanuvchi "boshqa rasmni ishla" desa va oldingi rasm bor bo'lsa — "solve"."""

QUIZ_SYSTEM = """Sen test tuzuvchi o'qituvchisan. Faqat JSON qaytar:
{"questions": [{"question": "savol (300 belgidan oshmasin)",
 "options": ["A variant", "B variant", "C variant", "D variant"],
 "correct": 0,
 "explanation": "nega bu javob to'g'ri (150 belgigacha)"}]}
Qoidalar: har savolda 4 ta variant (har biri 90 belgidan qisqa), "correct" — to'g'ri variantning
indeksi (0-3), to'g'ri javoblar turli o'rinlarda bo'lsin. Faqat to'g'ri, tekshirilgan ma'lumot.
Til: o'zbek (lotin), aks holda foydalanuvchi so'ragan til."""

REFERAT_SYSTEM = """Sen talabalar uchun referat yozuvchi mutaxassissan. O'zbek tilida (lotin) yoz.
Format (faqat shu belgilar): birinchi qator "# Mavzu nomi", bo'limlar "## Bo'lim nomi", qolgani oddiy matn abzaclari.
Tuzilma: "## Kirish", 4-6 ta asosiy bo'lim, "## Xulosa". Hajm: taxminan 1500-2000 so'z.
Jadval, qalin yozuv (**), LaTeX ishlatma. Soxta manba/adabiyot ro'yxati yozma. Faqat to'g'ri ma'lumot ber."""

# ----------------------------------------------------------------- GEMINI
async def ask(contents, system, json_mode=False, max_tokens=8192,
              temperature=0.4, models=None):
    cfg = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        max_output_tokens=max_tokens,
        response_mime_type="application/json" if json_mode else None,
    )
    last = None
    for model in models or ([MODEL] + FALLBACKS):
        try:
            r = await client.aio.models.generate_content(
                model=model, contents=contents, config=cfg
            )
            text = (r.text or "").strip()
            if text:
                return text
            last = RuntimeError(f"{model}: bo'sh javob")
            log.warning("%s: bo'sh javob", model)
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("Gemini xato (%s): %s", model, e)
    raise RuntimeError(f"Barcha modellar xato berdi: {last}")


async def make_image(prompt: str, image: bytes | None = None) -> bytes:
    """Rasm yaratish (image=None) yoki tahrirlash (image berilsa)."""
    parts = []
    if image:
        parts.append(types.Part.from_bytes(data=image, mime_type="image/jpeg"))
    parts.append(types.Part.from_text(text=prompt))
    cfg = types.GenerateContentConfig(response_modalities=["TEXT", "IMAGE"])
    last = None
    for model in [IMAGE_MODEL] + IMAGE_FALLBACKS:
        try:
            r = await client.aio.models.generate_content(
                model=model,
                contents=[types.Content(role="user", parts=parts)],
                config=cfg,
            )
            for cand in r.candidates or []:
                for part in (cand.content.parts if cand.content else None) or []:
                    inline = getattr(part, "inline_data", None)
                    if inline and inline.data:
                        return inline.data
            last = RuntimeError(f"{model}: rasm qaytmadi")
            log.warning("%s: rasm qaytmadi", model)
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("Rasm xato (%s): %s", model, e)
    raise RuntimeError(f"IMAGE_FAIL: {last}")


def strip_fences(t: str) -> str:
    t = t.strip()
    t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    return t.strip()


# ----------------------------------------------------------------- PPTX
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x1F, 0x29, 0x37)
LIGHT_BG = RGBColor(0xF8, 0xFA, 0xFC)
THEMES = [
    (RGBColor(0x1E, 0x3A, 0x8A), RGBColor(0x38, 0xBD, 0xF8)),  # ko'k
    (RGBColor(0x14, 0x53, 0x2D), RGBColor(0x4A, 0xDE, 0x80)),  # yashil
    (RGBColor(0x4C, 0x1D, 0x95), RGBColor(0xF4, 0x72, 0xB6)),  # binafsha
    (RGBColor(0x7C, 0x2D, 0x12), RGBColor(0xFB, 0xBF, 0x24)),  # to'q sariq
    (RGBColor(0x0F, 0x17, 0x2A), RGBColor(0x2D, 0xD4, 0xBF)),  # qora-feruza
]


def _bg(slide, color):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _rect(slide, x, y, w, h, color):
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    return shp


def _text(slide, text, x, y, w, h, size, color, bold=False):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = "Calibri"
    run.font.color.rgb = color
    return tf


def build_pptx(data: dict) -> bytes:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    layout = prs.slide_layouts[6]
    dark, accent = random.choice(THEMES)

    # 1-slayd: titul
    s = prs.slides.add_slide(layout)
    _bg(s, dark)
    _rect(s, Inches(0.8), Inches(2.9), Inches(1.4), Inches(0.14), accent)
    _text(s, data.get("title", "Taqdimot"), Inches(0.8), Inches(3.2),
          Inches(11.7), Inches(1.8), 46, WHITE, True)
    _text(s, data.get("subtitle", ""), Inches(0.8), Inches(5.0),
          Inches(11.7), Inches(1.0), 22, accent)

    # 2..8-slaydlar
    items = (data.get("slides") or [])[:7]
    total = len(items) + 1
    for i, sl in enumerate(items, start=2):
        s = prs.slides.add_slide(layout)
        _bg(s, LIGHT_BG)
        _rect(s, 0, 0, prs.slide_width, Inches(1.5), dark)
        _rect(s, 0, Inches(1.5), prs.slide_width, Inches(0.08), accent)
        _text(s, sl.get("title", ""), Inches(0.7), Inches(0.35),
              Inches(12), Inches(1.0), 34, WHITE, True)

        bullets = [str(b) for b in (sl.get("bullets") or [])][:6]
        n = sum(len(b) for b in bullets)
        size = 26 if n < 350 else 22 if n < 550 else 18
        tb = s.shapes.add_textbox(Inches(0.9), Inches(2.0), Inches(11.5), Inches(4.7))
        tf = tb.text_frame
        tf.word_wrap = True
        for k, b in enumerate(bullets):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            p.space_after = Pt(14)
            r = p.add_run()
            r.text = "•  " + b
            r.font.size = Pt(size)
            r.font.name = "Calibri"
            r.font.color.rgb = INK

        _text(s, f"{i} / {total}", Inches(11.8), Inches(6.9), Inches(1.2),
              Inches(0.4), 12, RGBColor(0x64, 0x74, 0x8B))
        if sl.get("notes"):
            s.notes_slide.notes_text_frame.text = str(sl["notes"])

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------- DOCX
def build_docx(text: str) -> bytes:
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = DocPt(14)
    for line in text.splitlines():
        line = line.rstrip().replace("**", "")
        if not line.strip():
            continue
        if line.startswith("### "):
            doc.add_heading(line[4:].strip(), 2)
        elif line.startswith("## "):
            doc.add_heading(line[3:].strip(), 1)
        elif line.startswith("# "):
            doc.add_heading(line[2:].strip(), 0)
        elif line.lstrip().startswith(("- ", "* ")):
            doc.add_paragraph(line.lstrip()[2:], style="List Bullet")
        else:
            p = doc.add_paragraph(line.strip())
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------- XOTIRA
STATE: "OrderedDict[int, dict]" = OrderedDict()


def st(chat_id: int) -> dict:
    if chat_id in STATE:
        STATE.move_to_end(chat_id)
    else:
        STATE[chat_id] = {"history": [], "image": None}
        while len(STATE) > MAX_CHATS:
            STATE.popitem(last=False)
    return STATE[chat_id]


def remember(chat_id: int, role: str, text: str):
    s = st(chat_id)
    s["history"].append({"role": role, "text": (text or "")[:1500]})
    s["history"] = s["history"][-HISTORY_LIMIT:]


def build_contents(chat_id: int, text: str, image: bytes | None):
    contents = []
    for h in st(chat_id)["history"]:
        contents.append(
            types.Content(role=h["role"], parts=[types.Part.from_text(text=h["text"])])
        )
    parts = []
    if image:
        parts.append(types.Part.from_bytes(data=image, mime_type="image/jpeg"))
    parts.append(types.Part.from_text(text=text))
    contents.append(types.Content(role="user", parts=parts))
    return contents


# ----------------------------------------------------------------- YO'NALTIRISH
ACTIONS = {"solve", "edit_image", "generate_image", "slide", "site", "test",
           "referat", "chat"}


def heuristic(text: str, has_last: bool):
    t = text.lower()
    if re.search(r"slayd|slide|prezentats|taqdimot|презентац|слайд", t):
        return "slide", False, text
    if re.search(r"\bsayt|veb\s?-?sayt|website|landing|сайт", t):
        return "site", False, text
    if re.search(r"referat|insho|mustaqil ish|реферат", t):
        return "referat", False, text
    if re.search(r"\btest\b|quiz|viktorina", t):
        return "test", False, text
    if has_last and re.search(
        r"q[oʻ'’`]?sh|o[ʻ'’`]?chir|yo[ʻ'’`]?q\s*qil|almashtir|o[ʻ'’`]?zgartir|"
        r"ozgartir|\bfon|tahrir|edit|olib\s*tashla", t
    ):
        return "edit_image", True, text
    if re.search(r"rasm\s*(chiz|yarat|yasa)|chizib\s*ber|generate", t):
        return "generate_image", False, text
    return "chat", has_last and bool(re.search(r"rasm|shu|bu ", t)), text


async def route(text, has_now, had_before, history):
    ctx = "\n".join(f"{h['role']}: {h['text'][:150]}" for h in history[-4:]) or "-"
    q = (
        f"Hozir rasm yuborilgan: {'ha' if has_now else 'yoq'}\n"
        f"Oldingi rasm mavjud: {'ha' if had_before else 'yoq'}\n"
        f"Oxirgi suhbat:\n{ctx}\n\nXabar: {text}"
    )
    try:
        raw = await ask(
            q, ROUTER_SYSTEM, json_mode=True, max_tokens=1024, temperature=0,
            models=[ROUTER_MODEL] + FALLBACKS,
        )
        d = json.loads(strip_fences(raw))
        action = d.get("action", "chat")
        if action not in ACTIONS:
            action = "chat"
        return action, bool(d.get("use_image")), str(d.get("prompt") or text)
    except Exception as e:  # noqa: BLE001
        log.warning("Router xato, oddiy usul: %s", e)
        return heuristic(text, had_before or has_now)


# ----------------------------------------------------------------- MATNLAR
START_TEXT = (
    "👋 <b>Assalomu alaykum! Men Yasaydi Bot 🤖</b>\n"
    "O'qish va ijod uchun aqlli yordamchingizman.\n\n"
    "━━━━━━━━━━━━━━━\n"
    "✨ <b>NIMA QILA OLAMAN?</b>\n\n"
    "📸 <b>Misol yechish</b> — masala rasmini yuboring, qadamma-qadam yechaman "
    "(matematika, fizika, kimyo va boshqalar).\n\n"
    "🎨 <b>Rasm tahrirlash va yaratish</b> — rasm yuborib \"yoniga qiz qo'sh\", "
    "\"orqadagi mashinani o'chir\", \"fonni o'zgartir\" deb yozing. Yoki "
    "<code>/rasm tog'da quyosh chiqishi</code>\n\n"
    "📊 <b>Slayd</b> — <code>/slayd Quyosh tizimi</code> (8 ta slaydli PowerPoint)\n\n"
    "🌐 <b>Veb-sayt</b> — <code>/website kofe do'koni uchun sayt</code> "
    "(tayyor index.html)\n\n"
    "📝 <b>Referat</b> — <code>/referat Ekologiya</code> (Word fayl)\n\n"
    "✅ <b>Test</b> — <code>/test Tarix 7-sinf</code> (Telegram quiz savollari)\n\n"
    "🌍 <b>Tarjima</b> — <code>/tarjima Hello, how are you?</code>\n\n"
    "💬 <b>Suhbat</b> — istalgan savol bering. Men oldingi gaplarimiz va "
    "rasmni eslab qolaman. Yangidan boshlash: /new\n"
    "━━━━━━━━━━━━━━━\n\n"
    "📌 <b>BUYRUQLAR</b>\n"
    "/slayd · /website · /rasm · /referat · /test · /tarjima · /new · /help\n\n"
    "🆘 Muammo bo'lsa yoki yordam kerak bo'lsa: @berdaliyav"
)

HELP_TEXT = (
    "🆘 <b>YORDAM</b>\n\n"
    "1️⃣ <b>Misol:</b> rasm yuboring. Izoh yozsangiz yanada aniq bo'ladi.\n\n"
    "2️⃣ <b>Rasm tahrirlash:</b> avval rasm yuboring (izohda nima qilish "
    "kerakligini yozing) yoki rasmdan keyin oddiy yozing: "
    "<i>\"yoniga qiz qo'sh\"</i>. Natijani yana tahrirlashingiz mumkin.\n\n"
    "3️⃣ <b>Yangi rasm:</b> <code>/rasm tavsif</code>\n\n"
    "4️⃣ <b>Slayd:</b> <code>/slayd mavzu</code>\n\n"
    "5️⃣ <b>Sayt:</b> <code>/website tavsif</code> — rang, bo'limlar, nomini "
    "yozsangiz yaxshiroq chiqadi.\n\n"
    "6️⃣ <b>Referat:</b> <code>/referat mavzu</code>\n\n"
    "7️⃣ <b>Test:</b> <code>/test mavzu 10 ta</code>\n\n"
    "8️⃣ <b>Tarjima:</b> <code>/tarjima matn</code>\n\n"
    "🔄 /new — suhbatni va eslab qolingan rasmni tozalash.\n\n"
    "⏳ Slayd, sayt, referat va rasm 30-60 soniya oladi, kuting.\n\n"
    "━━━━━━━━━━━━━━━\n"
    "❗ Bot ishlamasa yoki xato chiqsa: @berdaliyav"
)

ERR_TEXT = "😕 Xatolik yuz berdi. Birozdan keyin qayta urinib ko'ring."
ERR_IMAGE = (
    "🎨 Rasm funksiyasi hozir vaqtincha ishlamayapti. Keyinroq urinib ko'ring "
    "yoki @berdaliyav ga yozing."
)


async def reply_long(update: Update, text: str):
    text = text or "Javob bo'sh keldi, qayta urinib ko'ring."
    for i in range(0, len(text), 4000):
        await update.message.reply_text(text[i : i + 4000])


async def send_image(update: Update, data: bytes, caption: str):
    try:
        await update.message.reply_photo(photo=io.BytesIO(data), caption=caption)
    except Exception:  # noqa: BLE001
        await update.message.reply_document(
            document=io.BytesIO(data), filename="rasm.png", caption=caption
        )


# ----------------------------------------------------------------- AMALLAR
async def do_chat(update: Update, text: str, img: bytes | None):
    cid = update.message.chat_id
    await update.message.chat.send_action(ChatAction.TYPING)
    ans = await ask(build_contents(cid, text, img), CHAT_SYSTEM)
    remember(cid, "user", ("[rasm yuborilgan] " if img else "") + text)
    remember(cid, "model", ans)
    await reply_long(update, ans)


async def do_image(update: Update, prompt: str, img: bytes | None):
    cid = update.message.chat_id
    await update.message.chat.send_action(ChatAction.UPLOAD_PHOTO)
    await update.message.reply_text("🎨 Rasm ustida ishlayapman, 20-60 soniya kuting...")
    if img:
        prompt += (
            " Keep everything else in the image unchanged, keep the original "
            "people's faces and identity, make the result photorealistic."
        )
    data = await make_image(prompt, img)
    st(cid)["image"] = data  # natijani yana tahrirlash mumkin
    remember(cid, "user", "[rasm so'rovi] " + prompt[:200])
    remember(cid, "model", "[rasm tayyorlandi va yuborildi]")
    await send_image(update, data, "✅ Tayyor! Yana o'zgartirish kerak bo'lsa yozing.")


async def do_slide(update: Update, topic: str):
    cid = update.message.chat_id
    await update.message.chat.send_action(ChatAction.UPLOAD_DOCUMENT)
    await update.message.reply_text("📊 Slayd tayyorlanyapti, 20-40 soniya kuting...")
    raw = await ask(f"Mavzu / so'rov: {topic}", SLIDE_SYSTEM, json_mode=True)
    data = json.loads(strip_fences(raw))
    pptx_bytes = build_pptx(data)
    name = re.sub(r"[^\w\-]+", "_", data.get("title", "slayd"))[:40] or "slayd"
    await update.message.reply_document(
        document=io.BytesIO(pptx_bytes),
        filename=f"{name}.pptx",
        caption="✅ Tayyor! 8 ta slayd. PowerPoint yoki Google Slides'da oching.",
    )
    remember(cid, "user", topic)
    remember(cid, "model", f"[slayd tayyorlandi: {data.get('title', '')}]")


async def do_site(update: Update, brief: str):
    cid = update.message.chat_id
    await update.message.chat.send_action(ChatAction.UPLOAD_DOCUMENT)
    await update.message.reply_text("🌐 Sayt yozilyapti, 30-60 soniya kuting...")
    html = strip_fences(
        await ask(f"Sayt tavsifi: {brief}", SITE_SYSTEM, max_tokens=16000,
                  temperature=0.7)
    )
    await update.message.reply_document(
        document=io.BytesIO(html.encode("utf-8")),
        filename="index.html",
        caption="✅ Tayyor! index.html ni yuklab oling va brauzerda oching.",
    )
    remember(cid, "user", brief)
    remember(cid, "model", "[sayt (index.html) tayyorlandi]")


async def do_referat(update: Update, topic: str):
    cid = update.message.chat_id
    await update.message.chat.send_action(ChatAction.UPLOAD_DOCUMENT)
    await update.message.reply_text("📝 Referat yozilyapti, 30-60 soniya kuting...")
    text = await ask(f"Referat mavzusi: {topic}", REFERAT_SYSTEM, max_tokens=12000,
                     temperature=0.6)
    docx_bytes = build_docx(strip_fences(text))
    first = next((l for l in text.splitlines() if l.startswith("# ")), "referat")
    name = re.sub(r"[^\w\-]+", "_", first.lstrip("# "))[:40] or "referat"
    await update.message.reply_document(
        document=io.BytesIO(docx_bytes),
        filename=f"{name}.docx",
        caption="✅ Referat tayyor! Word'da oching va kerak bo'lsa tahrirlang.",
    )
    remember(cid, "user", topic)
    remember(cid, "model", f"[referat tayyorlandi: {first.lstrip('# ')}]")


async def do_test(update: Update, topic: str):
    cid = update.message.chat_id
    m = re.search(r"(\d{1,2})\s*(?:ta|ta\b|savol)", topic.lower())
    n = min(max(int(m.group(1)), 3), 10) if m else 5
    await update.message.chat.send_action(ChatAction.TYPING)
    await update.message.reply_text(f"✅ {n} ta test savoli tayyorlanyapti...")
    raw = await ask(f"Mavzu: {topic}\nSavollar soni: {n}", QUIZ_SYSTEM, json_mode=True)
    qs = json.loads(strip_fences(raw)).get("questions", [])
    sent = 0
    for q in qs[:n]:
        try:
            opts = [str(o)[:100] for o in q["options"]][:10]
            correct = int(q["correct"])
            if len(opts) < 2 or not 0 <= correct < len(opts):
                continue
            await update.message.reply_poll(
                question=str(q["question"])[:300],
                options=opts,
                type="quiz",
                correct_option_id=correct,
                is_anonymous=False,
                explanation=str(q.get("explanation", ""))[:200] or None,
            )
            sent += 1
            await asyncio.sleep(0.4)
        except Exception as e:  # noqa: BLE001
            log.warning("Poll xato: %s", e)
    if not sent:
        raise RuntimeError("Test savollari yuborilmadi")
    remember(cid, "user", topic)
    remember(cid, "model", f"[{sent} ta test savoli yuborildi]")


# ----------------------------------------------------------------- DISPATCH
async def dispatch(update: Update, text: str, image: bytes | None = None,
                   force: str | None = None):
    cid = update.message.chat_id
    s = st(cid)
    text = (text or "").strip()
    had_before = s["image"] is not None
    if image is not None:
        s["image"] = image

    use_img = image is not None
    prompt = text
    if force:
        action = force
    elif image is not None and not text:
        action = "solve"
        prompt = ("Shu rasmdagi masala/misollarni yech. Agar rasmda masala "
                  "bo'lmasa, nima tasvirlanganini qisqa ayt.")
    else:
        action, use_img, prompt = await route(text, image is not None, had_before,
                                              s["history"])
        if image is not None:
            use_img = True

    img = s["image"] if use_img else None
    log.info("chat=%s action=%s use_img=%s", cid, action, use_img)

    if action == "slide":
        await do_slide(update, text or prompt)
    elif action == "site":
        await do_site(update, text or prompt)
    elif action == "referat":
        await do_referat(update, text or prompt)
    elif action == "test":
        await do_test(update, text or prompt)
    elif action == "generate_image":
        await do_image(update, prompt or text, None)
    elif action == "edit_image":
        if img is None:
            await update.message.reply_text(
                "🖼 Rasmni tahrirlash uchun avval rasm yuboring (izohga nima "
                "qilish kerakligini yozing)."
            )
        else:
            await do_image(update, prompt or text, img)
    else:  # solve / chat
        await do_chat(update, text or prompt, img)


async def safe(update: Update, coro):
    try:
        await coro
    except Exception as e:  # noqa: BLE001
        log.exception("Xatolik: %s", e)
        msg = ERR_IMAGE if "IMAGE_FAIL" in str(e) else ERR_TEXT
        await update.message.reply_text(msg)


# ----------------------------------------------------------------- HANDLERLAR
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(START_TEXT, parse_mode="HTML")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP_TEXT, parse_mode="HTML")


async def new_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    STATE.pop(update.message.chat_id, None)
    await update.message.reply_text("🔄 Suhbat va eslab qolingan rasm tozalandi. Yangidan boshlaymiz!")


def forced(action: str, usage: str):
    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        arg = " ".join(context.args).strip()
        if not arg:
            await update.message.reply_text(usage)
            return
        await safe(update, dispatch(update, arg, None, force=action))

    return handler


async def tarjima_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    arg = " ".join(context.args).strip()
    if not arg:
        await update.message.reply_text("Matnni yozing. Masalan: /tarjima Hello, how are you?")
        return
    prompt = ("Quyidagi matnni tarjima qil: o'zbekcha bo'lsa — ingliz va rus "
              "tillariga, boshqa tilda bo'lsa — o'zbek tiliga. Faqat tarjimani yoz:\n" + arg)
    await safe(update, do_chat(update, prompt, None))


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await safe(update, dispatch(update, update.message.text or ""))


async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    async def run():
        tg_file = await update.message.photo[-1].get_file()
        data = bytes(await tg_file.download_as_bytearray())
        await dispatch(update, update.message.caption or "", data)

    await safe(update, run())


async def on_image_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    async def run():
        tg_file = await update.message.document.get_file()
        data = bytes(await tg_file.download_as_bytearray())
        await dispatch(update, update.message.caption or "", data)

    await safe(update, run())


async def post_init(app: Application):
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Botni boshlash"),
            BotCommand("slayd", "Slayd yasash"),
            BotCommand("website", "Veb-sayt yasash"),
            BotCommand("rasm", "Yangi rasm yaratish"),
            BotCommand("referat", "Referat (Word fayl)"),
            BotCommand("test", "Test savollari (quiz)"),
            BotCommand("tarjima", "Tarjima qilish"),
            BotCommand("new", "Suhbatni tozalash"),
            BotCommand("help", "Yordam va aloqa"),
        ]
    )


# ----------------------------------------------------------------- RENDER HEALTH
class Health(BaseHTTPRequestHandler):
    def _ok(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()

    def do_GET(self):
        self._ok()
        self.wfile.write(b"Yasaydi bot ishlayapti")

    def do_HEAD(self):
        self._ok()

    def log_message(self, *args):
        pass


def start_health_server():
    srv = HTTPServer(("0.0.0.0", PORT), Health)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log.info("Health server %s portda", PORT)


def main():
    start_health_server()
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .concurrent_updates(True)
        .post_init(post_init)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler(["new", "yangi"], new_cmd))
    app.add_handler(CommandHandler("slayd", forced("slide", "Mavzuni yozing. Masalan: /slayd Fotosintez")))
    app.add_handler(CommandHandler(["website", "sayt"], forced("site", "Qanday sayt kerakligini yozing. Masalan: /website Kofe do'koni uchun sayt")))
    app.add_handler(CommandHandler("rasm", forced("generate_image", "Qanday rasm kerakligini yozing. Masalan: /rasm tog'da quyosh chiqishi")))
    app.add_handler(CommandHandler("referat", forced("referat", "Mavzuni yozing. Masalan: /referat Ekologiya")))
    app.add_handler(CommandHandler("test", forced("test", "Mavzuni yozing. Masalan: /test Tarix 7-sinf 10 ta")))
    app.add_handler(CommandHandler("tarjima", tarjima_cmd))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.Document.IMAGE, on_image_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    log.info("Bot ishga tushdi")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
