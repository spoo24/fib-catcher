"""Sarvam voice: Bulbul speaks the statements, Saaras hears the objections."""

import asyncio
import base64
import hashlib
import re
import threading
from collections import defaultdict
from pathlib import Path

from sarvamai import RealtimeAudioInput, RealtimeEnd, RealtimeSpeechEnd, RealtimeSpeechStart

import sarvam
import usage

TTS_MODEL = "bulbul:v4-flash"
SPEAKER = "aparna_en_edtech"
STT_MODEL = "saaras:v4"

DIGITS = "zero one two three four five six seven eight nine".split()
# What Bulbul reads out wrongly, and a spelling it says well. The screen keeps the real one.
SAY_AS = [
    (r"\bWi-Fi\b", "Wifi"),  # it often spelled out "W, I, F, I"
    (r"\bGPUs\b", "G.P.U.s"),  # it ended in the letter S. This does not help LEDs or URLs.
    (r"\b200([1-9])\b", lambda m: f"two thousand and {DIGITS[int(m[1])]}"),  # years such as 2008
]

# Clips are saved and reused, so each statement is paid for once.
AUDIO_DIR = Path(__file__).parent / "audio"
# The opening lines and catchphrases never change, so their clips come with the code.
LINES_DIR = Path(__file__).parent / "lines"
_speak_locks = defaultdict(threading.Lock)  # one per clip, so it is never made twice


def spoken(text):
    for pattern, spelling in SAY_AS:
        text = re.sub(pattern, spelling, text)
    return text


def speak(text):
    """Return the path of an mp3 of the text, creating it if it is not saved yet."""
    text = spoken(text)
    name = hashlib.sha256(f"{TTS_MODEL}|{SPEAKER}|{text}".encode()).hexdigest()[:24]
    if (LINES_DIR / f"{name}.mp3").exists():
        return LINES_DIR / f"{name}.mp3"
    path = AUDIO_DIR / f"{name}.mp3"
    with _speak_locks[name]:
        if not path.exists():
            with usage.measure("speak", TTS_MODEL, {"text": text}) as call:
                response = sarvam.get_client().text_to_speech.convert(
                    text=text,
                    language_code="en-IN",
                    model=TTS_MODEL,
                    speaker=SPEAKER,
                    output_audio_codec="mp3",
                )
                call.update(usage.speech(text))
            AUDIO_DIR.mkdir(exist_ok=True)
            partial = path.with_suffix(".part")
            partial.write_bytes(base64.b64decode("".join(response.audios)))
            partial.replace(path)
    return path


def transcribe(audio, content_type):
    """Turn a recording of up to 30 seconds into text. Mixed speech is allowed.

    The cost is worked out from the recording itself, so nobody can hide what they spend.
    """
    content_type = content_type.split(";")[0]
    # The page sends plain sound, where size gives the length. Anything else counts as the longest.
    seconds = min(30, len(audio) / LIVE_BYTES_PER_SECOND) if content_type == "audio/wav" else 30
    extension = content_type.split("/")[-1]
    with usage.measure("listen", STT_MODEL) as call:
        response = sarvam.get_client().speech_to_text.transcribe(
            file=(f"objection.{extension}", audio, content_type),
            model=STT_MODEL,
            mode="codemix",
            language_code="unknown",
        )
        call.update(usage.listening(seconds))
        call["reply"] = response.transcript.strip()
    return response.transcript.strip()


LIVE_BYTES_PER_SECOND = 32_000  # 16 kHz, 16-bit, mono
LIVE_TIMEOUT = 40


async def transcribe_live(chunks, on_partial):
    """Turn speech into text while the player is still talking.

    `chunks` yields raw audio until the player stops. `on_partial` is called with the text so
    far, which may still change. Returns the final text.
    """
    finals, sent = [], 0
    with usage.measure("listen", STT_MODEL) as call:
        connection = sarvam.get_live_client().speech_to_text_realtime_streaming.connect(
            model=STT_MODEL,
            mode="codemix",
            language_code="auto",
            stream_type="fast",
            endpointing="manual",  # the browser decides when the player has finished
            encoding="linear16",
            sample_rate="16000",
        )
        async with connection as live:
            async def send():
                nonlocal sent
                await live.send_realtime_speech_start(RealtimeSpeechStart())
                async for chunk in chunks:
                    sent += len(chunk)
                    audio = base64.b64encode(chunk).decode()
                    await live.send_realtime_audio_input(RealtimeAudioInput(audio=audio))
                await live.send_realtime_speech_end(RealtimeSpeechEnd())
                await live.send_realtime_end(RealtimeEnd())

            async def receive():
                async for message in live:
                    if message.event == "transcript.partial":
                        await on_partial(" ".join([*finals, message.text]).strip())
                    elif message.event == "transcript.final":
                        finals.append(message.text)
                    elif message.event == "session.end":
                        return
                    elif message.event == "error" and message.is_fatal:
                        raise RuntimeError(f"Live speech to text failed: {message.message}")
                raise RuntimeError("Live speech to text closed early")

            tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
            try:
                async with asyncio.timeout(LIVE_TIMEOUT):
                    await asyncio.gather(*tasks)
            finally:
                for task in tasks:
                    task.cancel()
                call.update(usage.listening(sent / LIVE_BYTES_PER_SECOND))
                call["reply"] = " ".join(finals).strip()
    return " ".join(finals).strip()
