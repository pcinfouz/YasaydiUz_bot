# YasaydiUz_bot 🤖

Telegram AI yordamchi bot (Python + Google Gemini).

## Imkoniyatlar
- 📸 **Rasm → yechim**: matematika, fizika, kimyo va boshqa fanlardan misol rasmini yuboring, bot qadamma-qadam yechadi.
- 📊 **Slayd**: `Slayd kerak: Mavzu` yoki `/slayd Mavzu` → 8 ta slaydli `.pptx` fayl.
- 🌐 **Sayt**: `Sayt kerak: ...` yoki `/sayt tavsif` → tayyor `index.html`.
- 💬 Oddiy savollarga javob.

## Kerakli kalitlar (Environment Variables)
| Nom | Qayerdan olinadi |
|---|---|
| `BOT_TOKEN` | Telegram @BotFather |
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey (bepul) |
| `GEMINI_MODEL` | ixtiyoriy, standart `gemini-2.5-flash` |
| `PYTHON_VERSION` | Render uchun: `3.12.3` |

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
