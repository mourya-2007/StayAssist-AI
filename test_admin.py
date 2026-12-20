import app,management as mg
import json,unittest,threading,copy
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from test_app import TestDesk as _Base
setup=_Base.setUp
del _Base

def request(base,path,data=None,cookie=''):
    headers={'Content-Type':'application/json','Cookie':cookie}
    body=json.dumps(data).encode() if data is not None else None
    return urlopen(Request(base+'/api/'+path,body,headers))

def login(base,key=mg.setup_key):
    with request(base,'login',dict(user='test',password='test only password',key=key)) as r:
        return r.headers['Set-Cookie'].split(';')[0]

class Management(unittest.TestCase):
    def setUp(self):
        setup(self)
        hotel=copy.deepcopy(app.HOTEL)
        self.addCleanup(setattr,app,'HOTEL',hotel)
        srv=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.base=f'http://127.0.0.1:{srv.server_port}'
    def call(self,path,data=None):
        with request(self.base,path,data,self.cookie) as r:return json.load(r)
    def test_login(self):
        for path,body in [('state',None),('book',self.d),('chat',{'message':'hello'}),('manage/staff',{'name':'Joe'}),('transcribe',{})]:
            with self.assertRaises(HTTPError) as e:request(self.base,path,body)
            self.assertEqual(e.exception.code,401)
        with self.assertRaises(HTTPError):login(self.base,'wrong')
        self.cookie=login(self.base)
        self.assertEqual(self.call('session')['user'],'test')
        self.call('logout',{})
        with self.assertRaises(HTTPError):self.call('state')
        with self.assertRaises(HTTPError):login(self.base)
        self.cookie=login(self.base,'')
        self.assertEqual(self.call('state')['bookings'],[])
        mg.sessions[self.cookie.split('=')[1]]=('test',0)
        with self.assertRaises(HTTPError):self.call('state')
    def test_price(self):
        self.cookie=login(self.base)
        self.call('book',dict(self.d,guests=4))
        details=dict(item='Suite',count=1,capacity=4,price=8500)
        self.call('manage/room',details)
        app.init()
        self.assertEqual(self.call('state')['bookings'][0]['rate'],6500)
        self.assertEqual(self.call('availability',self.d)['total'],17000)
        for d in (dict(details,count=0),dict(details,capacity=3)):
            with self.assertRaises(HTTPError):self.call('manage/room',d)
        with self.assertRaises(HTTPError) as e:self.call('book',dict(self.d,quotedRate=6500))
        self.assertEqual(e.exception.code,409)
    def test_team(self):
        self.cookie=login(self.base)
        self.call('chat',dict(message='I need staff'))
        self.call('manage/staff',dict(name='Maya'))
        self.call('manage/assign',dict(id=1,member=1))
        self.call('resolve/1',{})
        self.call('manage/profile',dict(guest='Jay',contact='Demo',notes='Quiet room'))
        self.call('manage/settings',dict(name='Plaza',facilities='Pool',checkin='After 3 PM',instructions='Be concise'))
        app.init()
        r=self.call('state')
        self.assertEqual(r['requests'][0]['assignee'],1)
        self.assertEqual(r['requests'][0]['done'],1)
        self.assertEqual(r['profiles'][0]['notes'],'Quiet room')
        self.assertEqual(self.call('chat',dict(message='Check-in?'))['reply'],'After 3 PM')

    def test_name_endpoint(self):
        self.cookie=login(self.base)
        self.call('book',self.d)
        review=self.call('chat',dict(message='Change my name to Raghav for booking #1'))['draft']
        self.assertEqual(review['name'],'Raghav')
        self.call('rename/1',review)
        self.assertEqual(self.call('state')['bookings'][0]['name'],'Raghav')

    def test_request_workflow(self):
        self.cookie=login(self.base)
        first=self.call('chat',dict(message="My AC isn't working and I complained twice"))
        result=self.call('chat',dict(message='Room 204',service=first['service']))
        self.call('manage/staff',dict(name='Maya'))
        ticket=self.call('requests')[0]
        self.assertEqual(ticket['priority'],'High')
        self.call('manage/request',dict(ticket,member=1,stage='In progress',eta='Today at 3 PM',update_text='Technician assigned'))
        reply=self.call('chat',dict(message='When will someone come?',service=result['service']))
        self.assertIn('3 PM',reply['reply'])
        self.call('resolve/1',{})
        app.init()
        self.assertEqual(self.call('requests')[0]['stage'],'Resolved')
        self.call('chat',dict(message='Still not fixed',service=result['service']))
        self.assertFalse(self.call('requests')[0]['done'])
