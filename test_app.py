import app, unittest, tempfile, threading, json
from concurrent.futures import ThreadPoolExecutor
from datetime import date,timedelta
from urllib.request import urlopen,Request
from urllib.error import HTTPError
from unittest.mock import patch

class TestDesk(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        orig=app.DB
        self.addCleanup(setattr,app,'DB',orig)
        app.DB=app.Path(temp.name)/'test.db'
        app.init()
        self.a=date.today()+timedelta(days=1)
        self.d=dict(kind='room',item='Suite',name='Riya',start=str(self.a),end=str(self.a+timedelta(days=2)))

    def test_web(self):
        srv=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base='http://127.0.0.1:'+str(srv.server_port)
        from test_admin import login
        cookie=login(base)
        def request(path,data=None):
            body=None if data is None else json.dumps(data).encode()
            with urlopen(Request(base+'/api/'+path,data=body,headers={'Content-Type':'application/json','Cookie':cookie})) as response:
                return json.load(response)
        with urlopen(base+'/') as response:self.assertIn(b'/demo',response.read())
        with urlopen(base+'/demo') as response:self.assertIn(b'Confirm booking',response.read())
        draft={}
        for msg in ('Book a Deluxe room tomorrow','two nights','Demo Guest'):
            response=request('chat',dict(message=msg,draft=draft))
            draft=response['draft']
        self.assertEqual(draft['step'],'review')
        self.assertIn('8,000',response['reply'])
        self.assertFalse(request('state')['bookings'])
        data=dict(draft,kind='room')
        result=request('book',data)
        self.assertEqual(result['total'],8000)
        with self.assertRaises(HTTPError) as err:request('book',data)
        self.assertEqual(err.exception.code,409)
        app.init()
        self.assertEqual(request('availability',data)['available'],2)
        request('cancel/'+str(result['id']),{})
        self.assertEqual(request('availability',data)['available'],3)
        self.assertEqual(len(request('state')['chats']),3)
        with self.assertRaises(HTTPError):request('book',dict(data,end=data['start']))

    def test_last_room(self):
        app.book(self.d)
        def reserve(n):
            try:app.book(dict(self.d,name=str(n)));return True
            except app.Conflict:return False
        with ThreadPoolExecutor(5) as pool:self.assertEqual(sum(pool.map(reserve,range(5))),1)

    def test_intervals(self):
        app.book(dict(self.d,end=str(self.a+timedelta(days=1))))
        app.book(dict(self.d,start=str(self.a+timedelta(days=1))))
        app.book(dict(self.d,name='Second'))
        with self.assertRaises(app.Conflict):app.book(dict(self.d,name='Third'))

    def test_service(self):
        d=dict(self.d,kind='service',item='Spa',start=str(self.a)+'T09:30',end=str(self.a)+'T10:30')
        app.book(d)
        with self.assertRaises(app.Conflict):app.book(dict(d,name='Second'))
        app.book(dict(d,start=str(self.a)+'T10:30',end=str(self.a)+'T11:30'))

    def test_general_chat(self):
        with patch('app.urlopen',side_effect=OSError()):
            self.assertIn('FAQ',app.chat(dict(message='hello'))['mode'])
        import io
        with patch('app.urlopen',return_value=io.BytesIO(b'{"message":{"content":"Welcome"}}')):
            self.assertEqual(app.chat(dict(message='hello'))['reply'],'Welcome')

if __name__=='__main__': unittest.main()
