import unittest,threading,urllib.parse,urllib.request,urllib.error,xml.etree.ElementTree as ET
import app,phone,connector,test_admin
from unittest.mock import patch

class Telephone(unittest.TestCase):
    call=test_admin.Management.call
    def setUp(self):
        test_admin.Management.setUp(self)
        self.cookie=test_admin.login(self.base)
        for k in ('URL','DEMO','last'):
            self.addCleanup(setattr,connector,k,getattr(connector,k))
        connector.last={}
        hotel=connector.start_demo(app)
        self.addCleanup(hotel.server_close)
        self.addCleanup(hotel.shutdown)
        phone.calls.clear()
        self.addCleanup(phone.calls.clear)
        self.config=('https://test.example','AC'+'1'*32,'+12025550120','test-token')
        srv=phone.listener(app,self.config,0)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        self.origin='http://127.0.0.1:'+str(srv.server_port)

    def post(self,n,words='',key='',sid='a',valid=True,to=None,path=None):
        base,account,num,secret=self.config
        payload=dict(AccountSid=account,To=to or num,From='+12025550123',CallSid='CA'+sid*32)
        if key:payload['Digits']=key
        if words:payload['SpeechResult']=words
        path=path or ('/turn/'+str(n) if n else '/incoming')
        header=phone.signature(secret,base+path,payload) if valid else 'bad'
        with urllib.request.urlopen(urllib.request.Request(self.origin+path,
            urllib.parse.urlencode(payload).encode(),{'X-Twilio-Signature':header})) as r:
            return ET.fromstring(r.read())

    def test_official_vector(self):
        fields=dict(CallSid='CA1234567890ABCDE',Caller='+14158675310',Digits='1234',From='+14158675310',To='+18005551212')
        self.assertEqual(phone.signature('12345','https://example.com/myapp.php?foo=1&bar=2',fields),'L/OH5YylLD5NRKLltdqwSvS0BnU=')

    def test_boundaries(self):
        for kwargs,code in [({'valid':False},403),({'to':'+12025550199'},403),({'path':'/admin'},404),({'path':'/api/state'},404)]:
            with self.assertRaises(urllib.error.HTTPError) as exc:self.post(0,**kwargs)
            self.assertEqual(exc.exception.code,code)
        with self.assertRaises(urllib.error.HTTPError):test_admin.request(self.base,'phone/test',{})
        with self.assertRaises(urllib.error.HTTPError):self.post(3,'no session')

    def test_dialogue(self):
        self.assertEqual(self.post(0).find('Gather').get('action'),'/turn/1')
        self.assertEqual(self.post(1,key='1').find('Gather').get('language'),'en-IN')
        with patch('app.interpret',side_effect=AssertionError):
            q=self.post(2,'Deluxe tomorrow for two nights for two people')
            self.assertIn('8000 rupees',q.findtext('Gather/Say'))
            self.assertNotIn('link',q.findtext('Gather/Say'))
            self.assertIn('12000 rupees',self.post(3,'actually three nights').findtext('Gather/Say'))
        self.post(4,key='0')
        self.assertFalse(app.state()['requests'])
        for _ in range(2):self.assertIsNotNone(self.post(5,key='9').find('Hangup'))
        self.assertEqual(len(app.state()['requests']),1)
        self.assertIn('+12025550123',app.state()['requests'][0]['body'])
        self.assertFalse(app.state()['bookings'])
        self.assertFalse(app.state()['chats'])

    def test_isolation(self):
        self.post(0);self.post(0,sid='b')
        self.post(1,key='1');self.post(1,key='2',sid='b')
        self.post(2,'Deluxe tomorrow for three nights for two people')
        r=self.post(2,'कमरे का किराया',sid='b')
        self.assertEqual(r.find('Gather').get('language'),'hi-IN')
        self.assertIn('2500 रुपये',r.findtext('Gather/Say'))
        self.assertIn('verify',self.post(3,'change my name on booking one').findtext('Gather/Say'))
        self.assertIsNotNone(self.post(4,'there is a fire').find('Hangup'))

    def test_simulator(self):
        b=self.call('phone/test',{})
        for digit in ('1','0','9'):
            b=self.call('phone/test',dict(key=b['key'],turn=b['turn'],digit=digit))
        self.assertTrue(b['ended'])
        self.assertIn('SIMULATED',app.state()['requests'][0]['body'])

    def test_decline_and_silence(self):
        self.post(0);self.post(1,key='1');self.post(2,key='0');self.post(3,key='1');self.post(4,key='9')
        self.assertFalse(app.state()['requests'])
        self.post(5);self.post(6)
        self.assertIsNotNone(self.post(7).find('Hangup'))
