# YasaydiUz_bot 🤖

Telegram AI yordamchi bot (Python + Google Gemini).

## Imkoniyatlar
- 📸 **Rasm → yechim**: matematika, fizika, kimyo va boshqa fanlardan misol rasmini yuboring, bot qadamma-qadam yechadi.
- 📊 **Slayd**: `Slayd kerak: Mavzu` yoki `/slayd Mavzu` → 8 ta slaydli `.pptx` fayl.
- 🌐 **Sayt**: `Sayt kerak: ...` yoki `/website tavsif` → tayyor `index.html`.
- 🎨 **Rasm tahrirlash / yaratish**: rasm yuborib "yoniga qiz qo'sh", "mashinani o'chir" deb yozing yoki `/rasm tavsif`.
- 📝 **Referat** (`/referat mavzu`, Word fayl), ✅ **Test** (`/test mavzu`, Telegram quiz), 🌍 **Tarjima** (`/tarjima matn`).
- 🧑‍💻 **Kod** (`/kod ...`), 💡 **Prompt** (`/prompt ...`), 📄 **Xat/ariza/email** (`/xat ...`), ✍️ **Matn tuzatish** (`/matn_tuzat ...`), 🔊 **Ovoz** (`/ovoz matn`, o'zbek/rus/ingliz/turk).
- 🧠 **Xotira**: bot oldingi gaplar va oxirgi rasmni eslab qoladi (`/new` — tozalash).
- 💬 Oddiy savollarga javob.

## Kerakli kalitlar (Environment Variables)
| Nom | Qayerdan olinadi |
|---|---|
| `BOT_TOKEN` | Telegram @BotFather |
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey (bepul) |
| `GEMINI_MODEL` | ixtiyoriy, standart `gemini-3.8-flash` |
| `PYTHON_VERSION` | Render uchun: `3.12.3` |
| `IMAGE_MODEL` | ixtiyoriy, rasm modeli (standart `gemini-nano-banana-3`, pullik tarif kerak) |

## Kompyuterda ishga tushirish
```bash
pip install -r requirements.txt
export BOT_TOKEN=...        # Windows: set BOT_TOKEN=...
export GEMINI_API_KEY=...
python bot.py
```

## Render'ga joylash
- Build Command: `pip install -r requirements.txt`
- Start Command: `python bot.py`
- Environment Variables: yuqoridagi jadval.
- Bepul tarifda Render 15 daqiqa so'rov bo'lmasa uxlab qoladi.
  Buning oldini olish uchun https://uptimerobot.com da Render URL'ingizga
  har 5 daqiqada ping qo'ying.

> ⚠️ Tokenlarni hech qachon GitHub'ga yozmang. Faqat Render Environment Variables ichida saqlang.

