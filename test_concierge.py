import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.error import HTTPError
import test_admin
import app

EXAMPLE="I'm in room 301. The AC isn't working, and could you send two coffees?"


class GuestDesk(unittest.TestCase):
    call=test_admin.Management.call

    def setUp(self):
        test_admin.Management.setUp(self)
        self.cookie=test_admin.login(self.base)
        self.call('book',dict(self.d,start=str(date.today()),end=str(self.a)))
        self.call('stays/arrive',dict(id=1,revision=0,unit='301'))
        self.identity=dict(id=1,revision=1,unit='301',verified=True)
        self.key=self.call('desk',self.identity)['key']

    def say(self,message,proposal='',**extra):
        return self.call('chat',dict(message=message,desk=self.key,proposal=proposal,diningEnabled=True,**extra))

    def empty(self):
        data=self.call('state')
        self.assertEqual((data['orders'],data['requests']),([],[]))

    def test_follow_up(self):
        review=self.say(EXAMPLE)
        self.assertIn('₹220',review['reply'])
        self.empty()
        self.assertTrue(self.say('Confirm all',review['proposal'])['submitted'])
        self.assertIn('No staff assigned',self.say('Has the technician been assigned?')['reply'])
        self.call('manage/staff',dict(name='Ravi'))
        self.call('manage/assign',dict(id=1,member=1))
        self.call('dining/stage',dict(id=1,status='Preparing'))
        self.assertIn('Ravi',self.say('Has the technician been assigned?')['reply'])
        self.assertIn('Preparing',self.say("Where’s my coffee?")['reply'])
        self.assertIn('तैयार हो रहा है',self.say('मेरी कॉफी कहाँ है?')['reply'])
        for stage in ['Ready','Delivered']:
            self.call('dining/stage',dict(id=1,status=stage))
        self.assertIn('Delivered',self.say('Request status')['reply'])
        self.assertEqual(self.call('stays/depart',dict(id=1,revision=1,total=6720))['total'],6720)
        self.assertTrue(self.say('Where is my coffee?')['expired'])

    def test_verification(self):
        with self.assertRaises(HTTPError):self.call('desk',dict(self.identity,verified=False))
        with self.assertRaises(HTTPError):self.call('desk',dict(self.identity,unit='302'))
        self.assertTrue(self.call('chat',dict(message=EXAMPLE,diningEnabled=True))['verify'])
        self.assertIn('mismatch',self.say('Room 302 needs towels')['reply'])
        self.call('desk',dict(end=True,key=self.key))
        self.assertTrue(self.say(EXAMPLE)['expired'])
        self.empty()

    def test_languages_and_discard(self):
        for msg in ['एसी काम नहीं कर रहा और दो कॉफी भेजो','AC kharab hai aur do coffee bhej do']:
            review=self.say(msg)
            self.assertIn('एसी' if msg.startswith('एसी') else 'Air conditioning',review['reply'])
            self.assertIn('₹220',review['reply'])
            self.say('Discard')
            self.assertFalse(self.say('yes',review['proposal']).get('submitted'))
        self.empty()

    def test_emergency_interrupt(self):
        r=self.say(EXAMPLE)
        self.assertTrue(self.say('Room 301 में आग लगी है और दो कॉफी भेजो')['urgent'])
        self.assertFalse(self.say('yes',r['proposal']).get('submitted'))
        state=self.call('state')
        self.assertEqual(state['orders'],[])
        self.assertEqual([x['priority'] for x in state['requests']],['Emergency'])

    def test_atomic_price_change(self):
        r=self.say(EXAMPLE)
        self.call('dining/menu',dict(id=2,name='Filter coffee',price=180,available=True,category='Drinks'))
        self.assertIn('changed',self.say('yes',r['proposal'])['reply'])
        self.empty()

    def test_double_confirm(self):
        r=self.say(EXAMPLE)
        with ThreadPoolExecutor(2) as pool:
            answers=list(pool.map(lambda i:self.say('yes',r['proposal']),range(2)))
        self.assertEqual(sum(bool(a.get('submitted')) for a in answers),1)
        state=self.call('state')
        self.assertEqual((len(state['orders']),len(state['requests'])),(1,1))

    def test_preferences_and_expiry(self):
        r=self.say('Remember I prefer a quiet room')
        self.say('yes',r['proposal'])
        self.assertIn('quiet room',self.say('My preferences')['reply'])
        self.assertIn('quiet room',self.call('state')['wishes']['1'])
        r=self.say(EXAMPLE)
        with app.database() as c:c.execute('UPDATE desk SET expires=0')
        self.assertTrue(self.say('yes',r['proposal'])['expired'])
        self.empty()
