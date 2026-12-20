from datetime import date
import unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
import app, stays, test_admin, test_app


class Board(unittest.TestCase):
    setUp = test_app.TestDesk.setUp

    def action(self, op, **params):
        with app.database() as c:
            return stays.action(c, app.HOTEL, op, params)

    def test_dates_and_category(self):
        app.book(self.d)
        with self.assertRaises(ValueError):
            self.action('arrive',id=1,unit='301',revision=0)
        app.book(dict(self.d,start=str(date.today())))
        with self.assertRaises(ValueError):
            self.action('arrive',id=2,unit='101',revision=0)
        self.action('arrive',id=2,unit='301',revision=0)
        with self.assertRaises(app.Conflict):
            app.cancel(2)
        with self.assertRaises(app.Conflict):
            app.book(dict(self.d,revision=1),2)

    def test_concurrent_arrivals(self):
        for name in ['Ravi','Sara']:
            app.book(dict(self.d,start=str(date.today()),name=name))
        def arrive(i):
            try:
                self.action('arrive',id=i,unit='301',revision=0)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(arrive,[1,2])),1)


class Reception(unittest.TestCase):
    setUp = test_admin.Management.setUp
    call = test_admin.Management.call

    def test_full_stay(self):
        with self.assertRaises(HTTPError) as exc:
            test_admin.request(self.base,'stays/ready',dict(unit='301'))
        self.assertEqual(exc.exception.code,401)
        self.cookie=test_admin.login(self.base)
        booking=dict(self.d,start=str(date.today()),end=str(self.a))
        self.call('book',booking)
        self.call('stays/arrive',dict(id=1,revision=0,unit='301'))
        order=dict(booking=1,revision=1,room='302',token='q'*20,
                   items=[dict(id=2,name='Filter coffee',qty=2,price=110)])
        with self.assertRaises(HTTPError):
            self.call('dining/place',order)
        self.call('dining/place',dict(order,room='301'))
        close=dict(id=1,revision=1,total=6500)
        with self.assertRaises(HTTPError):
            self.call('stays/depart',close)
        for status in ['Preparing','Ready','Delivered']:
            self.call('dining/stage',dict(id=1,status=status))
        with self.assertRaises(HTTPError):
            self.call('stays/depart',close)
        bill=self.call('stays/depart',dict(close,total=6720))
        self.assertEqual(bill['total'],6720)
        app.init()
        self.assertEqual(self.call('state')['bills']['1'],bill)
        with self.assertRaises(HTTPError):
            self.call('stays/depart',dict(close,total=6720))
        self.call('book',booking)
        arrive=dict(id=2,unit='301',revision=0)
        with self.assertRaises(HTTPError):
            self.call('stays/arrive',arrive)
        self.call('stays/ready',dict(unit='301'))
        self.call('stays/arrive',arrive)
