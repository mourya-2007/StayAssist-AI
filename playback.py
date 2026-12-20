"""Synthesize a local WAV using installed macOS voices. No cloud fallback."""
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

LOCALES=('en-US','en-IN','hi-IN')
slots=threading.BoundedSemaphore(2)


def inventory(raw):
    result={locale:[] for locale in LOCALES}
    for line in raw.splitlines():
        match=re.match(r'^\s*(.+?)\s+([a-zA-Z]{2})[-_]([A-Za-z]{2})\s*(?:#|$)',line)
        if match:
            name,language,region=match.groups()
            locale=language.lower()+'-'+region.upper()
            if locale in result and name not in result[locale]:
                result[locale].append(name)
    return result


def voices():
    if sys.platform!='darwin':
        return inventory('')
    try:
        output=subprocess.run(['/usr/bin/say','-v','?'],capture_output=True,timeout=5,check=True)
        return inventory(output.stdout.decode('utf-8','replace'))
    except (OSError,subprocess.SubprocessError):
        return inventory('')


def audio(data):
    text=data.get('text')
    locale=data.get('locale')
    if locale not in LOCALES or not isinstance(text,str) or not 1<=len(text.strip())<=4000:
        raise ValueError('Check the language and reply length.')
    if not slots.acquire(blocking=False):
        raise ValueError('Voice busy. Try Replay.')
    try:
        names=voices()[locale]
        name=data.get('voice') or (names[0] if names else '')
        if name not in names:
            raise ValueError('Install a '+locale+' voice in Mac Accessibility settings, then refresh voices.')
        with tempfile.TemporaryDirectory(prefix='stayassist-voice-') as folder:
            src=Path(folder)/'reply.aiff'
            dest=Path(folder)/'reply.wav'
            text=text.replace('[',' ').replace(']',' ')
            subprocess.run(['/usr/bin/say','-v',name,'-o',str(src)],input=text.encode('utf8'),
                           capture_output=True,timeout=25,check=True)
            subprocess.run(['/usr/bin/afconvert','-f','WAVE','-d','LEI16',str(src),str(dest)],
                           capture_output=True,timeout=8,check=True)
            wav=dest.read_bytes()
            if not wav.startswith(b'RIFF') or len(wav)<=44:
                raise ValueError('No audio generated. Try another installed voice.')
            return wav
    except (OSError,subprocess.SubprocessError) as error:
        raise ValueError('Mac voice unavailable. Try another voice or check its download.') from error
    finally:
        slots.release()
