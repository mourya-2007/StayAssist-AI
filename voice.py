"""Local whisper.cpp adapter. Accept only short mono PCM turns from the UI."""
import os
import re
import shutil
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

MODEL = Path(os.environ.get('WHISPER_MODEL', Path(__file__).with_name('ggml-base.en.bin')))
LIMIT = 16000 * 2 * 20
lock = threading.Lock()


def config():
    executable = shutil.which(os.environ.get('WHISPER_CLI', 'whisper-cli'))
    return executable if MODEL.is_file() else None


def multilingual():
    return '.en.' not in MODEL.name.lower()


def transcribe(pcm,language='en'):
    if language not in ('hi','en') or (language=='hi' and not multilingual()):
        raise ValueError('Hindi requires a multilingual Whisper model.')
    if len(pcm) % 2 or not 6400 <= len(pcm) <= LIMIT:
        raise ValueError('Record between 0.2 and 20 seconds of audio.')
    exe = config()
    if not exe:
        raise ValueError('Local Whisper is missing. See START-HERE.txt.')
    if not lock.acquire(blocking=False):
        raise ValueError('Whisper is busy. Try again in a moment.')
    try:
        with tempfile.TemporaryDirectory(prefix='stayassist-') as folder:
            audio = Path(folder) / 'turn.wav'
            with wave.open(str(audio), 'wb') as out:
                out.setparams((1, 2, 16000, 0, 'NONE', 'NONE'))
                out.writeframes(pcm)
            run = subprocess.run([exe, '-m', str(MODEL), '-f', str(audio),
                                  '-l', language, '-nt', '-np'],
                                 capture_output=True, timeout=45, check=True)
            text = ' '.join(run.stdout.decode('utf8').split())
            if not text or re.fullmatch(r'\[.*\]|\(.*\)',text):
                raise ValueError('No speech recognized. Please try again.')
            return text[:2000]
    except (OSError, subprocess.SubprocessError, UnicodeError) as error:
        raise ValueError('Whisper failed. Check the model and whisper-cli installation.') from error
    finally:
        lock.release()
