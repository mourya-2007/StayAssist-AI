import unittest
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import urlopen
import test_admin


class Assignments(unittest.TestCase):
    call = test_admin.Management.call
    setUp = test_admin.Management.setUp

    def test_separate_pages(self):
        def page(path):
            with urlopen(self.base + path) as response:
                return response.read().decode()
        home = page('/')
        self.assertIn('href="/demo"', home)
        self.assertNotIn('<dialog id="demo"',home)
        self.assertIn('id="rooms-demo"',home)
        self.assertIn('id="findChat"',page('/demo'))
        self.assertIn('href="/demo"',page('/admin'))
        self.assertIn('function roomPicker',page('/rooms.js'))
        with self.assertRaises(HTTPError) as exc:
            test_admin.request(self.base,'stays/plan',dict(id=1,unit='301',revision=0))
        self.assertEqual(exc.exception.code,401)

    def test_preassignment(self):
        self.cookie=test_admin.login(self.base)
        self.call('book',self.d)
        d=dict(id=1,revision=0,unit='301')
        self.call('stays/plan',d)
        b=self.call('state')['bookings'][0]
        self.assertEqual((b['unit'],b['arrived'],b['planned']),('','','301'))
        with self.assertRaises(HTTPError):
            self.call('stays/arrive',dict(d,revision=1))
        with self.assertRaises(HTTPError):
            self.call('stays/plan',dict(d,unit='302'))
        self.call('stays/plan',dict(d,unit='302',revision=1))
        self.call('stays/plan',dict(d,unit='',revision=2))
        self.assertEqual(self.call('state')['bookings'][0]['planned'],'')

    def test_overlapping_dates(self):
        self.cookie=test_admin.login(self.base)
        for name in ['A','B']:
            self.call('book',dict(self.d,name=name))
        def assign(i):
            try:
                self.call('stays/plan',dict(id=i,revision=0,unit='301'))
                return True
            except HTTPError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(assign,[1,2])),1)
        self.call('book',dict(self.d,name='C',start=self.d['end'],end=str(self.a+timedelta(days=3))))
        self.assertTrue(assign(3))

    def test_today(self):
        self.cookie=test_admin.login(self.base)
        today=dict(self.d,start=str(date.today()))
        self.call('book',today)
        self.call('book',dict(today,name='Other'))
        d=dict(id=1,unit='301',revision=0)
        with self.assertRaises(HTTPError):
            self.call('stays/plan',dict(d,unit='101'))
        self.call('stays/plan',d)
        with self.assertRaises(HTTPError):
            self.call('stays/arrive',dict(d,id=2))
        self.call('stays/arrive',dict(d,revision=1))
        self.assertEqual(self.call('state')['bookings'][1]['unit'],'301')

    def test_edit_releases_assignment(self):
        self.cookie=test_admin.login(self.base)
        self.call('book',self.d)
        self.call('stays/plan',dict(id=1,unit='301',revision=0))
        self.call('edit/1',dict(self.d,start=str(date.today()),revision=1))
        self.assertEqual(self.call('state')['bookings'][0]['planned'],'')
