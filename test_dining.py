import unittest
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
import app, dining, test_app, test_admin

class Dining(unittest.TestCase):
    def setUp(self):
        test_app.TestDesk.setUp(self)
        self.stay=dict(self.d,start=str(date.today()))
        app.book(self.stay)
        self.order=dict(token='a'*20,room='204',booking=1,revision=0,
                        items=[dict(id=2,name='Filter coffee',qty=2,price=110)])
    def act(self,action='place',**kwargs):
        with app.database() as c:return dining.action(c,action,kwargs or self.order)
    def test_concurrent_retry(self):
        with ThreadPoolExecutor(4) as ex:
            results=list(ex.map(lambda _:self.act(),range(4)))
        self.assertEqual(len(app.state()['orders']),1)
        self.assertTrue(all(v==dict(id=1,total=220) for v in results))
    def test_lifecycle(self):
        self.act()
        with self.assertRaises(app.Conflict):app.cancel(1)
        with self.assertRaises(ValueError):self.act('stage',id=1,status='Delivered')
        for status in ['Preparing','Ready','Delivered']:self.act('stage',id=1,status=status)
        with self.assertRaises(ValueError):self.act('stage',id=1,status='Cancelled')
        with self.assertRaises(app.Conflict):app.cancel(1)
    def test_stock(self):
        self.act()
        self.act('menu',id=2,price=230,name='Filter coffee',category='Drinks',available=True)
        self.assertEqual(app.state()['orders'][0]['total'],220)
        with self.assertRaises(ValueError):self.act(**dict(self.order,token='b'*20))
        self.act('menu',id=2,price=110,name='Filter coffee',category='Drinks',available=False)
        with self.assertRaises(ValueError):self.act(**dict(self.order,token='b'*20))
    def test_cancelled(self):
        self.act()
        self.act('stage',id=1,status='Cancelled')
        app.cancel(1)
        self.assertEqual(app.state()['orders'][0]['status'],'Cancelled')
        with self.assertRaises(ValueError):self.act(**dict(self.order,token='b'*20))
    def test_invalid(self):
        app.book(self.d)
        for change in [dict(booking=2),dict(revision=1),dict(room=''),dict(items=[]),
                       dict(items=self.order['items']*2),dict(items=[dict(self.order['items'][0],qty=-1)])]:
            with self.assertRaises(ValueError):self.act(**dict(self.order,**change))
    def test_room_conflicts(self):
        self.act()
        app.book(dict(self.stay,name='Vijay'))
        for change in [dict(booking=2),dict(room='205')]:
            with self.assertRaises(ValueError):self.act(**dict(self.order,token='c'*20,**change))
    def test_voice(self):
        r=app.chat(dict(message='Please send two coffees and a paneer sandwich',diningEnabled=True))
        self.assertEqual([i['qty'] for i in r['cart']],[2,1])
        self.assertFalse(app.state()['requests'])
        self.assertFalse(app.state()['orders'])
        self.assertTrue(app.chat(dict(message='Fire in room 205, stop my coffee order',diningEnabled=True))['urgent'])

class KitchenAPI(unittest.TestCase):
    setUp=test_admin.Management.setUp
    call=test_admin.Management.call
    def test_workflow(self):
        self.cookie=test_admin.login(self.base)
        self.call('book',dict(self.d,start=str(date.today())))
        self.call('dining/menu',dict(name='Lassi',category='Drinks',price=100,available=True))
        r=self.call('chat',dict(message='Order two lassis',diningEnabled=True))
        result=self.call('dining/place',dict(room='204',booking=1,revision=0,token='a'*20,items=r['cart']))
        self.assertEqual(result['total'],200)
        for status in ['Preparing','Ready','Delivered']:self.call('dining/stage',dict(id=result['id'],status=status))
        app.init()
        self.assertEqual(self.call('state')['orders'][0]['status'],'Delivered')
