"""Read-only availability adapter. No names, contact details or transcripts leave here."""
from datetime import date,timedelta
import json, os, re, threading, time
import dialogue
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

URL=os.getenv('STAYASSIST_PMS_URL','').strip()
LINK=os.getenv('STAYASSIST_BOOKING_URL','').strip()
DEMO=False
lock=threading.Lock()
last={}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def safe_url(url):
    try:
        parsed=urlsplit(url)
        _=parsed.port
    except ValueError:return False
    return bool(parsed.hostname and not parsed.username and not parsed.password and
                (parsed.scheme=='https' or (parsed.scheme=='http' and parsed.hostname in ('localhost','127.0.0.1'))))


def info():
    with lock:
        return dict(enabled=bool(URL),source='Sample hotel API' if DEMO else 'Hotel API' if URL else 'Local simulator',
                    link=LINK if URL and LINK and safe_url(LINK) else '',**last)


def availability(start,nights,guests):
    end=str(date.fromisoformat(start)+timedelta(days=nights))
    payload=dict(arrival=start,departure=end,guests=guests)
    mark=time.monotonic()
    try:
        if not safe_url(URL):raise ValueError()
        headers={'Content-Type':'application/json','Accept':'application/json'}
        token=os.getenv('STAYASSIST_PMS_TOKEN','')
        if token and not DEMO:headers['Authorization']='Bearer '+token
        req=Request(URL,data=json.dumps(payload).encode(),headers=headers)
        with build_opener(NoRedirect).open(req,timeout=5) as response:
            raw=response.read(65537)
        if len(raw)>65536:raise ValueError()
        data=json.loads(raw)
        if data['currency']!='INR' or not isinstance(data['rooms'],list):raise ValueError()
        rooms=[]
        for r in data['rooms']:
            name=r['item']
            if not isinstance(name,str) or not re.fullmatch(r'[\w .&()-]{1,60}',name):raise ValueError()
            for k in ('available','capacity','total'):
                if type(r[k])!=int or not 0<=r[k]<=10**9:raise ValueError()
            if r['available'] and r['capacity']>=guests and r['total']>0:
                rooms.append((r['total'],name))
        ok=True
    except (ValueError,KeyError,TypeError,OSError,HTTPException,OverflowError):
        ok=False
    with lock:
        last.update(ok=ok,ms=round(1000*(time.monotonic()-mark)),checked=int(time.time()))
    return sorted(rooms) if ok else None


def converse(app,msg,d,hi,view,phone=False):
    m=msg.lower().strip(' .!?।')
    def say(en,hindi):return hindi if hi else en
    offered=d.pop('offered',0)
    if offered and re.fullmatch(r'no(?:,? thanks| thank you)?|not now|maybe later|nope|later|अभी नहीं|नहीं धन्यवाद',m):
        d.clear()
        return say('Of course. No booking started.', 'ठीक है। बुकिंग शुरू नहीं की गई।')
    if m in ('reset','stop','no','discard','start over','cancel','never mind'):
        d.clear()
        return say('Enquiry cleared.','पूछताछ हटा दी गई।')
    if m in ('thanks','thank you','thanks a lot','thank you so much','great thanks','shukriya','धन्यवाद','शुक्रिया'):
        return say('You’re welcome.','आपका स्वागत है।')
    if m in ('hello','hi','hey','नमस्ते'):
        return say('Hello! I can check room rates or answer hotel questions.','नमस्ते! मैं कमरों का किराया और होटल की जानकारी बता सकता हूँ।')

    # A quote never identifies a reservation. Start a separate correction.
    rates=re.search(r'\b(?:rates?|prices?|pricing|charges?|tariffs?|costs?|how much|compare|options|other rooms|all rooms|kiraya|daam)\b|रेट|दाम|कितने का',m)
    rename=re.search(r'\b(?:change|correct|edit|update|fix|replace|modify)\b.*\bname\b|\brename\b',m)
    if not rates and (rename or d.get('action')=='rename'):
        if phone:return say('Press zero for staff assistance.','मदद के लिए शून्य दबाएँ।')
        if not DEMO:
            d.clear()
            d.update(step='correction',request=msg[:300])
            return say('Only hotel staff can change a reservation. Say “ask staff” to log this name correction locally.',
                       'बुकिंग पर नाम सिर्फ होटल बदल सकता है। अनुरोध दर्ज करने के लिए स्टाफ बोलें।')
        if d.get('action')!='rename':d.clear()
        try:
            reply=app.name_request(msg,d)
        except app.Conflict:
            d.clear()
            d.update(step='rename_number',action='rename')
            return say('No active demo booking found. Check the booking number and try again.',
                       'यह बुकिंग नहीं मिली। बुकिंग नंबर फिर से बताइए।')
        if hi:
            if d.get('step')=='rename_number':return 'अपनी बुकिंग का नंबर बताइए।'
            if d.get('step')=='rename_name':return 'सही पूरा नाम बताइए।'
            if d.get('step')=='review':return f"बुकिंग नंबर {d['id']} में {d['original']} की जगह {d['name']}? नाम जाँचकर Save name दबाएँ।"
        return reply or 'Check the spelling, then select Save name or Discard.'
    if d.get('step')=='correction' and not re.search(r'\b(human|staff|manager)\b|स्टाफ',m):d.clear()
    fields={k:d[k] for k in ('start','nights','guests','item','step','limit','scope','strict','compare','request','unclear') if k in d}
    if d.get('action')=='rename':fields={}
    d.clear()
    d.update(fields)
    if re.search(r'\b(cancel|refund|rename|modify|edit|change my booking|change my name)\b|रद्द',m):
        d.clear()
        return say('Please contact hotel reservations to change an existing stay.','बुकिंग बदलने के लिए होटल से संपर्क करें।')
    if re.search(r'\b(human|staff|manager)\b|स्टाफ',m):
        if phone:return say('Press zero for a callback.','कॉलबैक के लिए शून्य दबाएँ।')
        detail='Hotel enquiry · '+', '.join(f'{k}={v}' for k,v in d.items() if k!='step')+' · '+msg
        with app.database() as c:
            n=c.execute("INSERT INTO requests(body,department,topic) VALUES(?,'Front desk','Reservation enquiry')",(detail,)).lastrowid
        d.clear()
        return say(f'Enquiry #{n} saved in the local staff queue. No room has been booked.',
                   f'अनुरोध नंबर {n} स्थानीय स्टाफ सूची में है। कमरा बुक नहीं हुआ है।')
    # A positive response belongs only to the immediately preceding offer.
    direct=re.search(r'\b(?:booking|reservation|book) link\b|\blink (?:to|for) (?:book|reserv)|बुकिंग लिंक|लिंक भेज',m)
    yes=re.fullmatch(r'(?:yes|sure|ok(?:ay)?|please|confirm|book it|proceed|continue|go ahead|send (?:the )?link|हाँ|आगे बढ़ें|आगे बढ़ो|बुक कर दो)(?:[, ]+(?:please|go ahead|proceed|book it|continue|send (?:it|the link)))?',m)
    proceed=re.search(r'\b(?:go ahead|proceed|move (?:ahead|forward|further)|continue (?:with|to)|book (?:it|now|this|the room))\b|आगे बढ़|बुक कर',m)
    negative=re.search(r"\b(?:no|not|don’t|don't|never|later)\b|नहीं|मत ",m)
    if negative and (direct or yes or proceed):
        return say('No booking started.','बुकिंग शुरू नहीं की गई।')
    if direct or (offered and (yes or proceed)):
        if phone:
            return say('Please book through the hotel website or press zero for a callback. No room is reserved.',
                       'होटल की वेबसाइट से बुक करें या कॉलबैक के लिए शून्य दबाएँ। कमरा बुक नहीं हुआ है।')
        link='/hotel-demo' if DEMO else info()['link']
        if not link:
            return say('The hotel has no booking link configured. Say “ask staff” for help.',
                       'बुकिंग लिंक उपलब्ध नहीं है। मदद के लिए स्टाफ बोलें।')
        view.update(link=link,speech=say('Your booking link is in the chat.','बुकिंग लिंक चैट में है।'))
        d.clear()
        return say('Open demo booking link' if DEMO else 'Book with the hotel',
                   'डेमो बुकिंग लिंक खोलें' if DEMO else 'होटल में बुक करें')
    m=dialogue.normalize(m,d.get('step'))
    number=d.pop('unclear',None)
    if number and re.fullmatch(r'guests?|people|persons?|nights?',m):m=str(number)+' '+m
    intent=re.search(r'\b(?:book|booking|reserve|reservation|rooms?|stay|availability|available|accommodation)\b|बुकिंग|आरक्षण',m)
    facts=dialogue.facts(app.HOTEL,m,hi)
    unknown=dialogue.unsupported(m)
    if unknown and not phone:d['request']=msg[:300]
    unsure=say('I don’t have that policy. Press zero for a staff callback.' if phone else 'I don’t have that policy. Say “ask staff” to check with reception.',
               'इसकी जानकारी नहीं है। कॉलबैक के लिए शून्य दबाएँ।' if phone else 'इसकी जानकारी नहीं है। पुष्टि के लिए स्टाफ से पूछें।')
    def combined(text):
        return '\n'.join(facts+([unsure] if unknown else [])+[text]).strip()
    def present(title,rows,question,spoken):
        policy=app.HOTEL['checkin']
        amenities=app.HOTEL['facilities']
        if hi and policy=='Check-in is at 2 PM and checkout is at 11 AM.':
            policy='चेक इन दोपहर 2 बजे और चेक आउट सुबह 11 बजे।'
        if hi and amenities=='Complimentary Wi-Fi, parking, swimming pool and breakfast are included.':
            amenities='वाई फाई, पार्किंग, स्विमिंग पूल और नाश्ता शामिल हैं।'
        if facts or unknown:spoken=combined(spoken)
        if unknown:question=unsure+' '+question
        d['offered']=1
        view.update(title=title,rows=rows,policy=policy,amenities=amenities,question=question,speech=spoken)
        return '\n'.join([title,*(' · '.join(row) for row in rows),policy,amenities,question])
    def overview(prompt):
        title=say('Room rates per night','प्रति रात किराया')
        rows=[]
        if DEMO:
            for room,r in app.HOTEL['rooms'].items():
                if d.get('item') and room!=d['item']:continue
                rows.append([room,say(f"Up to {r['capacity']} guests",f"{r['capacity']} मेहमान तक"),f"₹{r['price']:,}"])
        if not rows:title=say('Hotel information · Rates depend on your stay','होटल की जानकारी · किराया तारीख पर निर्भर है')
        options=' · '.join(row[0]+' '+row[-1] for row in rows)
        return present(title,rows,prompt+' '+offer,(title+'. '+options+'. ' if options else '')+prompt+' '+offer)
    offer=say('Would you like the booking link?', 'क्या आप बुकिंग लिंक चाहेंगे?')
    if phone:offer=say('To book, press zero to request a callback.','बुकिंग के लिए कॉलबैक माँगने के लिए शून्य दबाएँ।')
    explicit={}
    app.stay_details(m,explicit)
    issue=dialogue.adjust(m,d,explicit)
    if issue:
        if issue=='ambiguous':d['unclear']=int(m.split()[-1])
        return {'date':say('What arrival date should I use?', 'आने की तारीख बताइए।'),
                'nights':say('How many nights in total?', 'कुल कितनी रातें?'),
                'guests':say('How many guests in total?', 'कुल कितने मेहमान?'),
                'ambiguous':say('Do you mean nights or guests?', 'आप रातों की संख्या बता रहे हैं या मेहमानों की?')}[issue]
    budget=re.search(r'budget|under|upto|up to|cheapest|lowest|less than|maximum|per night|any price|हजार|तक|rupees|₹',m)
    retry=re.search(r'\b(?:try again|retry|same dates|recommend|other options|same as before)\b',m)
    if (facts or unknown) and not (rates or budget or explicit or (intent and not unknown and re.search(r'book|reserv|stay|available',m))):
        return combined('')
    if rates or re.search(r'\b(?:other rooms|other options|all rooms|alternatives)\b',m):
        # Keep the budget and stay details when comparing alternatives.
        for key in ('item','compare'):d.pop(key,None)
        if not explicit.get('item'):d['compare']=1
    if explicit.get('item'):d.pop('compare',None)
    if m.isdigit() and d.get('step') in ('nights','guests'):
        d[d['step']]=int(m)
    else:
        parsed=explicit
        # Only use the optional local model for details the rules missed.
        if not parsed and not rates and not budget and not retry and not facts and not re.fullmatch(
                r'(?:i (?:want|need|wanna|would like) (?:to )?)?(?:book |reserve )?(?:a )?rooms?',m):
            parsed=app.interpret(msg,d,{})
        if not (parsed or rates or intent or budget or retry):
            if '?' in msg or re.search(r'^(what|where|when|can|do|is|are|how|does|क्या) ',m):
                if not phone:d['request']=msg[:300]
                return unsure
            if d.get('step') not in ('start','nights','guests'):
                return say('Could you rephrase that? I can check rooms, amenities or check-in times.', 'फिर से बताइए। मैं कमरे, सुविधाएँ और चेक इन का समय बता सकता हूँ।')
        d.update(parsed)
    app.cv.limits(m,d)
    if not d.get('start') or date.fromisoformat(d['start'])<date.today():
        d['step']='start'
        prompt=say('Share your arrival date to check availability.', 'उपलब्धता के लिए आने की तारीख बताइए।')
        return overview(prompt) if intent or rates or explicit.get('item') else combined(prompt)
    if not 1<=int(d.get('nights',0))<=365:
        d['step']='nights'
        prompt=say('How many nights would you like to stay?','आप कितनी रात रुकेंगे?')
        return overview(prompt) if intent or rates else combined(prompt)
    if not 1<=int(d.get('guests',0))<=100:
        d['step']='guests'
        prompt=say('How many guests will be staying?','कितने मेहमान रुकेंगे?')
        return overview(prompt) if intent or rates else combined(prompt)
    start,n,g=d['start'],int(d['nights']),int(d['guests'])
    rooms=availability(start,n,g)
    d['step']='retry'
    if rooms is None:
        return combined(say('I couldn’t verify hotel availability. Say retry or ask staff.','होटल से उपलब्धता की पुष्टि नहीं हुई। फिर कोशिश करें या स्टाफ से पूछें।'))
    if d.get('limit'):
        cap=(int(d['limit'])-int(d.get('strict',0)))*(1 if d.get('scope')=='total' else n)
        rooms=[r for r in rooms if r[0]<=cap]
    if not rooms:
        return combined(say('No rooms match those details. Try another date or ask staff.','इन विवरणों के लिए कोई कमरा उपलब्ध नहीं है। दूसरी तारीख बताइए।'))
    end=date.fromisoformat(start)+timedelta(days=n)
    dates=f"{start} → {end}"
    subtitle=say(f"{n} night{'s' if n!=1 else ''} · {g} guest{'s' if g!=1 else ''}",f"{n} रात · {g} मेहमान")
    alt=False
    if (d.get('compare') and not re.search('cheapest|lowest|recommend',m)) or (not d.get('item') and len(rooms)>1 and not re.search('cheapest|lowest|recommend',m)):
        d['step']='options'
        title=say('Available rooms · Stay totals','उपलब्ध कमरे · कुल किराया')
        selected=rooms
    else:
        total,item=next((r for r in rooms if r[1].casefold()==str(d.get('item','')).casefold()),rooms[0])
        alt=d.get('item') and d['item']!=item
        d.update(step='handoff',item=item)
        title=(say('Alternative · ','दूसरा विकल्प · ') if alt else '')+say(item+' is available',item+' उपलब्ध है')
        selected=[(total,item)]
    rows=[[item,say('Stay total','कुल किराया'),f'₹{amount:,}'] for amount,item in selected]
    question=say('The hotel confirms your booking. ','बुकिंग की पुष्टि होटल करेगा। ')+offer
    # Keep exact dates on screen and read a shorter natural quote aloud.
    names={'Suite':'सुइट','Deluxe':'डीलक्स','Standard':'स्टैंडर्ड'} if hi else {}
    spoken=', '.join(names.get(room,room)+' '+price for room,_,price in rows)
    duration=say(f"{g} guest{'s' if g!=1 else ''} staying {n} night{'s' if n!=1 else ''}",f"{g} मेहमानों के लिए {n} रात का कुल किराया")
    intro=say('For '+duration+', the total is ' if len(rows)==1 else 'Here are the totals for '+duration+'. ',duration+'। ')
    if len(rows)==1 and alt:intro=say('Here is an alternative. ','दूसरा विकल्प। ')+intro
    return present(title+'\n'+dates+' · '+subtitle,rows,question,intro+spoken+'. '+offer)


def start_demo(app):
    """An actual loopback HTTP round trip with simulated hotel inventory."""
    global URL,DEMO
    class MockHotel(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path!='/availability':return self.send_error(404)
            try:
                size=int(self.headers.get('Content-Length',0))
                if not 0<size<1024:raise ValueError()
                d=json.loads(self.rfile.read(size))
                rows=[]
                with app.database() as c:
                    c.execute('BEGIN')
                    for item,r in app.HOTEL['rooms'].items():
                        q=app.check(c,dict(kind='room',item=item,start=d['arrival'],end=d['departure']))
                        rows.append(dict(item=item,capacity=r['capacity'],available=q['available'],total=q['total']))
                body=json.dumps(dict(currency='INR',rooms=rows)).encode()
            except (KeyError,ValueError,TypeError):return self.send_error(400)
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),MockHotel)
    URL=f'http://127.0.0.1:{server.server_port}/availability'
    DEMO=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server
