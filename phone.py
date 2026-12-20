"""Inbound Twilio voice only. This listener never serves the hotel website."""
import base64, hashlib, hmac, os, re, secrets, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit
from xml.etree import ElementTree as ET
from types import SimpleNamespace
import connector, services

enabled=False
calls={}
guard=threading.Lock()
TTL=900

def config():
    base=os.getenv('STAYASSIST_PHONE_ORIGIN','').rstrip('/')
    account=os.getenv('TWILIO_ACCOUNT_SID','')
    number=os.getenv('STAYASSIST_PHONE_NUMBER','')
    token=os.getenv('TWILIO_AUTH_TOKEN','')
    if not re.fullmatch(r'https://[a-zA-Z0-9.-]+',base) or not urlsplit(base).hostname:
        raise ValueError('Set STAYASSIST_PHONE_ORIGIN to the public HTTPS origin without a path.')
    if not re.fullmatch('AC[a-fA-F0-9]{32}',account) or not re.fullmatch(r'\+[1-9][0-9]{6,14}',number) or not token:
        raise ValueError('Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and STAYASSIST_PHONE_NUMBER.')
    return base,account,number,token

def signature(token,url,data):
    # Twilio form POST signature over the exact public URL and sorted fields.
    raw=url+''.join(k+data[k] for k in sorted(data))
    return base64.b64encode(hmac.new(token.encode(),raw.encode(),hashlib.sha1).digest()).decode()

def say(node,text,lang):
    text=re.sub(r'₹([0-9,]*[0-9])',lambda m:m[1].replace(',','')+(' रुपये' if lang=='hi-IN' else ' rupees'),text)
    ET.SubElement(node,'Say',language=lang,voice='Google.'+lang+'-Standard-E').text=text.replace(' · ','. ')

def twiml(result):
    root=ET.Element('Response')
    if result['ended']:
        say(root,result['reply'],result['lang'])
        ET.SubElement(root,'Hangup')
    else:
        options=dict(input='dtmf' if result['menu'] else 'speech dtmf',numDigits='1',
                     action='/turn/'+str(result['turn']),method='POST',timeout='6',actionOnEmptyResult='true')
        if not result['menu']:options.update(language=result['lang'],speechTimeout='2')
        gather=ET.SubElement(root,'Gather',**options)
        say(gather,result['reply'],result['lang'])
        if result['menu']:say(gather,'हिंदी के लिए दो दबाएँ।','hi-IN')
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)

class Call:
    def __init__(self,caller,sim):
        self.lock=threading.Lock()
        self.caller=caller if re.fullmatch(r'\+[1-9]\d{6,14}',caller) else ''
        self.sim=sim
        self.last=time.monotonic()
        self.draft={}
        self.lang='en-IN'
        self.menu=True
        self.quiet=0
        self.pending=False
        self.ended=False
        self.cache={}
        self.previous=''

    def line(self,en,hi):
        return hi if self.lang=='hi-IN' else en

    def finish(self,text):
        self.ended=True
        self.caller=''
        self.draft.clear()
        return text

    def answer(self,app,turn,speech,digit):
        line=self.line
        if turn==0:
            test=' This is a demonstration.' if self.sim or connector.DEMO else ''
            return 'Welcome to '+app.HOTEL['name']+'. I am StayAssist, the automated receptionist.'+test+' Press 1 for English.'
        m=speech.lower().strip(' .?!।')
        if turn>=24 or m in ('end call','bye','goodbye','hang up','stop','अलविदा','कॉल बंद करो'):
            return self.finish(line('Thank you for calling. Goodbye.','धन्यवाद। नमस्ते।'))
        if re.search(services.URGENT,m) or re.search('आग लगी|आपातकाल|गैस लीक',m):
            return self.finish(line('Call emergency services immediately. In India dial 112. I cannot dispatch help.',
                                    'अभी आपातकालीन सेवा को फोन करें। भारत में एक एक दो मिलाएँ। मैं मदद नहीं भेज सकता।'))
        if not digit and not m:
            self.quiet+=1
            self.pending=False
            if self.quiet>=3:return self.finish(line('I could not hear you. Goodbye.','आपकी आवाज़ नहीं आई। नमस्ते।'))
            return 'Press 1 for English.' if self.menu else line('I did not hear you. Please try again.','सुनाई नहीं दिया। फिर से बोलिए।')
        self.quiet=0
        if self.menu and digit not in ('1','2','0'):return 'Press 1 for English.'
        self.menu=False
        if self.pending and digit=='9':
            label='SIMULATED · ' if self.sim else 'PHONE · '
            details=', '.join(f'{k}={self.draft[k]}' for k in ('item','start','nights','guests') if k in self.draft)
            with app.database() as db:
                db.execute("INSERT INTO requests(body,department,topic) VALUES(?,'Front desk','Phone callback')",
                           (label+'Callback requested · unverified caller ID '+self.caller+' · '+details,))
            return self.finish(line('Your callback request is in the staff queue. No room has been reserved. Goodbye.',
                                    'अनुरोध दर्ज हो गया। कमरा बुक नहीं हुआ है। नमस्ते।'))
        self.pending=False
        if digit in ('1','2'):
            self.lang='hi-IN' if digit=='2' else 'en-IN'
            return line('Speech is processed by a voice provider. Ask about rooms, rates or hotel facilities. Press zero for a callback.',
                        ('यह डेमो है। ' if self.sim or connector.DEMO else '')+'आवाज़ का विश्लेषण वॉइस सेवा करती है। कमरे, किराए या सुविधाओं के बारे में पूछिए। कॉलबैक के लिए शून्य दबाएँ।')
        if digit=='0' or re.search(r'\b(?:staff|human|manager|agent|callback|call back|operator|receptionist)\b|स्टाफ|मैनेजर|कॉल बैक',m):
            if not self.caller:return line('Caller ID unavailable. Please contact the front desk directly.','आपका नंबर उपलब्ध नहीं है। रिसेप्शन से संपर्क करें।')
            self.pending=True
            return line('Press 9 to save your caller number and stay enquiry for a staff callback. Otherwise press 1 to continue in English or 2 for Hindi.',
                        'कॉलबैक के लिए नंबर और कमरे की जानकारी दर्ज करने के लिए नौ दबाएँ। हिंदी में जारी रखने के लिए दो दबाएँ।')
        if digit:return line('Press zero for a callback, or ask about rooms.','कॉलबैक के लिए शून्य दबाएँ या कमरे के बारे में पूछें।')
        if m in ('repeat','please repeat','दोहराओ','दोहराएँ') and self.previous:return self.previous
        if re.search(r'\b(?:change.*name|rename|name|cancel|modify|edit|refund|existing booking|order|towels|maintenance)\b|नाम|बदल|रद्द|तौलिया',m):
            self.draft.clear()
            return line('Hotel staff must verify that request. Press zero for a callback.','यह अनुरोध होटल की टीम जाँचेगी। कॉलबैक के लिए शून्य दबाएँ।')
        # No access to bookings, private profiles, chat logs, write operations or slow LLM calls.
        proxy=SimpleNamespace(HOTEL=app.HOTEL,cv=app.cv,stay_details=app.stay_details,interpret=lambda *_:{})
        view={}
        hi=self.lang=='hi-IN'
        normalized=app.cv.norm(speech)
        if re.search(r'\b(?:change|correct|edit|update|fix|replace|modify)\b.*\bname\b|\brename\b',normalized,re.I):
            return line('Press zero for a staff callback.','कॉलबैक के लिए शून्य दबाएँ।')
        reply=connector.converse(proxy,normalized,self.draft,hi,view,phone=True)
        return view.get('speech',reply)

    def turn(self,app,n,speech,digit):
        with self.lock:
            if n in self.cache:return self.cache[n]
            if self.ended or n!=len(self.cache):raise ValueError('Expired or out-of-order call.')
            self.last=time.monotonic()
            self.previous=self.answer(app,n,speech[:500],digit)
            result=dict(reply=self.previous,turn=n+1,lang=self.lang,menu=self.menu,ended=self.ended)
            self.cache[n]=result
            return result

def process(app,key,n,caller,speech='',digit='',sim=False):
    with guard:
        now=time.monotonic()
        for old in [k for k,v in calls.items() if now-v.last>TTL]:del calls[old]
        if key not in calls:
            if n!=0 or len(calls)>=512:raise ValueError('Expired call or busy. Start a new call.')
            calls[key]=Call(caller,sim)
        call=calls[key]
    return call.turn(app,n,speech,digit)

def simulate(app,body):
    if not connector.URL:raise ValueError('Start the hotel demo or configure an availability endpoint.')
    key=body.get('key','')
    n=int(body.get('turn',0))
    if not key and n==0:key=secrets.token_hex(16)
    if not isinstance(key,str) or not re.fullmatch('[0-9a-f]{32}',key):raise ValueError('Invalid call')
    result=process(app,'sim:'+key,n,'+12025550142',str(body.get('speech','')),str(body.get('digit','')),True)
    return dict(result,key=key)

def listener(app,settings,port=8765):
    base,account,number,token=settings
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def reply(self,status,body=b''):
            self.send_response(status)
            self.send_header('Content-Type','text/xml; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def do_POST(self):
            match=re.fullmatch(r'/turn/([1-9][0-9]?)',self.path)
            if not match and self.path!='/incoming':return self.reply(404)
            try:
                size=int(self.headers.get('Content-Length',0))
                if self.headers.get_content_type()!='application/x-www-form-urlencoded' or not 0<size<=32768:
                    return self.reply(400)
                fields=parse_qsl(self.rfile.read(size).decode(),keep_blank_values=True,max_num_fields=150,errors='strict')
                d=dict(fields)
                if len(fields)!=len(d):return self.reply(400)
                supplied=self.headers.get('X-Twilio-Signature','')
                if not hmac.compare_digest(signature(token,base+self.path,d),supplied):return self.reply(403)
                sid=d.get('CallSid','')
                if d.get('AccountSid')!=account or d.get('To')!=number or not re.fullmatch('CA[a-fA-F0-9]{32}',sid):
                    return self.reply(403)
                r=process(app,sid,int(match[1]) if match else 0,d.get('From',''),d.get('SpeechResult',''),d.get('Digits',''))
                return self.reply(200,twiml(r))
            except (ValueError,TypeError):return self.reply(400)
            except Exception:
                return self.reply(200,b'<Response><Say>Reception is unavailable. Please call the hotel directly.</Say><Hangup/></Response>')
    return ThreadingHTTPServer(('127.0.0.1',port),Handler)

def start(app):
    global enabled
    if not connector.URL:raise ValueError('Use --hotel-demo for test calls or set STAYASSIST_PMS_URL.')
    server=listener(app,config())
    threading.Thread(target=server.serve_forever,daemon=True).start()
    enabled=True
    return server
