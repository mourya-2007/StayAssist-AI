import app, test_app, unittest, voice
from unittest.mock import patch

class Conversation(unittest.TestCase):
    setUp=test_app.TestDesk.setUp

    def ask(self,*turns):
        draft={}
        with patch.dict(app.os.environ,{'STAYASSIST_AI':'0'}):
            for text in turns:
                result=app.chat(dict(message=text,draft=draft))
                draft=result['draft']
        return result

    def test_multi(self):
        r=self.ask('A room tomorrow for 2 guests for three nights under five thousand per night. Is breakfast included?')
        self.assertIn('breakfast',r['reply'])
        self.assertIn('Deluxe',r['reply'])
        self.assertNotIn('Suite',r['reply'])

    def test_limits(self):
        r=self.ask('Book Deluxe tomorrow three nights under ₹12,000 total')
        self.assertEqual(r['draft']['offer'],'Standard')
        r=self.ask('Book Deluxe tomorrow three nights up to ₹12,000 total')
        self.assertEqual(r['draft']['step'],'name')
        self.assertEqual(self.ask('room tomorrow under 2000','remove budget')['draft']['step'],'item')

    def test_hindi(self):
        r=self.ask('कल दो लोगों के लिए तीन रात डीलक्स कमरा चाहिए','मेरा नाम राघव है')
        self.assertEqual(r['draft']['name'],'राघव')
        self.assertIn('₹12,000',r['reply'])
        self.assertEqual(r['draft']['step'],'review')

    def test_mixed(self):
        r=self.ask('Kal do logon ke liye teen raat deluxe room chahiye')
        self.assertEqual(r['draft']['guests'],2)
        self.assertEqual(r['draft']['nights'],'3')

    def test_corrections(self):
        turns=['Deluxe tomorrow for three nights','Riya','Actually make that four nights']
        self.assertIn('₹16,000',self.ask(*turns)['reply'])
        r=self.ask(*turns,'Add one night')
        self.assertEqual(r['draft']['name'],'Riya')
        self.assertEqual(r['draft']['nights'],'5')
        self.assertFalse(app.state()['bookings'])

    def test_preference(self):
        turns=['Book a Deluxe room tomorrow for two nights','Quiet room please','Maya']
        d=self.ask(*turns)['draft']
        app.book(dict(d,kind='room'))
        self.assertFalse(app.state()['profiles'])
        app.book(dict(d,kind='room',name='Jack',remember=True))
        self.assertIn('Quiet room',app.state()['profiles'][0]['notes'])

    def test_whisper(self):
        with patch.object(voice,'MODEL',app.Path('ggml-base.en.bin')):
            with self.assertRaises(ValueError):voice.transcribe(bytes(8000),'hi')
