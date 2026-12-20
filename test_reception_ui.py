import unittest
from pathlib import Path
from html.parser import HTMLParser


class DeskMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.languages = []
        self.tabs = set()
        self.groups = set()
        self.picker = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if 'id' in a:
            self.ids.append(a['id'])
        if tag == 'select':
            self.picker = a.get('id') == 'speechLang'
        elif tag == 'option' and self.picker:
            self.languages.append(a['value'])
        if 'data-group' in a:
            self.groups.add(a['data-group'])
        if 'data-tab' in a:
            self.tabs.add(a['data-tab'])

    def handle_endtag(self, tag):
        if tag == 'select':
            self.picker = False


class ReceptionUI(unittest.TestCase):
    def setUp(self):
        self.page = (Path(__file__).parent/'static'/'demo.html').read_text()
        self.ui = DeskMarkup()
        self.ui.feed(self.page)

    def test_languages(self):
        self.assertEqual(self.ui.languages, ['en-IN','hi-IN'])
        self.assertNotIn('en-US',self.page)

    def test_controls(self):
        self.assertEqual(len(self.ui.ids),len(set(self.ui.ids)))
        self.assertEqual(self.ui.tabs,self.ui.groups)
        self.assertEqual(self.ui.groups,{'essentials','changes','requests'})
        for name in ['chat','message','send','voiceOptions','fresh','mic','resident','dining','reviewBooking','deskReview']:
            self.assertIn(name,self.ui.ids)
