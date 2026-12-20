import unittest, test_admin
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from pathlib import Path

class HomeFilm(unittest.TestCase):
    setUp=test_admin.Management.setUp

    def test_first_section(self):
        with urlopen(self.base+'/') as r:page=r.read().decode()
        self.assertLess(page.index('id="overview"'),page.index('id="film"'))
        self.assertLess(page.index('id="film"'),page.index('id="rooms-demo"'))
        self.assertIn('href="#film"',page)
        self.assertIn('href="/demo#reception"',page)
        self.assertIn('preload="none"',page)
        for ext,typ in [('jpg','image/jpeg'),('vtt','text/vtt'),('mp4','video/mp4')]:
            path='/promo.'+ext
            self.assertIn(path,page)
            with urlopen(Request(self.base+path,method='HEAD')) as r:
                self.assertEqual(r.headers['Content-Type'],typ)
                self.assertEqual(r.read(),b'')

    def test_seeking(self):
        movie=(Path(__file__).parent/'static'/'promo.mp4').read_bytes()
        for span,a,b in [('0-1',0,2),('12345-12500',12345,12501),('-123',len(movie)-123,len(movie)),('200-',200,len(movie))]:
            with urlopen(Request(self.base+'/promo.mp4',headers={'Range':'bytes='+span})) as r:
                self.assertEqual(r.status,206)
                self.assertEqual(r.headers['Content-Range'],f'bytes {a}-{b-1}/{len(movie)}')
                self.assertEqual(r.read(),movie[a:b])
        with self.assertRaises(HTTPError) as e:urlopen(Request(self.base+'/promo.mp4',headers={'Range':'bytes=999999999-'}))
        self.assertEqual(e.exception.code,416)
