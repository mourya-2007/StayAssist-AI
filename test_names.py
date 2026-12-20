import unittest, app, test_app
from unittest.mock import patch

class Names(unittest.TestCase):
    setUp=test_app.TestDesk.setUp

    def ask(self,*messages):
        d={}
        for msg in messages:
            d=app.chat(dict(message=msg,draft=d))['draft']
        return d

    def test_staged(self):
        app.book(self.d)
        with patch('app.interpret',side_effect=AssertionError):
            d=self.ask('Change my name.','One.','Raghav Varma.')
        self.assertEqual(d['step'],'review')
        self.assertEqual(d['name'],'Raghav Varma')
        self.assertEqual(app.state()['bookings'][0]['name'],'Riya')
        self.assertEqual(self.ask('Change my name to Raghav Varma','booking number one')['name'],'Raghav Varma')

    def test_one_turn(self):
        app.book(self.d)
        before=app.state()['bookings'][0]
        d=self.ask('Please change the name on booking number one to Raghav Varma.')
        app.rename_guest(d['id'],d)
        self.assertEqual(app.state()['bookings'][0],dict(before,name='Raghav Varma',revision=1))
        with self.assertRaises(app.Conflict):app.rename_guest(1,d)

    def test_draft(self):
        d=self.ask('Book Deluxe tomorrow two nights','Temple','Change my name to Raghav.')
        self.assertEqual(d['name'],'Raghav')
        self.assertEqual(d['step'],'review')
        self.assertEqual(d['nights'],'2')
        self.assertFalse(app.state()['bookings'])

    def test_duplicates(self):
        app.book(self.d)
        app.book(dict(self.d,name='Other'))
        d=self.ask('Edit booking #1','Change my name to Other')
        with self.assertRaises(app.Conflict):app.rename_guest(1,d)

    def test_service(self):
        app.book(dict(self.d,kind='service',item='Spa',start=self.d['start']+'T11:00',end=self.d['start']+'T12:00'))
        d=self.ask('Correct my name on appointment one','My name is Ana María.')
        app.rename_guest(1,d)
        self.assertEqual(app.state()['bookings'][0]['name'],'Ana María')

    def test_reset(self):
        app.book(self.d)
        self.assertEqual(self.ask('Change my name','1','reset'),{})
        self.assertEqual(app.state()['bookings'][0]['name'],'Riya')
