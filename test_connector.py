import unittest,json,os
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen
import app,connector,test_admin

class Hotel(unittest.TestCase):
    call=test_admin.Management.call
    def setUp(self):
        test_admin.Management.setUp(self)
        self.cookie=test_admin.login(self.base)
        for key in ('URL','DEMO','last','LINK'):
            self.addCleanup(setattr,connector,key,getattr(connector,key))
        connector.last={}
        connector.LINK=''
        srv=connector.start_demo(app)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

    def test_flow(self):
        self.assertTrue(self.call('connector/test',{})['ok'])
        d={}
        for msg,expected in [('I want to book a room tomorrow','nights'),('three','guests'),('four','19,500'),('yes','Open demo booking link'),('Ask staff to follow up on the hotel enquiry','local staff queue')]:
            r=self.call('chat',dict(message=msg,draft=d))
            self.assertIn(expected,r['reply'])
            d=r['draft']
        self.assertEqual(len(app.state()['requests']),1)
        self.assertFalse(app.state()['bookings'])

    def test_hindi(self):
        d={}
        for text in ('कल कमरा चाहिए','तीन','चार'):
            r=app.chat(dict(message=text,language='hi-IN',draft=d))
            d=r['draft']
        self.assertIn('19,500',r['reply'])
        self.assertIn('पुष्टि',r['reply'])

    def test_external(self):
        connector.DEMO=False
        for path in ('book','stays/assign'):
            with self.assertRaises(HTTPError) as error:self.call(path,self.d)
            self.assertEqual(error.exception.code,409)
        with self.assertRaises(HTTPError):urlopen(self.base+'/book')
        with self.assertRaises(HTTPError):test_admin.request(self.base,'connector/test',{})
        with patch.object(connector,'availability',return_value=None):
            r=app.chat(dict(message='Room tomorrow for 3 nights for 4 guests'))
            self.assertIn('verify',r['reply'])
            self.assertNotIn('₹',r['reply'])

    def test_protocol(self):
        connector.DEMO=False
        connector.URL='https://example.invalid/availability'
        with patch.dict(os.environ,STAYASSIST_PMS_TOKEN='private-token'),patch('connector.build_opener') as mock:
            send=mock.return_value.open
            read=send.return_value.__enter__.return_value.read
            read.return_value=b'{"currency":"INR","rooms":[{"item":"Sea View","capacity":4,"available":1,"total":7890}]}'
            self.assertEqual(connector.availability(self.d['start'],2,4),[(7890,'Sea View')])
            req=send.call_args.args[0]
            self.assertEqual(json.loads(req.data),dict(arrival=self.d['start'],departure=self.d['end'],guests=4))
            self.assertNotIn('private-token',str(connector.info()))
            read.return_value=b'{}'
            self.assertIsNone(connector.availability(self.d['start'],2,4))

    def talk(self,*lines,lang='en-IN'):
        d={}
        for line in lines:
            r=self.call('chat',dict(message=line,draft=d,language=lang,diningEnabled=True))
            d=r['draft']
        return r

    def test_rate_list_and_room_switch(self):
        for msg in ('Room rates?', 'कमरे का किराया क्या है?'):
            reply=self.talk(msg)['reply']
            for amount in ('2,500','4,000','6,500'):self.assertIn(amount,reply)
        initial='Standard tomorrow for two nights for two guests'
        reply=self.talk(initial,'Room rates?')['reply']
        for amount in ('5,000','8,000','13,000'):self.assertIn(amount,reply)
        self.assertIn('Deluxe is available',self.talk(initial,'Room rates?','Deluxe')['reply'])

    def test_name_after_quote(self):
        self.call('book',self.d)
        r=self.talk('Standard tomorrow for two nights for two guests','Change my name to Raghav Varma.','One.')
        d=r['draft']
        self.assertEqual(d['step'],'review')
        self.assertEqual(d['name'],'Raghav Varma')
        self.assertEqual(app.state()['bookings'][0]['name'],'Riya')
        self.call('rename/1',d)
        self.assertEqual(app.state()['bookings'][0]['name'],'Raghav Varma')
        d=self.talk('मेरा नाम बदल दो','बुकिंग नंबर एक','राघव',lang='hi-IN')['draft']
        self.assertEqual(d['name'],'राघव')
        self.assertEqual(d['step'],'review')

    def test_read_only_name(self):
        self.call('book',self.d)
        connector.DEMO=False
        self.assertIn('ask staff',self.talk('Change my name to John')['reply'])
        self.assertFalse(app.state()['requests'])
        self.talk('Change my name to John','Ask staff')
        self.assertIn('John',app.state()['requests'][0]['body'])
        self.assertEqual(app.state()['bookings'][0]['name'],'Riya')

    def test_handoff(self):
        for start,yes,lang in [('I wanna book a room','Yes, please','en-IN'),('मुझे कमरा बुक करना है','हाँ','hi-IN')]:
            info=self.talk(start,lang=lang)['view']
            self.assertNotIn('link',info)
            self.assertEqual(len(info['rows']),3)
            result=self.talk(start,yes,lang=lang)
            self.assertEqual(result['view']['link'],'/hotel-demo')
            self.assertEqual(result['draft'],{})
            self.assertNotIn('₹',result['reply'])
        with urlopen(self.base+'/hotel-demo') as response:
            self.assertIn(b'No room has been reserved',response.read())
        self.assertFalse(app.state()['bookings'])
        self.assertFalse(app.state()['requests'])

    def test_explicit_choice(self):
        prompt='Check Deluxe tomorrow for two nights for two people'
        self.assertIn('No booking started',self.talk(prompt,'No thanks')['reply'])
        self.assertNotIn('link',self.talk(prompt,'When is check-in?','yes')['view'])
        self.assertNotIn('link',self.talk(prompt,'reset','yes')['view'])
        for text in ('I want to move further in booking','go ahead','Send the booking link'):
            self.assertEqual(self.talk(prompt,text)['view']['link'],'/hotel-demo')
        connector.DEMO=False
        self.assertNotIn('link',self.talk(prompt,'yes')['view'])
        connector.LINK='https://example.org/reserve'
        self.assertEqual(self.talk(prompt,'yes')['view']['link'],connector.LINK)

    def test_spoken_corrections(self):
        first='Deluxe tomorrow for two nights for two guests'
        r=self.talk(first,'Actually make that three nights')
        self.assertIn('₹12,000',r['view']['speech'])
        self.assertIn('2 guests staying 3 nights',r['view']['speech'])
        self.assertIn('→',r['view']['title'])
        self.assertIn('₹19,500',self.talk(first,'Three nights','Suite instead')['view']['speech'])
        hi=self.talk('कल डीलक्स कमरा दो रात के लिए दो लोग','तीन रात',lang='hi-IN')
        self.assertIn('डीलक्स ₹12,000',hi['view']['speech'])
        self.assertFalse(app.state()['bookings'])

    def test_add_and_reduce(self):
        q='Kal do logon ke liye teen raat deluxe room chahiye'
        r=self.talk(q,'Add one night','What about breakfast?','Add another night','Remove two nights')
        self.assertIn('12,000',r['reply'])
        self.assertEqual(r['draft']['nights'],'3')
        self.assertIn('16,000',self.talk(q,'ek aur raat')['reply'])
        self.assertIn('How many nights in total',self.talk(q,'Remove three nights')['reply'])

    def test_clarify_and_shift(self):
        q='Deluxe tomorrow two nights for two people'
        self.assertIn('nights or guests',self.talk(q,'Make that four')['reply'])
        self.assertIn('16,000',self.talk(q,'Make that four','nights')['reply'])
        self.assertIn('Suite',self.talk(q,'Make that four','guests')['reply'])
        self.assertEqual(self.talk(q,'one day later')['draft']['start'],str(self.a+app.timedelta(days=1)))
        self.assertFalse(self.talk(q,'reset')['draft'])

    def test_combined(self):
        result=self.talk('Room tomorrow for two adults and two children, three nights. Is breakfast included? What is check-in time?')
        self.assertEqual(result['draft']['guests'],4)
        for phrase in ['2 PM','breakfast','19,500']:
            self.assertIn(phrase,result['view']['speech'])
        self.assertIn('नाश्ता',self.talk('चेक इन और नाश्ता?',lang='hi-IN')['reply'])
        self.assertIn('ग्यारह',self.talk('चेक इन और नाश्ता?',lang='hi-IN')['reply'])

    def test_unknown_and_context(self):
        q='Deluxe tomorrow two nights for two guests'
        r=self.talk(q,'Are dogs allowed?')
        self.assertNotIn('₹',r['reply'])
        self.assertFalse(app.state()['requests'])
        self.assertIn('8,000',self.talk(q,'Do you allow pets?','same dates')['reply'])
        self.assertNotIn('₹',self.talk(q,'Thanks')['reply'])
        self.talk(q,'Do you allow pets?','Ask staff')
        self.assertIn('pets',app.state()['requests'][0]['body'])

    def test_budget_followup(self):
        q='Tomorrow, two nights for two guests under 5000 per night'
        self.assertNotIn('Suite',self.talk(q,'Compare room prices')['reply'])
        self.assertIn('Suite',self.talk(q,'Remove budget','Compare room prices')['reply'])

    def test_model_context_is_limited(self):
        with patch.dict(os.environ,STAYASSIST_AI='1'),patch('app.urlopen') as mock:
            mock.return_value.__enter__.return_value.read.return_value=b'{"message":{"content":"{\\"guests\\":4,\\"price\\":1,\\"action\\":\\"book\\"}"}}'
            d=dict(start=self.d['start'],nights='3',item='Suite',name='Private Guest',request='personal note',step='guests')
            result=app.interpret('my parents and the two of us',d,{})
            payload=json.loads(mock.call_args.args[0].data)
            self.assertIn(self.d['start'],str(payload))
            self.assertNotIn('Private Guest',str(payload))
            self.assertNotIn('personal note',str(payload))
            self.assertEqual(result,{'guests':4})
