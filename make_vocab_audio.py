import asyncio
import edge_tts
import os
import zipfile
import re

phrases = [
"true",
"false",
"just",
"squirrel",
"around",
"many things to do",
"to ride a bike",
"to ride a horse",
"to sail a boat",
"every day",
"mistake",
"exercise",
"vet",
"bag",
"maybe",
"to watch",
"to find out",
"where",
"who",
"don't worry",
"we are in trouble"
]

voice = "en-GB-RyanNeural"  # britische Stimme

os.makedirs("audio", exist_ok=True)

async def make_audio(text):
    safe = re.sub(r"[^a-z0-9]+","_",text.lower()).strip("_")
    file = f"audio/{safe}.mp3"

    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(file)

async def main():
    for p in phrases:
        await make_audio(p)

asyncio.run(main())

with zipfile.ZipFile("english_pronunciation.zip","w") as z:
    for f in os.listdir("audio"):
        z.write(f"audio/{f}",f)

print("ZIP erstellt: english_pronunciation.zip")