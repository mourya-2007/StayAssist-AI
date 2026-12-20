import app, test_app, unittest
from unittest.mock import patch
from datetime import timedelta

class PhaseTwo(unittest.TestCase):
    setUp=test_app.TestDesk.setUp

    def talk(self,*messages):
        d={}
        for msg in messages:
            response=app.chat(dict(message=msg,draft=d))
            d=response['draft']
        return response

    def test_followups(self):
        r=self.talk('I need a room for two people tomorrow','Deluxe','Three nights','When is check-in?','Riya Roy')
        self.assertIn('12,000',r['reply'])
        self.assertEqual(r['draft']['guests'],2)
        self.assertEqual(r['draft']['step'],'review')
        self.assertFalse(app.state()['bookings'])

    def test_capacity(self):
        r=self.talk('Deluxe tomorrow 4 guests two nights')
        self.assertIn('Suite',r['reply'])
        self.assertNotIn('Deluxe',r['reply'])

    def test_edit_full_category(self):
        n=app.book(self.d)['id']
        app.book(dict(self.d,name='Sam'))
        d=self.talk(f'Change booking #{n}','3 nights')['draft']
        self.assertEqual(d['step'],'review')
        self.assertEqual(app.book(d,n)['total'],19500)
        with self.assertRaises(app.Conflict):app.book(d,n)
        with self.assertRaises(app.Conflict):app.cancel(n,0)
        self.assertEqual(len(app.state()['bookings']),2)

    def test_lost_availability(self):
        n=app.book(dict(self.d,item='Standard'))['id']
        d=self.talk(f'Edit #{n}','Suite')['draft']
        for name in ('Sam','Ben'):app.book(dict(self.d,name=name))
        with self.assertRaises(app.Conflict):app.book(d,n)
        self.assertEqual(app.state()['bookings'][-1]['item'],'Standard')

    def test_cancel(self):
        n=app.book(self.d)['id']
        d=self.talk('Cancel my booking',str(n))['draft']
        self.assertEqual(d['action'],'cancel')
        self.assertEqual(app.state()['bookings'][0]['status'],'confirmed')
        app.cancel(n,d['revision'])
        self.assertEqual(app.state()['bookings'][0]['status'],'cancelled')

    def test_staff(self):
        self.talk('Room 321 WiFi is not working')
        self.assertIn('321',app.state()['requests'][0]['body'])

    def test_reset(self):
        self.assertFalse(self.talk('Suite tomorrow','reset')['draft'])

    def test_migrate(self):
        app.DB.unlink()
        with app.database() as c:
            c.execute('CREATE TABLE bookings(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, item TEXT, start TEXT, end TEXT, status TEXT)')
            c.execute("INSERT INTO bookings VALUES(1,'Riya','room','Suite','2032-01-01','2032-01-02','confirmed')")
        app.init()
        self.assertEqual(app.state()['bookings'][0]['revision'],0)

    def test_model_cannot_commit(self):
        import io,json
        output=dict(item='Deluxe',nights=2,start=str(self.a),action='cancel',id=1,name='Invented')
        response=io.BytesIO(json.dumps({'message':{'content':json.dumps(output)}}).encode())
        with patch.dict(app.os.environ,{'STAYASSIST_AI':'1'}),patch('app.urlopen',return_value=response):
            r=self.talk('A deluxe for a couple of evenings please')
        self.assertEqual(r['draft']['step'],'name')
        self.assertNotIn('action',r['draft'])
        self.assertNotIn('id',r['draft'])
        self.assertFalse(app.state()['bookings'])

    def test_model_down(self):
        with patch.dict(app.os.environ,{'STAYASSIST_AI':'1'}),patch('app.urlopen',side_effect=OSError()):
            r=self.talk('Suite tomorrow for two nights')
        self.assertIn('13,000',r['reply'])

    def test_family(self):
        with patch.dict(app.os.environ,{'STAYASSIST_AI':'0'}):
            msg="Hey, I'm travelling with my family tomorrow. There are four of us, and we need a room for three nights. What would you recommend?"
            r=self.talk(msg)
            self.assertIn('₹19,500',r['reply'])
            self.assertEqual(r['draft']['offer'],'Suite')
            self.assertEqual(self.talk(msg,'Yes please')['draft']['step'],'name')
            self.assertFalse(app.state()['bookings'])

    def test_temple(self):
        with patch.dict(app.os.environ,{'STAYASSIST_AI':'1'}),patch('app.urlopen',side_effect=OSError()):
            msgs=['I want to book a deluxe room for two people for three nights','Tomorrow']
            self.assertIn('unavailable',self.talk(*msgs)['mode'])
            draft=self.talk(*msgs,'Temple')['draft']
            self.assertEqual(draft['name'],'Temple')
            self.assertEqual(draft['guests'],2)
            self.assertEqual(app.book(dict(draft,kind='room'))['total'],12000)
