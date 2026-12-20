import app, services, test_app, unittest
from unittest.mock import patch

class Services(unittest.TestCase):
    setUp=test_app.TestDesk.setUp

    def say(self,text):
        with patch('app.urlopen',side_effect=OSError()):
            self.r=app.chat(dict(message=text,service=getattr(self,'s',{}),draft=getattr(self,'d',{})))
        self.s=self.r['service']
        self.d=self.r['draft']
        return self.r['reply']

    def row(self):
        return app.state()['requests'][0]

    def test_ac(self):
        self.say("My AC isn't working and I've complained twice")
        self.assertFalse(app.state()['requests'])
        self.say('two oh four')
        r=self.row()
        self.assertEqual((r['room'],r['priority'],r['department']),('204','High','Maintenance'))
        self.assertIn('haven’t provided',self.say('When will someone come?'))
        with app.database() as c:
            c.execute("INSERT INTO staff(name) VALUES('Alex')")
            services.change(c,dict(r,member=1,stage='In progress',eta='Today 3 PM',update_text='Technician on the way'))
        self.assertIn('Today 3 PM',self.say('Status of ticket one'))
        self.assertIn('Technician',self.say('Any update?'))

    def test_cancellation(self):
        self.say('Room 105 needs towels')
        self.say("I don't need the service anymore")
        self.assertFalse(self.row()['done'])
        self.say('yes')
        self.assertEqual(self.row()['stage'],'Cancelled')
        self.assertNotIn('cancelled',self.say('yes').lower())

    def test_draft_intact(self):
        self.say('Book Deluxe tomorrow 2 nights')
        draft=self.d.copy()
        self.say('Need extra towels')
        self.say('204')
        self.assertEqual(self.d,draft)
        self.say('Riya')
        self.assertEqual(self.d['step'],'review')

    def test_emergency(self):
        self.say('I need towels')
        reply=self.say('There is a fire!')
        self.assertIn('112',reply)
        self.assertTrue(self.r['urgent'])
        self.assertEqual(self.row()['priority'],'Emergency')
        self.assertFalse(self.row()['done'])
        self.assertNotIn('confirm',self.s)

    def test_multi(self):
        self.say('Room 512 needs towels and the AC is broken')
        self.assertEqual(len(app.state()['requests']),2)
        self.assertIn('Which ticket',self.say('What is the status of my complaint?'))
        self.assertIn('Ticket #1',self.say('one'))
        self.say('My problem is still not resolved')
        self.assertEqual(self.row()['priority'],'High')

    def test_faq(self):
        self.say('Is Wi-Fi included?')
        self.say('Do you have air conditioning')
        self.assertEqual(app.state()['requests'],[])
        self.assertIn('reconnect',self.say('Room 322 Wi-Fi keeps dropping'))

    def test_stale(self):
        self.say('Send towels to room 105')
        self.say('Cancel ticket #1')
        r=self.row()
        with app.database() as c:services.change(c,dict(r,member=None,stage='In progress'))
        self.say('yes')
        self.assertEqual(self.row()['stage'],'In progress')
        with app.database() as c:
            with self.assertRaises(ValueError):services.change(c,dict(r,member=None))

    def test_examples(self):
        for i,(msg,dept) in enumerate([
                ('My toilet is blocked','Maintenance'),('My key isn’t working','Front desk'),
                ('My neighbours are too loud','Security'),('My room hasn’t been cleaned','Housekeeping'),
                ('I need extra shampoo','Housekeeping'),('Please arrange an airport transfer','Transport'),
                ('Send me a coffee','Room service'),('Schedule my wake up call at 7','Front desk'),
                ('There is no hot water','Maintenance')],1):
            self.say('Room 23 '+msg)
            self.assertEqual(next(t for t in app.state()['requests'] if t['id']==i)['department'],dept)
