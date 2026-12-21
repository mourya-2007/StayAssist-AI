"""Single-instance HTTPS deployment behind Railway's edge. Run with Gunicorn."""
import io, os, re, time
from collections import OrderedDict
from email.message import Message
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from werkzeug.wrappers import Request, Response
from werkzeug.exceptions import HTTPException
from werkzeug.utils import send_file
import app, connector, guest, management as mg

domain=os.getenv('STAYASSIST_HOST') or os.getenv('RAILWAY_PUBLIC_DOMAIN','')
root=Path(os.environ.get('RAILWAY_VOLUME_MOUNT_PATH') or os.environ.get('STAYASSIST_DATA','/data'))
if not root.is_dir() or (os.getenv('RAILWAY_ENVIRONMENT_ID') and not os.getenv('RAILWAY_VOLUME_MOUNT_PATH')):
    raise RuntimeError('Mount a persistent volume at /data before starting.')
os.umask(0o077)
app.DB=root/'hotel.db'
app.init()
secret=os.getenv('ADMIN_SETUP_KEY','')
with app.database() as db:
    if not mg.configured(db) and len(secret)<32:
        raise RuntimeError('Set a private ADMIN_SETUP_KEY of at least 32 random characters.')
if secret:mg.setup_key=secret
hotel=connector.start_demo(app)
static=app.ROOT/'static'
buckets=OrderedDict()
mutex=Lock()


def allowed(key,limit):
    minute=int(time.monotonic()/60)
    with mutex:
        while buckets and (len(buckets)>4096 or next(iter(buckets))[0]!=minute):
            buckets.popitem(last=False)
        key=(minute,key)
        buckets[key]=buckets.get(key,0)+1
        return buckets[key]<=limit


class Desk(app.Handler):
    """Reuse the signed-in API after checking the external host and origin."""
    def __init__(self,req):
        self.server=SimpleNamespace(server_port=443)
        self.command,self.path=req.method,req.path
        self.headers=Message()
        self.headers['Host']='localhost:443'
        self.headers['Cookie']=req.headers.get('Cookie','')
        self.headers['Content-Type']=req.content_type or ''
        self.headers['X-Speech-Language']=req.headers.get('X-Speech-Language','')
        body=req.get_data()
        self.headers['Content-Length']=str(len(body))
        self.rfile=io.BytesIO(body)
        self.wfile=io.BytesIO()
        self.out={}
        self.code=200

    def send_response(self,status):self.code=status
    def send_header(self,k,v):self.out[k]=v+'; Secure' if k=='Set-Cookie' else v
    def end_headers(self):pass

    def run(self):
        self.do_GET()
        return Response(self.wfile.getvalue(),self.code,self.out)


def error(text,status):
    return Response(app.json.dumps(dict(error=text)),status,mimetype='application/json')


def dispatch(req):
    if req.path=='/healthz':
        return Response('ok')
    if not domain or req.host!=domain:
        return error('Unknown host',403)
    if req.headers.get('X-Forwarded-Proto')!='https':
        return Response('',308,{'Location':'https://'+domain+req.path})
    if req.method not in ('GET','HEAD','POST'):return error('Method not allowed',405)
    if req.method=='POST':
        if req.headers.get('Origin')!='https://'+domain:return error('Origin rejected',403)
        if not req.content_length or req.content_length>131072:return error('Invalid size',413)
        if req.mimetype!='application/json':return error('JSON required',415)
        client=req.headers.get('X-Real-IP') or req.remote_addr or 'unknown'
        if not allowed(client,60) or not allowed('global',350):return error('Please wait a minute.',429)
    if req.path=='/api/guest' and req.method=='POST':
        d=req.get_json()
        if not isinstance(d,dict):return error('Invalid input',400)
        msg=d.get('message','')
        if not isinstance(msg,str) or len(msg)>400 or (not msg.strip() and not d.get('reset')):
            return error('Use 1–400 characters.',400)
        token,result=guest.respond(req.cookies.get('__Host-visitor'),msg.strip(),d.get('language'),d.get('reset'))
        response=Response(app.json.dumps(result),mimetype='application/json')
        response.set_cookie('__Host-visitor',token,secure=True,httponly=True,samesite='Strict',max_age=1800)
        return response
    if req.path.startswith('/api/'):
        if req.path in ('/api/transcribe','/api/speech'):return error('Use device voice.',422)
        return Desk(req).run()
    if req.method=='POST':return error('Unknown endpoint',404)
    if req.path in ('/favicon.ico','/favicon.svg','/promo.mp4','/promo.jpg','/promo.vtt','/rooms.js'):
        return send_file(static/req.path[1:],req.environ,conditional=True,max_age=3600)
    files={'/sandbox':'sandbox.html','/':'index.html','/admin':'admin.html','/demo':'guest.html','/desk':'demo.html','/hotel-demo':'hotel-demo.html'}
    if req.path not in files:return error('Page not found',404)
    if req.path=='/desk' and not mg.current(Desk(req)):
        return Response('',303,{'Location':'/admin'})
    page=(static/files[req.path]).read_text()
    if req.path=='/':
        page=page.replace('Try a conversation, make a demo booking, or connect your existing local AI backend.', 'Ask about rooms, compare rates or request help from the demo front desk.')
    if req.path=='/admin':
        page=page.replace('href="/demo','href="/desk')
        page=page.replace("const key=location.hash.startsWith('#setup=')?location.hash.slice(7):'';","let key='';")
        page=page.replace("if(session.setup){","""if(session.setup){
            const setup=document.createElement('input');
            setup.placeholder='Private setup key';setup.type='password';setup.autocomplete='off';
            setup.required=true;setup.setAttribute('aria-label','Private setup key');
            setup.oninput=()=>{key=setup.value.trim()};
            $('submit').before(setup);
        """).replace("key?'Choose a password with at least 12 characters.':'Open the private setup link printed in Terminal.'","'Enter the deployment setup key and choose a password of at least 12 characters.'").replace("disabled=!key","disabled=false")
    return Response(page,mimetype='text/html')


@Request.application
def application(req):
    req.max_content_length=131072
    try:
        response=dispatch(req)
    except HTTPException as exc:
        response=error('Request rejected',exc.code)
    except (ValueError,KeyError,TypeError,OverflowError,app.Conflict):
        response=error('Check the details and try again.',400)
    except Exception:
        response=error('Service temporarily unavailable.',503)
    h=response.headers
    h.setdefault('Cache-Control','no-store')
    h['Referrer-Policy']='no-referrer'
    h['X-Content-Type-Options']='nosniff'
    h['Strict-Transport-Security']='max-age=31536000'
    h['Permissions-Policy']='microphone=(self), camera=(), geolocation=()'
    h['Content-Security-Policy']="default-src 'self'; script-src 'self' 'unsafe-inline'; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    if req.path=='/sandbox':
        h['Content-Security-Policy']="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'"
    return response
