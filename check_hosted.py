"""Run separately with the hosted requirements installed. Uses a temporary database."""
import os, secrets, tempfile, unittest
from werkzeug.test import Client
from werkzeug.wrappers import Response


class Cloud(unittest.TestCase):
    domain='https://demo.example'
    def call(self,path,body=None,client=None,origin=None,**headers):
        response=(client or self.client).open(path,method='POST' if body is not None else 'GET',
            json=body,base_url=self.domain,headers={'X-Forwarded-Proto':'https','Origin':origin or self.domain,**headers})
        self.addCleanup(response.close)
        return response

    def setUp(self):
        self.client=Client(hosted.application,Response)

    def test_sign_in(self):
        self.assertEqual(self.call('/api/state').status_code,401)
        self.assertEqual(self.call('/desk').status_code,303)
        creds=dict(user='operator',password=secrets.token_urlsafe())
        self.assertEqual(self.call('/api/login',creds).status_code,403)
        self.assertEqual(self.call('/api/login',creds,origin='https://another.example').status_code,403)
        response=self.call('/api/login',dict(**creds,key=hosted.secret))
        self.assertEqual(response.status_code,200)
        for attr in ('Secure','HttpOnly','SameSite=Strict'):
            self.assertIn(attr,response.headers['Set-Cookie'])
        self.assertTrue(self.call('/api/state').json['integration']['enabled'])
        self.assertEqual(self.call('/desk').status_code,200)
        self.call('/api/logout',{})
        self.assertEqual(self.call('/api/state').status_code,401)
        self.assertEqual(self.call('/api/login',creds).status_code,200)

    def test_guest(self):
        def say(text,client=None,language='en-IN'):
            return self.call('/api/guest',dict(message=text,language=language),client).json
        self.assertIn('₹12,000',say('Deluxe tomorrow for two guests three nights')['reply'])
        self.assertFalse(say('yes',Client(hosted.application,Response))['link'])
        self.assertIn('₹16,000',say('Add one night')['reply'])
        self.assertTrue(say('yes')['link'])
        self.assertIn('₹2,500',say('how expensive is a stay')['reply'])
        self.assertIn('नाश्ता',say('क्या क्या मिलता है',language='hi-IN')['reply'])
        self.assertIn('Housekeeping',say('Room 204 needs towels')['reply'])
        with hosted.app.database() as db:
            self.assertEqual(db.execute("SELECT room FROM requests WHERE department='Housekeeping'").fetchone()[0],'204')
        self.assertNotIn('Housekeeping',say('status of ticket 1')['reply'])
        self.assertEqual(self.call('/api/book',{}).status_code,401)

    def test_sandbox(self):
        r=self.call('/sandbox')
        self.assertEqual(r.status_code,200)
        self.assertIn("connect-src 'none'",r.headers["Content-Security-Policy"])
        self.assertNotIn("Set-Cookie",r.headers)
        self.assertIn(b"StayAssistDemo",r.data)
        self.assertEqual(self.call('/api/state').status_code,401)

    def test_web(self):
        self.assertEqual(self.call('/promo.mp4',Range='bytes=0-15').status_code,206)
        for path in ['/','/demo','/admin','/rooms.js','/hotel-demo','/healthz']:
            self.assertEqual(self.call(path).status_code,200)
        self.assertNotIn(hosted.secret,self.call('/admin').text)
        self.assertEqual(self.call('/hotel.db').status_code,404)


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(STAYASSIST_HOST='demo.example',RAILWAY_VOLUME_MOUNT_PATH=tmp,
                          ADMIN_SETUP_KEY=secrets.token_urlsafe())
        import hosted
        unittest.main()
