import json
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from types import SimpleNamespace
import app
import voice


class VoiceTests(unittest.TestCase):
    def test_adapter_and_cleanup(self):
        pcm = b'\x00\x01'*16000
        files = []
        def run(args, **kwargs):
            file = Path(args[args.index('-f')+1])
            files.append(file)
            with wave.open(str(file)) as wav:
                self.assertEqual(wav.getparams()[:3],(1,2,16000))
                self.assertEqual(wav.readframes(16000),pcm)
            return SimpleNamespace(stdout=b"  Book a room.\n")
        with patch('voice.config',return_value='whisper-cli'),patch('voice.subprocess.run',run):
            self.assertEqual(voice.transcribe(pcm),'Book a room.')
        self.assertFalse(files[0].exists())

    def test_error_cleanup(self):
        with patch('voice.config',return_value='whisper-cli'),patch('voice.subprocess.run',side_effect=OSError()):
            with self.assertRaises(ValueError):voice.transcribe(bytes(8000))
        self.assertFalse(voice.lock.locked())

    def test_bounds(self):
        for n in (0,6300,6401,voice.LIMIT+2):
            with self.assertRaises(ValueError):voice.transcribe(bytes(n))

    def test_http(self):
        import tempfile
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(setattr,app,'DB',app.DB)
        app.DB=Path(directory.name)/'voice.db'
        app.init()
        srv=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base=f'http://127.0.0.1:{srv.server_port}/api/'
        from test_admin import login
        cookie=login(base[:-5])
        with patch('voice.config',return_value=None):
            with urlopen(Request(base+'voice',headers={'Cookie':cookie})) as r:self.assertFalse(json.load(r)['whisper'])
        def submit(data,origin=base[:-5]):
            req=Request(base+'transcribe',data,{'Content-Type':'application/octet-stream','Origin':origin,'Cookie':cookie})
            with urlopen(req) as r:return json.load(r)
        with patch('voice.transcribe',return_value='Three nights') as decode:
            self.assertEqual(submit(bytes(6400))['text'],'Three nights')
            with self.assertRaises(HTTPError) as e:submit(b'bad')
            self.assertEqual(e.exception.code,400)
            with self.assertRaises(HTTPError) as e:submit(bytes(6400),'https://other.example')
            self.assertEqual(e.exception.code,403)
            decode.assert_called_once()

    def test_spoken_reference(self):
        with patch('app.active',return_value=dict(id=2,item='Suite',name='Sam',start='2031-01-01',end='2031-01-02')) as lookup:
            with patch('app.database'):
                d={}
                app.respond_chat('Cancel booking number two.',d,[])
                self.assertEqual(lookup.call_args.args[1],2)
                self.assertEqual(d['step'],'review')
