"""Ovoz zanjiri: Svara -> Voicefinder -> (ElevenLabs, faqat pullik) -> edge-tts.

Ishlatish:  audio, xizmat = await ovoz_yasa(matn, backup)
backup = ("uz-UZ-MadinaNeural", "+15%", "+0Hz")  # bot.py dagi VOICES[...][3]
"""
import logging
import os
from time import monotonic

import edge_tts
import httpx

log = logging.getLogger("tts_zanjir")
DAM = {}    # xizmat -> qachongacha o'tkazib yuboriladi
OVOZ = {}   # (xizmat, jins) -> topilgan ovoz ID


def env(nom: str) -> str:
    return os.getenv(nom, "").strip()


def tekshir(r: httpx.Response, xizmat: str):
    if r.status_code != 200:
        if r.status_code in (401, 402, 403, 429):  # kalit xato yoki limit: 10 daqiqa dam
            DAM[xizmat] = monotonic() + 600
        raise RuntimeError(f"{xizmat} {r.status_code}: {r.text[:200]}")


def mos_ovoz(ovozlar: list, jins: str, xizmat: str) -> str:
    """Faqat o'zbekcha ovozni oladi, jinsi mos kelgani birinchi."""
    uz = []
    for v in ovozlar:
        lab = v.get("labels") or {}
        til = str(v.get("language") or lab.get("native_language_code")
                  or lab.get("native_language") or "").lower()
        if til.startswith(("uz", "uzbek")):
            uz.append(v)
    if not uz:
        raise RuntimeError(f"{xizmat}: o'zbekcha ovoz topilmadi")
    for v in uz:
        if str(v.get("gender") or (v.get("labels") or {}).get("gender") or "").lower() == jins:
            return v.get("voice_id") or v.get("id")
    return uz[0].get("voice_id") or uz[0].get("id")


async def svara(http, matn: str, jins: str, tez: bool) -> bytes:
    base, h = "https://api.kenpathlabs.com/v1", {"xi-api-key": env("SVARA_API_KEY")}
    ovoz = env("SVARA_VOICE_ID") if jins == "female" else env("SVARA_VOICE_ID_ERKAK")
    ovoz = ovoz or OVOZ.get(("svara", jins))
    if not ovoz:
        r = await http.get(f"{base}/voices", headers=h)
        tekshir(r, "svara")
        d = r.json()
        ovoz = OVOZ[("svara", jins)] = mos_ovoz(
            d.get("voices", []) if isinstance(d, dict) else d, jins, "svara")
    r = await http.post(f"{base}/audio/speech", headers=h, json={
        "model": "svara-tts-turbo", "voice": ovoz, "input": matn, "lang": "uz",
        "response_format": "mp3", "speed": 1.15 if tez else 1.0})
    tekshir(r, "svara")
    return r.content


async def voicefinder(http, matn: str, jins: str, tez: bool) -> bytes:
    base, h = "https://api.voicefinder.io/v1", {"x-api-key": env("VOICEFINDER_API_KEY")}
    ovoz = OVOZ.get(("voicefinder", jins))
    if not ovoz:
        r = await http.get(f"{base}/voices", headers=h,
                           params={"language": "uz", "page_size": 100})
        tekshir(r, "voicefinder")
        ovoz = OVOZ[("voicefinder", jins)] = mos_ovoz(
            r.json().get("voices", []), jins, "voicefinder")
    r = await http.post(f"{base}/text-to-speech/{ovoz}/stream", headers=h,
                        params={"output_format": "wav_24000"},
                        json={"text": matn, "model_id": "voyager-1", "language": "uz",
                              "voice_settings": {"speed": 1.15 if tez else 1.0}})
    tekshir(r, "voicefinder")
    return r.content


async def elevenlabs(http, matn: str, jins: str, tez: bool) -> bytes:
    r = await http.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{env('ELEVENLABS_VOICE_ID')}",
        headers={"xi-api-key": env("ELEVENLABS_API_KEY")},
        json={"text": matn, "model_id": env("ELEVENLABS_MODEL") or "eleven_v3"})
    tekshir(r, "elevenlabs")
    return r.content


async def edge(matn: str, backup: tuple) -> bytes:
    ovoz, rate, pitch = backup
    buf = bytearray()
    async for ch in edge_tts.Communicate(matn, ovoz, rate=rate, pitch=pitch).stream():
        if ch["type"] == "audio":
            buf.extend(ch["data"])
    return bytes(buf)


async def ovoz_yasa(matn: str, backup: tuple) -> tuple:
    """(audio, ishlagan xizmat nomi) qaytaradi."""
    jins = "female" if "Madina" in backup[0] else "male"
    tez = backup[1] != "+0%"
    zanjir = [("svara", svara, env("SVARA_API_KEY")),
              ("voicefinder", voicefinder, env("VOICEFINDER_API_KEY")),
              ("elevenlabs", elevenlabs, env("ELEVENLABS_PAID") == "1"
               and env("ELEVENLABS_API_KEY") and env("ELEVENLABS_VOICE_ID"))]
    async with httpx.AsyncClient(timeout=httpx.Timeout(45, connect=8)) as http:
        for nom, funk, yoqilgan in zanjir:
            if not yoqilgan or DAM.get(nom, 0) > monotonic():
                continue
            try:
                audio = await funk(http, matn, jins, tez)
                if len(audio) > 500:
                    log.info("Ovoz: %s", nom)
                    return audio, nom
                log.warning("%s ishlamadi: bo'sh audio", nom)
            except Exception as e:  # noqa: BLE001
                log.warning("%s ishlamadi: %r", nom, e)
    return await edge(matn, backup), "edge-tts"
