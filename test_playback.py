import unittest
from unittest.mock import patch
from pathlib import Path
import playback, app, test_app
from types import SimpleNamespace

class Playback(unittest.TestCase):
    setUp=test_app.TestDesk.setUp

    def test_locale_inventory(self):
        v=playback.inventory('Samantha     en_US    # Hello\nLekha hi_IN # नमस्ते\nRishi en_IN # Hi\nSamantha en_US # Hi\nA Voice en-GB # Hello')
        self.assertEqual(v,{'en-US':['Samantha'],'hi-IN':['Lekha'],'en-IN':['Rishi']})

    def test_voice_missing(self):
        with patch('playback.voices',return_value=playback.inventory('Rishi en_IN # Hello')):
            for lang in ('en-US','hi-IN'):
                with self.assertRaises(ValueError):playback.audio(dict(locale=lang,text='Hello'))

    def test_mac_fallback(self):
        calls=[]
        def run(command,**kwargs):
            calls.append(command)
            if 'afconvert' in command[0]:
                Path(command[-1]).write_bytes(b'RIFF'+bytes(256))
            return SimpleNamespace(stdout=b'')
        with patch('playback.voices',return_value=playback.inventory('Lekha hi_IN # Hi')),patch('playback.subprocess.run',side_effect=run):
            audio=playback.audio(dict(locale='hi-IN',text='नमस्ते'))
            self.assertTrue(audio.startswith(b'RIFF'))
            self.assertEqual(calls[0][2],'Lekha')
            self.assertFalse(Path(calls[1][-1]).exists())

    def test_switch_back(self):
        with patch.dict(app.os.environ,{'STAYASSIST_AI':'0'}):
            first=app.chat(dict(language='hi-IN',message='Deluxe tomorrow two nights'))
            self.assertIn('किराया',first['reply'])
            next_turn=app.chat(dict(language='en-US',draft=first['draft'],message='Riya'))
            self.assertIn('Thanks',next_turn['reply'])
            self.assertNotIn('hi',next_turn['draft'])

    def test_faq_hindi(self):
        self.assertIn('चेक',app.chat(dict(language='hi-IN',message='Check-in?'))['reply'])
