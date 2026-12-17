"""
YasaydiUz_bot — Telegram AI yordamchi
 1) Rasm (matematika, fizika, kimyo, ... misollar) -> qadamma-qadam yechim
 2) "slayd" so'rovi -> 8 ta slaydli .pptx fayl
 3) "sayt" so'rovi -> to'liq index.html fayl
 4) Oddiy savol -> javob
AI: Google Gemini API (bepul tarif mavjud)
"""
import io
import json
import logging
import os
import random
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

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

BOT_TOKEN = os.environ["BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
# Asosiy model ishlamasa (limit tugasa va h.k.) shu modellarga o'tadi
FALLBACKS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_FALLBACKS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    ).split(",")
    if m.strip()
]
PORT = int(os.getenv("PORT", "10000"))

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

# ----------------------------------------------------------------- GEMINI
async def ask(contents, system, json_mode=False, max_tokens=8192, temperature=0.4):
    cfg = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        max_output_tokens=max_tokens,
        response_mime_type="application/json" if json_mode else None,
    )
    last = None
    for model in [MODEL] + FALLBACKS:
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


# ----------------------------------------------------------------- YORDAMCHI
async def reply_long(update: Update, text: str):
    text = text or "Javob bo'sh keldi, qayta urinib ko'ring."
    for i in range(0, len(text), 4000):
        await update.message.reply_text(text[i : i + 4000])


def intent(text: str) -> str:
    t = text.lower()
    if re.search(r"slayd|slide|prezentatsiya|taqdimot|презентац|слайд", t):
        return "slide"
    if re.search(r"\bsayt|veb\s?-?sayt|website|landing|сайт|\bsite\b", t):
        return "site"
    return "chat"


# ----------------------------------------------------------------- HANDLERLAR
START_TEXT = (
    "👋 <b>Assalomu alaykum! Men Yasaydi Bot 🤖</b>\n"
    "O'qish va ijod uchun aqlli yordamchingizman.\n\n"
    "━━━━━━━━━━━━━━━\n"
    "✨ <b>NIMA QILA OLAMAN?</b>\n\n"
    "📸 <b>Misol yechish</b>\n"
    "Matematika, fizika, kimyo, geometriya va boshqa fanlardan misol yoki "
    "masala rasmini yuboring — qadamma-qadam tushuntirib yechib beraman.\n\n"
    "📊 <b>Slayd yasash</b>\n"
    "Istalgan mavzuda 8 ta slaydli PowerPoint (.pptx) tayyorlab beraman.\n"
    "Buyruq: <code>/slayd Quyosh tizimi</code>\n\n"
    "🌐 <b>Veb-sayt yasash</b>\n"
    "Qanday sayt kerakligini yozing — men tayyor <b>index.html</b> faylini "
    "yasab beraman. Uni brauzerda ochib ko'rasiz.\n"
    "Buyruq: <code>/website Kofe do'koni uchun sayt</code>\n\n"
    "💬 <b>Savol-javob</b>\n"
    "Istalgan savolingizni yozing, javob beraman.\n"
    "━━━━━━━━━━━━━━━\n\n"
    "📌 <b>BUYRUQLAR</b>\n"
    "/slayd — slayd yasash\n"
    "/website — sayt yasash\n"
    "/help — yordam va aloqa\n\n"
    "🆘 Muammo bo'lsa yoki yordam kerak bo'lsa: @berdaliyav"
)

HELP_TEXT = (
    "🆘 <b>YORDAM</b>\n\n"
    "<b>Qanday foydalanish kerak?</b>\n\n"
    "1️⃣ <b>Misol yechish:</b> masalaning rasmini yuboring. Aniqroq bo'lishi "
    "uchun rasmga izoh ham yozishingiz mumkin.\n\n"
    "2️⃣ <b>Slayd:</b>\n"
    "<code>/slayd Fotosintez</code>\n"
    "yoki oddiy yozing: <i>\"Ekologiya haqida slayd kerak\"</i>\n\n"
    "3️⃣ <b>Sayt:</b>\n"
    "<code>/website Oshxona uchun sayt, qizil rangda</code>\n"
    "Qancha aniq yozsangiz, sayt shuncha yaxshi chiqadi: rang, bo'limlar, "
    "nom va boshqalarni yozing.\n\n"
    "⏳ Slayd va sayt tayyorlanishi 30-60 soniya oladi, iltimos kuting.\n\n"
    "━━━━━━━━━━━━━━━\n"
    "❗ Bot ishlamasa yoki xato chiqsa, bog'laning: @berdaliyav"
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(START_TEXT, parse_mode="HTML")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP_TEXT, parse_mode="HTML")


async def do_slide(update: Update, topic: str):
    await update.message.chat.send_action(ChatAction.UPLOAD_DOCUMENT)
    await update.message.reply_text("📊 Slayd tayyorlanyapti, 20-40 soniya kuting...")
    raw = await ask(
        f"Mavzu / so'rov: {topic}", SLIDE_SYSTEM, json_mode=True, max_tokens=8192
    )
    data = json.loads(strip_fences(raw))
    pptx_bytes = build_pptx(data)
    name = re.sub(r"[^\w\-]+", "_", data.get("title", "slayd"))[:40] or "slayd"
    await update.message.reply_document(
        document=io.BytesIO(pptx_bytes),
        filename=f"{name}.pptx",
        caption="✅ Tayyor! 8 ta slayd. PowerPoint yoki Google Slides'da oching.",
    )


async def do_site(update: Update, brief: str):
    await update.message.chat.send_action(ChatAction.UPLOAD_DOCUMENT)
    await update.message.reply_text("🌐 Sayt yozilyapti, 30-60 soniya kuting...")
    html = strip_fences(
        await ask(
            f"Sayt tavsifi: {brief}",
            SITE_SYSTEM,
            max_tokens=16000,
            temperature=0.7,
        )
    )
    await update.message.reply_document(
        document=io.BytesIO(html.encode("utf-8")),
        filename="index.html",
        caption="✅ Tayyor! index.html ni yuklab oling va brauzerda oching.",
    )


async def cmd_slide(update: Update, context: ContextTypes.DEFAULT_TYPE):
    topic = " ".join(context.args).strip()
    if not topic:
        await update.message.reply_text("Mavzuni yozing. Masalan: /slayd Fotosintez")
        return
    await safe(update, do_slide(update, topic))


async def cmd_site(update: Update, context: ContextTypes.DEFAULT_TYPE):
    brief = " ".join(context.args).strip()
    if not brief:
        await update.message.reply_text(
            "Qanday sayt kerakligini yozing. Masalan: /website Kofe do'koni uchun sayt"
        )
        return
    await safe(update, do_site(update, brief))


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    kind = intent(text)
    if kind == "slide":
        await safe(update, do_slide(update, text))
    elif kind == "site":
        await safe(update, do_site(update, text))
    else:
        await safe(update, do_chat(update, text))


async def do_chat(update: Update, text: str):
    await update.message.chat.send_action(ChatAction.TYPING)
    ans = await ask(text, SOLVE_SYSTEM)
    await reply_long(update, ans)


async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await safe(update, do_photo(update))


async def do_photo(update: Update):
    await update.message.chat.send_action(ChatAction.TYPING)
    photo = update.message.photo[-1]
    tg_file = await photo.get_file()
    data = bytes(await tg_file.download_as_bytearray())
    prompt = (update.message.caption or "").strip() or (
        "Shu rasmdagi masala/misollarni yech."
    )
    ans = await ask(
        [types.Part.from_bytes(data=data, mime_type="image/jpeg"), prompt],
        SOLVE_SYSTEM,
    )
    await reply_long(update, ans)


async def on_image_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    async def run():
        doc = update.message.document
        tg_file = await doc.get_file()
        data = bytes(await tg_file.download_as_bytearray())
        prompt = (update.message.caption or "").strip() or "Shu rasmdagi masalani yech."
        ans = await ask(
            [types.Part.from_bytes(data=data, mime_type=doc.mime_type), prompt],
            SOLVE_SYSTEM,
        )
        await reply_long(update, ans)

    await safe(update, run())


async def post_init(app: Application):
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Botni boshlash"),
            BotCommand("slayd", "Slayd yasash"),
            BotCommand("website", "Veb-sayt yasash"),
            BotCommand("help", "Yordam va aloqa"),
        ]
    )


async def safe(update: Update, coro):
    try:
        await coro
    except Exception as e:  # noqa: BLE001
        log.exception("Xatolik: %s", e)
        await update.message.reply_text(
            "😕 Xatolik yuz berdi. Birozdan keyin qayta urinib ko'ring."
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
    app.add_handler(CommandHandler("slayd", cmd_slide))
    app.add_handler(CommandHandler(["website", "sayt"], cmd_site))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.Document.IMAGE, on_image_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    log.info("Bot ishga tushdi")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
