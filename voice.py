"""Sarvam voice: Bulbul speaks the statements, Saaras hears the objections."""

import base64
import hashlib
import threading
from pathlib import Path

import sarvam
import usage

TTS_MODEL = "bulbul:v4-flash"
SPEAKER = "aparna_en_edtech"
STT_MODEL = "saaras:v4"

# Clips are saved and reused, so each statement is paid for once.
AUDIO_DIR = Path(__file__).parent / "audio"
_speak_lock = threading.Lock()


def speak(text):
    """Return the path of an mp3 of the text, creating it if it is not saved yet."""
    name = hashlib.sha256(f"{TTS_MODEL}|{SPEAKER}|{text}".encode()).hexdigest()[:24]
    path = AUDIO_DIR / f"{name}.mp3"
    with _speak_lock:
        if not path.exists():
            with usage.measure("speak", TTS_MODEL) as call:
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


def transcribe(audio, content_type, seconds):
    """Turn a recording of up to 30 seconds into text. Mixed speech is allowed.

    `seconds` is the length the browser measured. It is only used to work out the cost.
    """
    content_type = content_type.split(";")[0]
    extension = content_type.split("/")[-1]
    with usage.measure("listen", STT_MODEL) as call:
        response = sarvam.get_client().speech_to_text.transcribe(
            file=(f"objection.{extension}", audio, content_type),
            model=STT_MODEL,
            mode="codemix",
            language_code="unknown",
        )
        call.update(usage.listening(seconds))
    return response.transcript.strip()
