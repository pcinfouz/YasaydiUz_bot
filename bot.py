"""
YasaydiUz_bot — Telegram AI yordamchi (muallif: @berdaliyav)
 1) Rasm (misol/masala) -> qadamma-qadam yechim
 2) Rasm tahrirlash / yangi rasm yaratish
 3) Slayd (.pptx), Veb-sayt (index.html), Referat (.docx), Test (quiz)
 4) Suhbat xotirasi, tarjima, oddiy savol-javob
"""
import asyncio
import html as htmllib
import io
import json
import logging
import os
import random
import re
import threading
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, HTTPServer

import edge_tts
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt as DocPt
from google import genai
from google.genai import types
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt
from telegram import BotCommand, InputFile, Update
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
FAST_MODEL = os.getenv("FAST_MODEL", "gemini-3.5-flash-lite")  # tez javoblar uchun
FAST_CHAIN = []
for _m in [FAST_MODEL] + FALLBACKS + [MODEL]:
    if _m not in FAST_CHAIN:
        FAST_CHAIN.append(_m)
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
CHAT_FAST_SYSTEM = IDENTITY + """

Qisqa, aniq va do'stona javob ber (odatda 1-6 gap). Ro'yxat/uzun reja faqat so'ralsa.
LaTeX ishlatma, oddiy matn yoz. Masala bo'lsa qadamma-qadam yech va "Javob: ..." bilan tugat.
Til: foydalanuvchi qaysi tilda yozsa, shu tilda (asosan o'zbek, lotin)."""

TRANSLATE_SYSTEM = """Sen tarjimonsan. Matn o'zbekcha bo'lsa — ingliz va rus tillariga, boshqa tilda bo'lsa — o'zbek tiliga tarjima qil.
Faqat tarjimani yoz (kerak bo'lsa "EN:" / "RU:" belgisi bilan), izoh va tushuntirish qo'shma.
Agar so'z yoki ibora bo'lsa, oxirida 1 ta qisqa misol gap ham ber."""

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


KOD_SYSTEM = """Sen senior dasturchisan (HTML/CSS/JS, Python, SQL, YAML/JSON, Telegram botlar).
Vazifa: foydalanuvchi so'ragan kodni yoz YOKI berilgan kodni tekshirib, xatolarini top va tuzatilgan TO'LIQ kodni ber.
Javob formati (qat'iy):
IZOH: o'zbek tilida 2-5 ta qisqa gap (nima qilindi; xato bo'lsa — qaysi xatolar topildi va qanday tuzatildi).
Har bir fayl uchun:
FAYL: nom.kengaytma
```til
to'liq ishlaydigan kod
```
Qoidalar:
- Kodni qisqartirma, "..." yoki "qolgan qismi shu yerda" deb yozma — hamma narsa to'liq bo'lsin.
- HTML so'ralsa: bitta index.html, CSS va JS ichida, responsive, zamonaviy dizayn, tashqi rasm havolalarisiz.
- Kod ichidagi izohlar o'zbek tilida bo'lsin. Ortiqcha fayl yaratma (ko'pi bilan 3 ta)."""

PROMPT_SYSTEM = """Sen prompt-muhandissan. Foydalanuvchi nima kerakligini aytadi — sen boshqa AI uchun (matn AI yoki rasm generatori) KUCHLI prompt yozasan.
Faqat JSON qaytar:
{"prompts": [{"label": "qisqa nom", "text": "tayyor prompt matni"}], "tip": "1 gaplik maslahat"}
Qoidalar:
- 2 yoki 3 ta variant ber (masalan: batafsil, qisqa, muqobil uslub).
- Rasm generatori (Midjourney, DALL-E, Stable Diffusion va h.k.) uchun: INGLIZ tilida, sub'ekt, muhit, uslub, yoritish, kamera/kompozitsiya, sifat so'zlari va kerak bo'lsa aspect ratio bilan.
- Matn AI uchun: Rol, Vazifa, Kontekst, Format, Cheklovlar tartibida tuzilgan prompt; til — foydalanuvchi kerak deb ko'rsatgan til, aks holda o'zbek.
- Tayyor prompt nusxa ko'chirishga tayyor bo'lsin, tushuntirish prompt ichida bo'lmasin."""

XAT_SYSTEM = """Sen rasmiy yozishmalar bo'yicha mutaxassissan. Foydalanuvchi so'rovi bo'yicha TAYYOR matn yoz:
rasmiy xat, ariza, shikoyat, so'rov, taklifnoma, email (birinchi qatorda "Mavzu: ...") yoki Telegram murojaati.
Qoidalar:
- Tuzilma: murojaat, asosiy qism, yakun, hurmat bilan + imzo.
- Ma'lumot yetishmasa, to'ldiriladigan joylarni [F.I.O.], [sana], [manzil], [telefon] kabi qavs ichida qoldir.
- Faqat tayyor matnni yoz, ortiqcha izoh va markdown belgilari (*, #) ishlatma.
- Til: o'zbek (lotin); boshqa til so'ralsa — shu til. Uslub: rasmiy, hurmatli, aniq."""

TUZAT_SYSTEM = """Sen tahrirchi-filologsan. Berilgan matndagi imlo, punktuatsiya va uslub xatolarini to'g'rila. Ma'noni o'zgartirma, matn tilini saqla (o'zbek lotin/kirill, rus, ingliz).
Javob formati (markdown belgilarisiz, oddiy matn):
✅ TUZATILGAN:
<to'g'rilangan matn>

✏️ O'ZGARISHLAR:
- 3-6 ta asosiy tuzatish (qaysi so'z/joy → nima bo'ldi)

📝 VARIANTLAR:
1) Rasmiy: <qayta yozilgan matn>
2) Oddiy: <qayta yozilgan matn>
3) Qisqa: <qayta yozilgan matn>"""

# ----------------------------------------------------------------- GEMINI
THINK_OK: dict = {}  # model -> thinking_level qo'llab-quvvatlanadimi


async def ask(contents, system, json_mode=False, max_tokens=8192,
              temperature=0.4, models=None, timeout=60, think=None):
    """think: "MINIMAL" (eng tez) / "LOW" / None. Model qabul qilmasa, o'zi o'chiriladi."""
    last = None
    for model in models or ([MODEL] + FALLBACKS):
        use_think = think if (think and THINK_OK.get(model, True)) else None
        for attempt in (0, 1):
            try:
                kw = dict(
                    system_instruction=system,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                    response_mime_type="application/json" if json_mode else None,
                )
                if use_think:
                    kw["thinking_config"] = types.ThinkingConfig(thinking_level=use_think)
                r = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=model, contents=contents,
                        config=types.GenerateContentConfig(**kw),
                    ),
                    timeout=timeout,
                )
                text = (r.text or "").strip()
                if text:
                    return text
                last = RuntimeError(f"{model}: bo'sh javob")
                log.warning("%s: bo'sh javob", model)
                break
            except Exception as e:  # noqa: BLE001
                last = e
                msg = str(e).lower()
                if (use_think and attempt == 0 and not isinstance(e, asyncio.TimeoutError)
                        and any(k in msg for k in ("thinking", "validation", "invalid", "400"))):
                    THINK_OK[model] = False
                    use_think = None
                    log.warning("%s: thinking_level ishlamadi, usiz urinaman", model)
                    continue
                log.warning("Gemini xato (%s): %r", model, e)
                break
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
    if re.search(r"yech|hisobla|masala|tenglama|misol|\d\s*[+\-*/^=×÷]\s*\d", t):
        return "solve", False, text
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
            models=[ROUTER_MODEL], think="MINIMAL", timeout=8,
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
    "O'qish, ish va ijod uchun aqlli yordamchingizman.\n\n"
    "━━━━━━━━━━━━━━━\n"
    "📚 <b>O'QISH</b>\n"
    "📸 Misol rasmini yuboring — qadamma-qadam yechaman\n"
    "📊 <code>/slayd Quyosh tizimi</code> — 8 ta slaydli PowerPoint\n"
    "📝 <code>/referat Ekologiya</code> — Word fayl\n"
    "✅ <code>/test Tarix 10 ta</code> — quiz savollari\n"
    "🌍 <code>/tarjima Hello</code> — tarjima\n"
    "✍️ <code>/matn_tuzat matn</code> — imlo va uslubni tuzatish\n\n"
    "💻 <b>DASTURLASH</b>\n"
    "🌐 <code>/website kofe do'koni</code> — tayyor index.html\n"
    "🧑‍💻 <code>/kod telegram uchun HTML sahifa</code> — kod yozish va xatosini topish "
    "(HTML, CSS, JS, Python, SQL, YAML, JSON)\n\n"
    "🎨 <b>IJOD</b>\n"
    "🖼 Rasm yuborib \"yoniga qiz qo'sh\", \"mashinani o'chir\" deb yozing\n"
    "🎨 <code>/rasm tog'da quyosh chiqishi</code> — yangi rasm\n"
    "💡 <code>/prompt mushuk rasmi uchun</code> — boshqa AI uchun kuchli prompt\n"
    "📄 <code>/xat direktorga ta'til arizasi</code> — rasmiy xat, ariza, email\n"
    "🔊 <code>/ovoz Salom, yaxshimisiz</code> — matnni ovozga aylantirish\n\n"
    "💬 Oddiy savol ham bering — men oldingi gaplarimizni va rasmni eslab qolaman. "
    "Yangidan boshlash: /new\n"
    "━━━━━━━━━━━━━━━\n"
    "🆘 Muammo bo'lsa yoki yordam kerak bo'lsa: @berdaliyav"
)

HELP_TEXT = (
    "🆘 <b>YORDAM</b>\n\n"
    "📸 <b>Misol:</b> rasm yuboring (izoh yozsangiz aniqroq bo'ladi).\n\n"
    "🖼 <b>Rasm tahrirlash:</b> rasm yuboring va izohga nima qilish kerakligini yozing, "
    "yoki rasmdan keyin oddiy yozing: <i>\"yoniga qiz qo'sh\"</i>. Yangi rasm: "
    "<code>/rasm tavsif</code>\n\n"
    "🧑‍💻 <b>/kod</b> — <code>/kod index.html sayt, ko'k rangda</code> yozsangiz, tayyor "
    "kod faylini beradi. Xatoni topish: kod faylini yuboring va izohga "
    "<code>/kod xatosini top</code> yozing, yoki kod xabariga reply qilib /kod yozing.\n\n"
    "💡 <b>/prompt</b> — nima kerakligini yozing, boshqa AI yoki rasm generatori uchun "
    "tayyor prompt beraman.\n\n"
    "📄 <b>/xat</b> — <code>/xat maktab direktoriga kasallik haqida ariza</code>\n\n"
    "✍️ <b>/matn_tuzat</b> — matnni yozing yoki xabarga reply qiling: tuzatilgan matn, "
    "o'zgarishlar va 3 xil variant beraman.\n\n"
    "🔊 <b>/ovoz</b> — <code>/ovoz Salom!</code> (ayol ovozi). Erkak ovozi: "
    "<code>/ovoz erkak: Salom!</code>. Boshqa til: <code>/ovoz ru: Привет</code>, "
    "<code>/ovoz en: Hello</code>. Xabarga reply qilib ham yozish mumkin.\n\n"
    "📊 /slayd · 🌐 /website · 📝 /referat · ✅ /test · 🌍 /tarjima — mavzuni "
    "buyruqdan keyin yozing.\n\n"
    "🔄 /new — suhbat va eslab qolingan rasmni tozalash.\n"
    "⏳ Slayd, sayt, referat, kod va rasm 20-60 soniya oladi, kuting.\n\n"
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
async def do_chat(update: Update, text: str, img: bytes | None, solve: bool = False):
    cid = update.message.chat_id
    await update.message.chat.send_action(ChatAction.TYPING)
    if solve:  # masala yechish: aniqlik muhim, lekin tez
        ans = await ask(build_contents(cid, text, img), CHAT_SYSTEM,
                        think="LOW", timeout=45)
    else:      # oddiy suhbat: eng tez yo'l
        ans = await ask(build_contents(cid, text, img), CHAT_FAST_SYSTEM,
                        models=FAST_CHAIN, think="MINIMAL", timeout=25,
                        max_tokens=3000)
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
    raw = await ask(f"Mavzu / so'rov: {topic}", SLIDE_SYSTEM, json_mode=True,
                    think="LOW", timeout=100)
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
                  temperature=0.7, timeout=150, think="LOW")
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
                     temperature=0.6, timeout=150, think="LOW")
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
    raw = await ask(f"Mavzu: {topic}\nSavollar soni: {n}", QUIZ_SYSTEM, json_mode=True,
                    models=FAST_CHAIN, think="LOW", timeout=40)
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


# ----------------------------------------------------------------- YANGI BUYRUQLAR
def esc(s) -> str:
    return htmllib.escape(str(s))


FILE_RE = re.compile(r"FAYL:\s*([^\s`]+)\s*```[\w+#.\-]*\n(.*?)```", re.S)
EXT_BY_LANG = {"html": "index.html", "python": "main.py", "py": "main.py",
               "javascript": "script.js", "js": "script.js", "css": "style.css",
               "sql": "query.sql", "yaml": "config.yaml", "yml": "config.yaml",
               "json": "data.json", "bash": "script.sh"}


async def do_kod(update: Update, task: str, code: str = ""):
    cid = update.message.chat_id
    await update.message.chat.send_action(ChatAction.TYPING)
    await update.message.reply_text("🧑‍💻 Kod ustida ishlayapman, 20-60 soniya kuting...")
    q = f"Vazifa: {task or 'Kodni tekshir, xatolarini top va tuzatilgan to`liq kodni ber.'}"
    if code:
        q += "\n\nBerilgan kod / matn:\n" + code[:60000]
    out = await ask(q, KOD_SYSTEM, max_tokens=16000, temperature=0.3, timeout=150, think="LOW")

    files = FILE_RE.findall(out)
    if not files:
        blocks = re.findall(r"```([\w+#.\-]*)\n(.*?)```", out, re.S)
        files = [(EXT_BY_LANG.get(l.lower(), "kod.txt"), c) for l, c in blocks]
    if "FAYL:" in out:
        intro = out.split("FAYL:")[0]
    else:
        intro = re.sub(r"```.*?```", "", out, flags=re.S)
    intro = re.sub(r"^\s*IZOH:\s*", "", intro.strip()).strip()

    if not files:
        await reply_long(update, out)
    else:
        if intro:
            await reply_long(update, intro)
        for name, c in files[:5]:
            c = c.rstrip("\n")
            name = re.sub(r"[^\w.\-]", "_", name)[:60] or "kod.txt"
            if len(c) <= 1800 and not name.endswith(".html"):
                await update.message.reply_text(
                    f"📄 <b>{esc(name)}</b>\n<pre>{esc(c)}</pre>", parse_mode="HTML"
                )
            else:
                await update.message.reply_document(
                    document=io.BytesIO(c.encode("utf-8")),
                    filename=name,
                    caption=f"✅ {name} tayyor",
                )
    remember(cid, "user", f"[/kod] {task[:300]}")
    remember(cid, "model", "[kod tayyorlandi va yuborildi]")


async def do_prompt(update: Update, arg: str, replied: str = ""):
    topic = arg or replied
    if arg and replied:
        topic = f"{arg}\n\nKontekst:\n{replied}"
    await update.message.chat.send_action(ChatAction.TYPING)
    raw = await ask(topic, PROMPT_SYSTEM, json_mode=True, temperature=0.7,
                    models=FAST_CHAIN, think="MINIMAL", timeout=30)
    data = json.loads(strip_fences(raw))
    items = data.get("prompts") or []
    if not items:
        raise RuntimeError("Prompt bo'sh keldi")
    for p in items[:3]:
        await update.message.reply_text(
            f"<b>{esc(p.get('label', 'Prompt'))}</b>\n<pre>{esc(p.get('text', ''))[:3500]}</pre>",
            parse_mode="HTML",
        )
    if data.get("tip"):
        await update.message.reply_text(f"💡 {data['tip']}")


async def do_xat(update: Update, arg: str, replied: str = ""):
    topic = arg or replied
    if arg and replied:
        topic = f"{arg}\n\nKontekst:\n{replied}"
    await update.message.chat.send_action(ChatAction.TYPING)
    out = await ask(topic, XAT_SYSTEM, max_tokens=4000, temperature=0.5,
                    models=FAST_CHAIN, think="MINIMAL", timeout=30)
    await reply_long(update, out)


async def do_tuzat(update: Update, arg: str, replied: str = ""):
    text = arg or replied
    await update.message.chat.send_action(ChatAction.TYPING)
    out = await ask(text, TUZAT_SYSTEM, max_tokens=4000, temperature=0.3,
                    models=FAST_CHAIN, think="MINIMAL", timeout=30)
    await reply_long(update, out)


VOICES = {
    ("uz", "f"): "uz-UZ-MadinaNeural", ("uz", "m"): "uz-UZ-SardorNeural",
    ("ru", "f"): "ru-RU-SvetlanaNeural", ("ru", "m"): "ru-RU-DmitryNeural",
    ("en", "f"): "en-US-AriaNeural", ("en", "m"): "en-US-GuyNeural",
    ("tr", "f"): "tr-TR-EmelNeural", ("tr", "m"): "tr-TR-AhmetNeural",
}


def parse_voice(text: str):
    lang, gender = None, "f"
    for _ in range(3):
        m = re.match(r"\s*(uz|ru|en|tr|erkak|ayol)\b\s*:?\s*", text, re.I)
        if not m:
            break
        w = m.group(1).lower()
        if w == "erkak":
            gender = "m"
        elif w == "ayol":
            gender = "f"
        else:
            lang = w
        text = text[m.end():]
    if lang is None:
        if re.search(r"[а-яё]", text, re.I) and not re.search(r"[ўқғҳ]", text, re.I):
            lang = "ru"
        else:
            lang = "uz"
    return lang, gender, text.strip()


async def synth(text: str, voice: str) -> bytes:
    try:
        async def run():
            buf = bytearray()
            async for ch in edge_tts.Communicate(text, voice).stream():
                if ch["type"] == "audio":
                    buf.extend(ch["data"])
            return bytes(buf)

        data = await asyncio.wait_for(run(), timeout=60)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"VOICE_FAIL: {e!r}") from e
    if not data:
        raise RuntimeError("VOICE_FAIL: bo'sh audio")
    return data


async def do_ovoz(update: Update, arg: str, replied: str = ""):
    raw = arg or replied
    lang, gender, text = parse_voice(raw)
    text = re.sub(r"[*_`#>]", "", text).strip()
    if not text:
        await update.message.reply_text("Ovozga aylantirish uchun matn yozing.")
        return
    note = ""
    if len(text) > 1200:
        text, note = text[:1200], "\n(matn uzun bo'lgani uchun 1200 belgigacha o'qildi)"
    await update.message.chat.send_action(ChatAction.RECORD_VOICE)
    data = await synth(text, VOICES[(lang, gender)])
    f = InputFile(io.BytesIO(data), filename="ovoz.mp3")
    try:
        await update.message.reply_voice(voice=f, caption=f"🔊 Tayyor!{note}")
    except Exception:  # noqa: BLE001
        await update.message.reply_audio(
            audio=InputFile(io.BytesIO(data), filename="ovoz.mp3"), caption=f"🔊 Tayyor!{note}"
        )


def text_cmd(handler, usage: str):
    async def h(update: Update, context: ContextTypes.DEFAULT_TYPE):
        arg = " ".join(context.args).strip()
        r = update.message.reply_to_message
        replied = ((r.text or r.caption or "") if r else "").strip()
        if not arg and not replied:
            await update.message.reply_text(usage)
            return
        await safe(update, handler(update, arg, replied))

    return h


async def on_code_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    async def run():
        doc = update.message.document
        if doc.file_size and doc.file_size > 300_000:
            await update.message.reply_text("📁 Fayl juda katta (300 KB dan oshmasin).")
            return
        f = await doc.get_file()
        code = bytes(await f.download_as_bytearray()).decode("utf-8", errors="replace")
        task = re.sub(r"(?i)^/kod(@\w+)?\s*", "", update.message.caption or "").strip()
        await do_kod(
            update,
            task or f"{doc.file_name} faylini tekshir, xatolarini top va tuzatilgan to'liq kodni ber",
            code,
        )

    await safe(update, run())


# ----------------------------------------------------------------- DISPATCH
async def dispatch(update: Update, text: str, image: bytes | None = None,
                   force: str | None = None):
    cid = update.message.chat_id
    s = st(cid)
    text = (text or "").strip()
    had_before = s["image"] is not None
    if image is not None:
        s["image"] = image

    if image is None and not force and re.search(
        r"kim\s+(yaratgan|yaratdi|yasagan|yasadi|tomonidan|ishlab\s*chiqqan)|"
        r"sen\s+kimsan|seni\s+kim|who\s+(made|created)", text.lower()
    ):
        await update.message.reply_text(
            "🤖 Men Yasaydi Botman. Meni Berdaliyav (@berdaliyav) dasturchi yaratgan."
        )
        return

    use_img = image is not None
    prompt = text
    if force:
        action = force
    elif image is not None and not text:
        action = "solve"
        prompt = ("Shu rasmdagi masala/misollarni yech. Agar rasmda masala "
                  "bo'lmasa, nima tasvirlanganini qisqa ayt.")
    else:
        if image is not None or had_before:
            action, use_img, prompt = await route(text, image is not None, had_before,
                                                  s["history"])
        else:
            action, use_img, prompt = heuristic(text, False)  # tez yo'l: API chaqirmaydi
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
        await do_chat(update, text or prompt, img, solve=(action == "solve"))


async def safe(update: Update, coro):
    try:
        await coro
    except Exception as e:  # noqa: BLE001
        log.exception("Xatolik: %s", e)
        if "IMAGE_FAIL" in str(e):
            msg = ERR_IMAGE
        elif "VOICE_FAIL" in str(e):
            msg = "🔊 Ovoz funksiyasi hozir ishlamadi. Keyinroq urinib ko'ring yoki @berdaliyav ga yozing."
        else:
            msg = ERR_TEXT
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


async def do_tarjima(update: Update, text: str):
    await update.message.chat.send_action(ChatAction.TYPING)
    out = await ask(text, TRANSLATE_SYSTEM, max_tokens=1500, temperature=0.2,
                    models=FAST_CHAIN, think="MINIMAL", timeout=25)
    await reply_long(update, out)


async def tarjima_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    arg = " ".join(context.args).strip()
    if not arg:
        await update.message.reply_text("Matnni yozing. Masalan: /tarjima Hello, how are you?")
        return
    await safe(update, do_tarjima(update, arg))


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
            BotCommand("kod", "Kod yozish / xatosini topish"),
            BotCommand("prompt", "Boshqa AI uchun prompt"),
            BotCommand("xat", "Rasmiy xat, ariza, email"),
            BotCommand("ovoz", "Matnni ovozga aylantirish"),
            BotCommand("matn_tuzat", "Imlo va uslubni tuzatish"),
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
    app.add_handler(CommandHandler("kod", text_cmd(do_kod, "Nima kerakligini yozing. Masalan: /kod index.html sayt, ko'k rangda\n\nXatoni topish uchun kod faylini yuboring va izohga /kod yozing.")))
    app.add_handler(CommandHandler("prompt", text_cmd(do_prompt, "Nima uchun prompt kerak? Masalan: /prompt tog'dagi qasr rasmi uchun")))
    app.add_handler(CommandHandler("xat", text_cmd(do_xat, "Qanday xat kerak? Masalan: /xat direktorga ta'til arizasi")))
    app.add_handler(CommandHandler("ovoz", text_cmd(do_ovoz, "Matn yozing. Masalan: /ovoz Salom, yaxshimisiz\nErkak ovozi: /ovoz erkak: Salom")))
    app.add_handler(CommandHandler("matn_tuzat", text_cmd(do_tuzat, "Matnni yozing yoki xabarga reply qilib /matn_tuzat yozing.")))
    app.add_handler(MessageHandler(filters.Document.ALL & filters.CaptionRegex(r"(?i)^/kod"), on_code_file))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.Document.IMAGE, on_image_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    log.info("Bot ishga tushdi")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
