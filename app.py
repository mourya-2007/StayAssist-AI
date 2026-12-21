"""StayAssist local, single-operator hotel prototype. Python 3.10+."""
import conversation as cv
import playback, concierge, time
import services, dining, stays, connector
import phone, voice, management as mg
import json, os, re, sqlite3, sys, webbrowser
from pathlib import Path
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'hotel.db'
HOTEL = json.loads((ROOT / 'hotel.json').read_text(encoding='utf8'))
MODEL = os.getenv('OLLAMA_MODEL', 'qwen2.5:3b')

@contextmanager
def database():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()

def init():
    with database() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS bookings(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
          item TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
          status TEXT DEFAULT 'confirmed');
        CREATE INDEX IF NOT EXISTS inventory ON bookings(kind,item,status,start,end);
        CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, guest TEXT, reply TEXT,
          created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, done INTEGER DEFAULT 0);
        """)
        columns={r[1] for r in c.execute('PRAGMA table_info(bookings)')}
        for key,val in [('revision',0),('guests',1)]:
            if key not in columns:
                c.execute(f'ALTER TABLE bookings ADD COLUMN {key} INTEGER DEFAULT {val}')
        mg.migrate(c,HOTEL)
        dining.migrate(c)
        stays.migrate(c,HOTEL)
        concierge.migrate(c)
        # Keep existing 4.7 guest contacts accessible to signed-in staff.
        c.execute('CREATE TABLE IF NOT EXISTS direct(booking INTEGER PRIMARY KEY,email TEXT,phone TEXT,digest TEXT UNIQUE)')

class Conflict(ValueError):
    pass

def queue(c):
    return [dict(r) for r in c.execute("SELECT * FROM requests ORDER BY done,CASE priority WHEN 'Emergency' THEN 0 WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,id DESC")]

def state():
    with database() as c:
        c.execute('BEGIN')
        return dict(phoneEnabled=phone.enabled,integration=connector.info(),wishes=dict(c.execute("SELECT booking,note FROM wishes")),**stays.state(c),**mg.extra(c),**dining.state(c),hotel=HOTEL,requests=queue(c),bookings=[dict(r) for r in c.execute('SELECT b.*,d.email,d.phone FROM bookings b LEFT JOIN direct d ON b.id=d.booking ORDER BY b.id DESC')],
                    chats=[dict(r) for r in c.execute('SELECT * FROM chats ORDER BY id DESC LIMIT 50')])

def check(c,d,exclude=0):
    kind,item=d.get('kind'),d.get('item')
    if kind=='room' and isinstance(item,str) and item in HOTEL['rooms']:
        a,b=[date.fromisoformat(d[key]) for key in ('start','end')]
        if a<date.today() or b<=a:
            raise ValueError('Choose today or later and a later departure.')
        cap=HOTEL['rooms'][item]['count']
        total=(b-a).days*HOTEL['rooms'][item]['price']
    elif kind=='service' and item in HOTEL['services']:
        a,b=[datetime.fromisoformat(d[key]) for key in ('start','end')]
        if a.tzinfo or b.tzinfo or a<datetime.now() or b<=a:
            raise ValueError('Choose future local times with the end after the start.')
        cap,total=1,None
    else:
        raise ValueError('Choose a listed room or service.')
    start,end=a.isoformat(),b.isoformat()
    # Sweep concurrent stays, releasing rooms before arrivals on the same date.
    changes={}
    for row in c.execute("""SELECT start,end FROM bookings WHERE kind=? AND item=?
        AND status='confirmed' AND start<? AND end>? AND id!=?""",(kind,item,end,start,exclude)):
        left,right=max(start,row['start']),min(end,row['end'])
        changes[left]=changes.get(left,0)+1
        changes[right]=changes.get(right,0)-1
    peak=used=0
    for point in sorted(changes):
        used+=changes[point]
        peak=max(peak,used)
    return dict(kind=kind,item=item,start=start,end=end,available=cap-peak,total=total)

def book(d,number=0):
    name=d.get('name')
    if not isinstance(name,str) or not 0<len(name.strip())<=120:
        raise ValueError('Enter a guest name.')
    name=' '.join(name.split())
    with database() as c:
        c.execute('BEGIN IMMEDIATE')
        if number:
            problem=dining.guard(c,number)
            if problem:raise Conflict(problem)
            current=active(c,number)
            if current['unit']:raise Conflict('Checked-in stay. Use Admin → Stays for checkout.')
            if current['revision']!=d.get('revision') or current['kind']!='room' or d.get('kind')!='room':
                raise Conflict('Booking changed. Refresh and try again.')
        q=check(c,d,number)
        rate=HOTEL['rooms'][q['item']]['price'] if q['kind']=='room' else None
        if rate and d.get('quotedRate',rate)!=rate:
            raise Conflict('Rate changed. Refresh and check the new total.')
        guests=int(d.get('guests',1))
        if q['kind']=='room' and not 1<=guests<=HOTEL['rooms'][q['item']]['capacity']:
            raise ValueError('Check room occupancy.')
        vals=[q[k] for k in ('kind','item','start','end')]
        rows=c.execute("""SELECT name FROM bookings WHERE kind=? AND item=? AND start=? AND end=?
            AND status='confirmed' AND id!=?""",vals+[number])
        if any(r[0].casefold()==name.casefold() for r in rows):
            raise Conflict('This guest already has that exact booking.')
        if q['available']<1:
            raise Conflict('No availability for that interval. Try another date or category.')
        if d.get('remember') is True and d.get('wishes'):
            wishes=mg.text(d['wishes'],500)
            profile=c.execute('SELECT notes FROM profiles WHERE guest=?',(name,)).fetchone()
            lines=(profile[0] or '').splitlines() if profile else []
            notes='\n'.join([v for v in lines if not v.startswith('Room requests: ')]+['Room requests: '+wishes])
            if len(notes)>1000:raise ValueError('Profile notes too long.')
            c.execute('INSERT INTO profiles(guest,notes) VALUES(?,?) ON CONFLICT(guest) DO UPDATE SET notes=excluded.notes',(name,notes))
        if number:
            if any(current[k]!=q[k] for k in ('start','end','item')):
                c.execute("UPDATE bookings SET planned='' WHERE id=?",(number,))
            c.execute('UPDATE bookings SET name=?,kind=?,item=?,start=?,end=?,guests=?,rate=?,revision=revision+1 WHERE id=?',[name]+vals+[guests,rate,number])
            return dict(id=number,message='Booking updated',total=q['total'])
        row=c.execute('INSERT INTO bookings(name,kind,item,start,end,guests,rate) VALUES(?,?,?,?,?,?,?)',[name]+vals+[guests,rate])
        return dict(id=row.lastrowid,message='Booking confirmed',total=q['total'])

def cancel(number,revision=None):
    with database() as c:
        c.execute('BEGIN IMMEDIATE')
        if active(c,number)['unit']:raise Conflict('Check out this guest in Admin → Stays.')
        problem=dining.guard(c,number,True)
        if problem:raise Conflict(problem)
        if revision is not None and active(c,number)['revision']!=revision:
            raise Conflict('Booking changed. Review it again.')
        if not c.execute("UPDATE bookings SET status='cancelled',planned='' WHERE id=? AND status='confirmed'",(number,)).rowcount:
            raise Conflict('No active booking with this ID.')
        return dict(message='Cancelled')

def answer(msg,history):
    m=msg.lower()
    if re.search(r'check[ -]?(in|out)',m):
        return HOTEL['checkin'],'Hotel policy'
    if re.search(r'breakfast|facilit|parking|wi-?fi|pool',m):
        return HOTEL['facilities'],'Hotel policy'
    if re.search(r'price|\brates?\b|cost',m):
        return ', '.join(f"{k} ₹{v['price']:,}" for k,v in HOTEL['rooms'].items())+' per night.','Hotel rates'
    prompt=('You are the hotel concierge. Reply briefly using only these facts. Refer unknowns to staff. '
            'Never claim availability or confirm actions. Use the reservation form for transactions. '+json.dumps(HOTEL))
    prompt+=' Reception style: '+HOTEL.get('instructions','')
    messages=[dict(role='system',content=prompt)]
    for h in history[-8:]:
        if isinstance(h,dict) and h.get('role') in ('assistant','user'):
            messages.append(dict(role=h['role'],content=str(h.get('content',''))[:1000]))
    messages.append(dict(role='user',content=msg))
    try:
        payload=json.dumps(dict(model=MODEL,messages=messages,stream=False)).encode()
        req=Request('http://127.0.0.1:11434/api/chat',data=payload,headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=40) as response:
            reply=json.load(response)['message']['content'].strip()
            if reply:
                return reply,'Ollama · '+MODEL
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        pass
    return 'I can help with rates, check-in and facilities. Try “Book a Deluxe room tomorrow for 2 nights”.','FAQ · Ollama unavailable'

def active(c,number):
    row=c.execute("SELECT * FROM bookings WHERE id=? AND status='confirmed'",(number,)).fetchone()
    if not row:
        raise Conflict('No active booking with this number.')
    return row

def ticket(msg,history):
    lines=[('Guest: ' if h.get('role')=='user' else 'Desk: ')+str(h.get('content',''))[:500]
           for h in history[-4:] if isinstance(h,dict)]
    with database() as c:
        n=c.execute('INSERT INTO requests(body) VALUES(?)',('\n'.join(lines+[msg]),)).lastrowid
    return f'Request #{n} is in the local staff queue under History. Staff will need to review it there.'

def stay_details(m,d):
    today=date.today()
    words='zero one two three four five six seven eight nine ten eleven twelve'.split()
    for i,w in enumerate(words):
        m=re.sub(r'\b'+w+r'\b',str(i),m)
    for room in HOTEL['rooms']:
        if re.search(r'\b'+re.escape(room.lower())+r'\b',m):
            d['item']=room
    dates=re.findall(r'\b\d{4}-\d\d?-\d\d?\b',m)
    if dates:
        try:
            a=date.fromisoformat(dates[0])
            d['start']=str(a)
            if len(dates)>1:
                d['nights']=str((date.fromisoformat(dates[1])-a).days)
        except ValueError:
            d.pop('start',None)
    elif 'tomorrow' in m:
        d['start']=str(today+timedelta(days=2 if 'day after tomorrow' in m else 1))
    elif 'today' in m or 'tonight' in m:
        d['start']=str(today)
    else:
        for i,w in enumerate('monday tuesday wednesday thursday friday saturday sunday'.split()):
            if w in m:
                d['start']=str(today+timedelta(days=(i-today.weekday())%7 or 7))
    n=re.search(r'\b(\d+)\s*[- ]?nights?\b',m)
    if n:d['nights']=n[1]
    elif d.get('step')=='nights' and m.isdigit():d['nights']=m
    people=re.search(r'\b(\d+)\s*(?:people|guests?|persons?|adults?)\b',m)
    if not people:
        people=re.search(r'\b(\d+) of us\b',m) or re.search(r'\b(?:family|party|group) of (\d+)\b',m)
    if people:d['guests']=int(people[1])
    if d.get('start','')<str(today):d.pop('start',None)
    if not 1<=int(d.get('nights',0))<=365:d.pop('nights',None)

def quote(d):
    if 'start' not in d:
        d['step']='start'
        return 'आप किस दिन आना चाहेंगे?' if d.get('hi') else 'What day would you like to check in?'
    start=date.fromisoformat(d['start'])
    nights=int(d.get('nights',1))
    end=start+timedelta(days=nights)
    options={}
    with database() as c:
        for item,room in HOTEL['rooms'].items():
            if not 1<=d.get('guests',1)<=room['capacity']:continue
            q=check(c,dict(kind='room',item=item,start=str(start),end=str(end)),d.get('id',0))
            if q['available']>0:
                options[item]=f"{item} · {q['available']} available · ₹{q['total']:,}"
    if options and d.get('limit'):
        cap=int(d['limit'])
        factor=nights if d.get('scope')=='total' else 1
        prices={k:HOTEL['rooms'][k]['price']*factor for k in options}
        options={k:v for k,v in options.items() if prices[k]<=cap-int(d.get('strict',0))}
        if not options:
            d.update(step='budget')
            d.pop('offer',None)
            minimum=min(prices.values())
            if d.get('hi'):return f"इस बजट में कमरा उपलब्ध नहीं है। सबसे कम कीमत ₹{minimum:,} है। क्या आप बजट बदलना चाहेंगे?"
            return f"No available room fits that budget. The lowest price is ₹{minimum:,} "+('for the stay' if factor>1 else 'per night')+'. Try a higher budget or say remove budget.'
    if not options:
        d.pop('offer',None)
        d['step']='start'
        if d.get('hi'):return 'इन तारीखों पर आपके समूह के लिए कोई कमरा उपलब्ध नहीं है। दूसरी तारीख बताइए।'
        return 'No single room fits this party for those dates. Try another date, fewer guests or ask for staff.'
    guests=d.get('guests',1)
    party=f"{guests} guest"+('s' if guests!=1 else '')
    length=f"{nights} night"+('s' if nights!=1 else '')
    dates=f"{start:%d %B %Y} to {end:%d %B %Y}"
    options=dict(sorted(options.items(),key=lambda kv: HOTEL['rooms'][kv[0]]['price']))
    if d.get('cheap'):
        options=dict(list(options.items())[:1])
    if d.get('hi'):
        if d.get('item') not in options:
            d.pop('item',None)
            if len(options)>1:
                d.update(step='item')
                return f"{length.split()[0]} रात के लिए उपलब्ध कमरे हैं "+', '.join(f"{k} ₹{HOTEL['rooms'][k]['price']*nights:,}" for k in options)+ '। आप कौन सा कमरा चाहेंगे?'
            room=next(iter(options))
            if 'nights' in d:
                d.update(step='offer',offer=room)
                return f"{guests} मेहमानों के लिए {room} उपलब्ध है। {nights} रात का कुल किराया ₹{HOTEL['rooms'][room]['price']*nights:,} है। क्या आप इसे बुक करना चाहेंगे?"
            d['item']=room
        item=d['item']
        if 'nights' not in d:
            d.update(step='nights')
            return f"{item} उपलब्ध है। कितनी रात रुकेंगे?"
        rate=HOTEL['rooms'][item]['price']
        summary=f"{item}, {start} से {end} तक, {guests} मेहमान। कुल किराया ₹{rate*nights:,} है। "
        if not d.get('name'):
            d.update(step='name')
            return summary+'किस नाम से बुक करूँ?'
        d.update(step='review',end=str(end),quotedRate=rate)
        return summary+f"{d['name']}, कृपया जानकारी जाँच कर पुष्टि करें।"
    if d.get('item') not in options:
        prefix='That category isn’t available for this stay. ' if d.pop('item',None) else ''
        d['step']='item'
        if len(options)==1:
            room=next(iter(options))
            price=HOTEL['rooms'][room]['price']
            if 'nights' not in d:
                d.update(item=room,step='nights')
                return prefix+f"I recommend the {room} for {party} at ₹{price:,} per night. How many nights would you like?"
            d['step']='offer'
            d['offer']=room
            return prefix+f"I recommend the {room} for {party}. It’s available from {dates} at ₹{price:,} per night. That’s ₹{price*nights:,} for {length}. Would you like to book it?"
        return prefix+f"From {start:%d %B %Y}, for {length}, I can offer "+' or '.join(options.values())+'. Which room would you like?'
    item=d['item']
    if 'nights' not in d:
        d['step']='nights'
        return f"The {item} is available on {start:%d %B %Y}. How many nights would you like?"
    total=HOTEL['rooms'][item]['price']*nights
    if not d.get('name'):
        d['step']='name'
        return f"The {item} is available for {party} from {dates}. The total for {length} is ₹{total:,}. What name should I put on the reservation?"
    d.update(step='review',end=str(end),quotedRate=HOTEL['rooms'][item]['price'])
    return f"Thanks, {d['name']}. Please review your {item} stay for {party} from {dates}. The total is ₹{total:,}. Confirm below or tell me what to change."

def interpret(msg,d,trace):
    """Optional local language layer. Only suggest room fields for human review."""
    if os.getenv('STAYASSIST_AI')!='1' or d.get('step') in ('number','name') or d.get('action')=='cancel':
        return {}
    rules=('Extract only explicit hotel stay requests. Return JSON {} for a question about policies, '
           'a cancellation, a negative or unrelated message. Otherwise return only fields explicitly '
           'given in the latest message: item (one of '+', '.join(HOTEL['rooms'])+'), '
           'start (YYYY-MM-DD), nights (integer), guests (integer). Do not infer defaults. '
           'Today is '+str(date.today())+'. Current step: '+str(d.get('step','new')))
    if connector.URL:
        known={k:d[k] for k in ('start','nights','guests','item') if k in d}
        rules+=(' Interpret English, Hindi or Hinglish. These prior details are context only. '
                'Return only changes the caller requests. For an unqualified number, use the current '
                'step only when asking for nights or guests. Never supply prices, links or permissions. '
                'If uncertain return {}. Prior stay fields '+json.dumps(known,ensure_ascii=False))
    body=dict(model=MODEL,stream=False,format='json',options={'temperature':0},
              messages=[dict(role='system',content=rules),dict(role='user',content=msg)])
    try:
        req=Request('http://127.0.0.1:11434/api/chat',data=json.dumps(body).encode(),
                    headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=20) as r:
            fields=json.loads(json.load(r)['message']['content'])
        trace['mode']='Ollama responded · Local rules'
        if not isinstance(fields,dict):return {}
        clean={}
        if isinstance(fields.get('item'),str) and fields['item'] in HOTEL['rooms']:
            clean['item']=fields['item']
        for key,limit in [('nights',365),('guests',100)]:
            if type(fields.get(key)) is int and 1<=fields[key]<=limit:
                clean[key]=fields[key] if key=='guests' else str(fields[key])
        if fields.get('start'):
            start=date.fromisoformat(fields['start'])
            if date.today()<=start<=date.today()+timedelta(days=3650):
                clean['start']=str(start)
        if clean:trace['mode']='Ollama · '+MODEL+' + booking rules'
        return clean
    except (OSError,ValueError,KeyError,TypeError):
        trace['mode']='Local rules · Ollama unavailable or invalid response'
        return {}


def clean_guest(value):
    import unicodedata
    name=' '.join(value.strip(' .,!').split())
    if (not 1<=len(name)<=120 or not any(ch.isalpha() for ch in name)
        or not all(ch.isalpha() or unicodedata.category(ch).startswith('M')
                   or ch in " .'-’" for ch in name)):
        return ''
    return name


def rename_guest(number,data):
    name=clean_guest(data['name']) if isinstance(data.get('name'),str) else ''
    if not name:
        raise ValueError('Enter a guest name.')
    with database() as c:
        c.execute('BEGIN IMMEDIATE')
        row=active(c,number)
        if data.get('revision')!=row['revision']:
            raise Conflict('This booking changed. Start the name correction again.')
        others=c.execute("""SELECT name FROM bookings WHERE kind=? AND item=? AND start=?
            AND end=? AND status='confirmed' AND id!=?""",
            (row['kind'],row['item'],row['start'],row['end'],number))
        if any(r[0].casefold()==name.casefold() for r in others):
            raise Conflict('That guest already has an identical booking.')
        c.execute('UPDATE bookings SET name=?,revision=revision+1 WHERE id=?',(name,number))
    return dict(message='Guest name updated to '+name,id=number)


def name_request(msg,d):
    """Collect a correction independently of availability and model inference."""
    text=msg.strip(' .!,?')
    asked=re.search(r'\b(?:change|correct|edit|update|fix|replace|modify)\b.*\bname\b|\brename\b',text,re.I)
    stated=re.match(r"^(?:actually[, ]+|no[, ]+)?(?:my (?:correct )?name is|the name is|it should be|i am|i'm|i’m)\s+",text,re.I)
    waiting=d.get('step') in ('rename_number','rename_name')
    if not (asked or waiting or (stated and d.get('step') in ('name','review','edit'))):
        return None
    if d.get('action')=='cancel':
        return 'Discard the cancellation first. Then ask to change the guest name.'
    if re.search(r"\b(?:don’t|don't|do not|never)\b",text,re.I):
        return 'No change made. Say reset to clear the pending request.'
    digits='zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
    numbers={n:str(i) for i,n in enumerate(digits)}
    for tens,word in enumerate('twenty thirty forty fifty sixty seventy eighty ninety'.split(),2):
        numbers[word]=str(tens*10)
        for i in range(1,10):numbers[word+' '+digits[i]]=str(tens*10+i)
    pattern=r'(?:\d{1,15}|'+ '|'.join(sorted(numbers,key=len,reverse=True))+r')\b'
    ref=re.search(r'(?:(?:\b(?:booking|reservation|appointment|number|id)\s*(?:number\s*)?#?\s*)|#\s*)('+pattern+')',text.lower().replace('-',' '))
    if not ref and d.get('step')=='rename_number':
        ref=re.fullmatch('('+pattern+')',text.lower().replace('-',' '))
    candidate=''
    if asked:
        tail=re.search(r'\b(?:to|as)\s+(.+)$',text[asked.end():],re.I)
        if tail:
            candidate=re.split(r'\s+(?:for|on|in)\s+(?:my |the )?(?:booking|reservation|appointment)\b',tail[1],flags=re.I)[0]
    elif stated:
        candidate=text[stated.end():]
    elif d.get('step')=='rename_name' and not ref:
        candidate=text
    candidate=re.sub(r'[, ]+please$','',candidate,flags=re.I)
    name=clean_guest(candidate)
    if name.lower() in ('yes','yes please','confirm','okay','ok','save','save changes','thanks','please','sure','no thanks','go ahead','tomorrow','change it'):
        name=''
    if ref or (not d or d.get('step') in ('number','rename_number')):
        proposed=name or d.get('proposed','')
        if not ref:
            d.clear()
            d.update(step='rename_number',action='rename',proposed=proposed)
            return 'Which booking should I update? Say the number shown in Reservations or Appointments.'
        number=int(numbers.get(ref[1],ref[1]))
        with database() as c:
            row=dict(active(c,number))
        d.clear()
        d.update({k:v for k,v in row.items() if v is not None},action='rename',original=row['name'])
        name=proposed
    elif d.get('action')=='edit' and d.get('step')=='edit':
        d.update(action='rename',original=d['name'])
    if not name:
        d['step']='rename_name'
        return 'What full name should I use'+(f" for booking #{d['id']}" if d.get('id') else '')+'?'
    d['name']=name
    if d.get('action')=='rename':
        d['step']='review'
        return (f"Change the guest on booking #{d['id']} from {d['original']} to {name}? "
                "Check the spelling, then select Save name. Everything else stays the same.")
    return quote(d)


def respond_chat(msg,d,history,trace=None):
    if trace is None:trace={}
    m=msg.lower().strip(' .!?')
    # Dictation often writes small reference numbers in words.
    if d.get('step')=='number' or re.search(r'\b(cancel|modify|edit|reschedule|move|change)\b',m):
        for i,word in enumerate('zero one two three four five six seven eight nine ten eleven twelve'.split()):
            m=re.sub(r'(?<!\w)'+word+r'(?=$|[.,])',str(i),m)
        m=re.sub(r'(booking|reservation) number (\d+)',r'\1 #\2',m)
    if m in ('reset','stop','never mind','start over','no','cancel','discard'):
        d.clear()
        return 'Draft cleared. Existing bookings are unchanged.'
    correction=name_request(msg,d)
    if correction is not None:return correction
    if d.get('action')=='rename':
        return 'Check the new guest name and select Save name or Discard. To correct it, say change my name to followed by the full name.'
    if re.search(r'\b(human|manager|staff|complaint|broken|emergency|refund|late check[ -]?out|early check[ -]?in|not working|keeps dropping)\b',m):
        return ticket(msg,history)
    if re.search(r'\b(spa|appointment|airport|restaurant)\b',m) and 'cancel' not in m:
        return 'Use Service appointment in the booking form to select your service and exact times.'
    command=re.search(r'\b(cancel|modify|edit|reschedule|move|change)\b',m)
    ref=re.search(r'(?:#|booking |reservation |id )\s*(\d+)\b',m)
    if command and (ref or not d or command[1]=='cancel' or 'my booking' in m):
        d.clear()
        d.update(action='cancel' if command[1]=='cancel' else 'edit',step='number')
    if d.get('step')=='number':
        number=ref[1] if ref else m.lstrip('#')
        if not number.isdigit():return 'What is the booking number shown in Reservations?'
        with database() as c:
            row=dict(active(c,int(number)))
        d.update(row)
        if d['action']=='cancel':
            d['step']='review'
            return f"Cancel #{number} for {row['name']} · {row['item']} · {row['start']} to {row['end']}? Confirm below to release it."
        if row['kind']!='room':
            d.clear()
            return 'Only stays can be edited here. Manage services under Appointments.'
        d['nights']=str((date.fromisoformat(row['end'])-date.fromisoformat(row['start'])).days)
        d['step']='edit'
        stay_details(m,d)
        if all(d.get(k)==row[k] for k in ('start','item','guests')) and d.get('nights')==str((date.fromisoformat(row['end'])-date.fromisoformat(row['start'])).days):
            return f"#{number} · {row['item']} · {row['start']} to {row['end']}. Send the new arrival, room type or length of stay."
        return quote(d)
    extras=[]
    if re.search(r'breakfast|facilit|parking|wi-?fi|pool|amenities',m):extras.append(HOTEL['facilities'])
    if re.search(r'check[ -]?(in|out)',m):extras.append(HOTEL['checkin'])
    if extras:
        if not re.search(r'tomorrow|today|tonight|\d{4}-|book |nights|deluxe|suite|standard|budget|under|cheapest',m):
            return ' '.join(extras)
        trace['extras']=' '.join(extras)


    if re.search(r'price|\brates?\b|cost|how much',m) and not re.search(r'budget|cheapest|under|tomorrow|today|(?:\d+|one|two|three|four|five) nights?|\d{4}-',m):
        if d.get('item') and d.get('nights') and 'how much' in m:
            return quote(d)
        return ' · '.join(f"{k} ₹{v['price']:,}" for k,v in HOTEL['rooms'].items())+' per night.'
    if d.get('action')=='cancel':return 'Use Confirm cancellation below or type reset.'
    if d.get('step')=='offer' and m in ('yes','yes please','please','sure','ok','okay','book it','yes book it'):
        d['item']=d.pop('offer')
        return quote(d)
    budget=cv.limits(m,d)
    wish=cv.preferences(m,d)
    if wish:trace['wish']=True
    if re.search(r'\b(?:make (?:it|that)|actually|instead|change|switch|extend|shorten|add|another|reduce)\b',m) and d:
        for i,w in enumerate('zero one two three four five six seven eight nine ten eleven twelve'.split()):
            m=re.sub(r'\b'+w+r'\b',str(i),m)
        delta=re.search(r'(extend|add|another|reduce|shorten)(?: it| my stay)?(?: by)? (\d+) (?:more )?nights?',m)
        if delta and d.get('nights'):
            value=int(d['nights'])+(-1 if delta[1] in ('reduce','shorten') else 1)*int(delta[2])
            if not 1<=value<=365:return 'Please choose a stay of 1 to 365 nights.'
            m=m[:delta.start()]+str(value)+' nights'+m[delta.end():]
        if not re.search(r'room|deluxe|suite|standard|guest|people|night|today|tomorrow|\d{4}-|budget|under|[₹]',m):
            if re.search(r'make (?:it|that) \d+$',m):m+=' nights'
    if re.search(r'\b(deluxe|standard|suite)\b',m) and not re.search('cheapest|lowest',m):d.pop('cheap',None)
    if d.get('step')=='budget' and m.isdigit():
        d['limit']=int(m)
        budget=True
    suggested=interpret(msg,d,trace)
    if not d and not suggested and not re.search(r'\b(book|reserve|reservations?|booking|availability|available|stay|nights?|rooms?|tomorrow|tonight|deluxe|suite|standard|vacancy|vacancies)\b',m):
        return None
    if re.search(r'\b(multiple|two|three|[2-9]|[1-9]\d+) rooms\b',m):
        d.clear()
        return 'Group bookings need staff review. '+ticket(msg,history)
    before=d.copy()
    d.update(suggested)
    stay_details(m,d)
    if d.get('step')=='offer' and d.get('offer') and re.match(r'^yes\b',m) and not d.get('item'):
        d['item']=d.pop('offer')
    if suggested or budget or wish:
        return quote(d)
    if before and d==before and '?' in msg and not re.search(r'availab|book|room|night|stay|total',m):
        return None
    name=re.sub(r"^(my name is|i am|i’m|i'm|under the name|for)\s+","",msg,flags=re.I).strip(' .')
    if d==before and (before.get('step')=='name' or name!=msg.strip(' .')) and m not in ('yes','confirm','ok','thanks','thank you','no thanks','okay','sure','book it','continue','confirm booking','go ahead','hello','hi') and '?' not in msg and clean_guest(name):
        d['name']=name
    return quote(d)

def chat(data,cookie=None):
    msg=str(data.get('message','')).strip()[:2000]
    if not msg:raise ValueError('Enter a message.')
    d=data.get('draft') or {}
    if not isinstance(d,dict):raise ValueError('Invalid draft.')
    d=d.copy()
    if any(not isinstance(v,(int,str)) for v in d.values()):
        raise ValueError('Invalid draft.')
    history=data.get('history') or []
    if not isinstance(history,list):history=[]
    offered=d.pop('offered',0)
    context=data.get('service') or {}
    if not isinstance(context,dict):raise ValueError('Invalid service context.')
    context={k:v for k,v in context.items() if k in ('pending','room','follow','last','confirm','version') and isinstance(v,(str,int))}
    if cookie and (data.get('desk') or data.get('diningEnabled')):
        with database() as c:
            c.execute('BEGIN IMMEDIATE')
            if re.search(services.URGENT,msg.lower()):
                row=c.execute('''SELECT b.unit FROM desk d JOIN bookings b ON b.id=d.booking
                    WHERE d.owner=? AND d.token=? AND d.expires>? AND b.status='confirmed'
                    AND d.revision=b.revision''',(concierge.owner(cookie),data.get('desk'),time.time())).fetchone()
                if row:
                    context={'room':row[0]}
                    c.execute("UPDATE desk SET proposal='' WHERE owner=?",(concierge.owner(cookie),))
            else:
                response=concierge.handle(c,cookie,data,msg)
                if response:return response
    if data.get('diningEnabled') and not re.search(services.URGENT,msg.lower()):
        with database() as c:
            order=dining.intent(c,msg)
            if order:
                c.execute('INSERT INTO chats(guest,reply) VALUES(?,?)',(msg,order['reply']))
                return dict(**order,mode='Room dining · Review required',draft=d,service=context)
    response=services.handle(database,msg,context)
    if response:
        with database() as c:c.execute('INSERT INTO chats(guest,reply) VALUES(?,?)',(msg,response))
        return dict(reply=response,mode='Guest services · Local queue',draft=d,service=context,urgent=response.startswith(services.GUIDE))
    trace={}
    normalized=cv.norm(msg)
    if msg.endswith('?') and not normalized.endswith('?'):normalized+='?'
    language=data.get('language')
    if language in ('en-US','en-IN'):d.pop('hi',None)
    hindi=language=='hi-IN' if language in playback.LOCALES else bool(re.search(r'[\u0900-\u097f]',msg)) or d.get('hi')
    if hindi and (d or re.search('room|tomorrow|today|nights|suite|standard|deluxe|budget',normalized,re.I)):d['hi']=1
    view={}
    if connector.URL:
        if offered:d['offered']=1
        reply=connector.converse(sys.modules[__name__],normalized,d,hindi,view)
        trace['mode']=connector.info()['source']+' · Enquiries only'
    else:
        reply=respond_chat(normalized,d,history,trace)
    if hindi and reply:
        reply=reply.replace('Check-in is at 2 PM and checkout is at 11 AM.', 'चेक इन दोपहर दो बजे और चेक आउट सुबह ग्यारह बजे है।').replace('Complimentary Wi-Fi, parking, swimming pool and breakfast are included.', 'वाई फाई, पार्किंग, स्विमिंग पूल और नाश्ता निःशुल्क हैं।')
        if reply.endswith(' per night.'):
            reply='प्रति रात का किराया है '+reply[:-11]+'।'
    if reply and trace.get('extras'):reply=trace['extras']+' '+reply
    if reply and trace.get('wish') and d.get('wishes'):
        reply+=(' अनुरोध दर्ज है, इसकी गारंटी नहीं है।' if hindi else ' Requested, subject to availability: '+d['wishes']+'.')
    if reply and d.get('limit') and d.get('step')!='budget':
        scope='total' if d['scope']=='total' else 'per night'
        reply+=f" बजट ₹{d['limit']:,} "+('कुल।' if scope=='total' else 'प्रति रात।') if hindi else f" Budget: ₹{d['limit']:,} {scope}."

    mode=trace.get('mode','Local rules')
    if reply is None:
        reply,mode=answer(msg,history)
        if mode.startswith('FAQ') and msg.endswith('?'):
            reply=ticket(msg,history)
    with database() as c:
        c.execute('INSERT INTO chats(guest,reply) VALUES(?,?)',(msg,reply))
    if 'local staff queue' in reply:
        mode='Staff review · Local queue' if connector.URL else 'Staff review · History'
        number=re.search(r'Request #(\d+)',reply)
        if number:context.update(last=int(number[1]))
    return dict(reply=reply,mode=mode,draft=d,service=context,view=view)


class Handler(BaseHTTPRequestHandler):
    def respond(self,data,status=200,mime=None):
        binary=isinstance(data,bytes)
        body=data if binary else json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type',mime or ('text/html' if binary else 'application/json')+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length',str(len(body)))
        if hasattr(self,'session_cookie'):self.send_header('Set-Cookie',self.session_cookie)
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def media(self,filename,mime):
        """Serve the public media and icons, including Safari and Chrome seek requests."""
        path=ROOT/'static'/filename
        if not path.is_file():return self.send_error(404)
        size=path.stat().st_size
        start,end=0,size-1
        value=self.headers.get('Range','') if self.command=='GET' else ''
        partial=False
        if value and value.startswith('bytes=') and ',' not in value:
            parts=re.fullmatch(r'bytes=(\d{0,18})-(\d{0,18})',value)
            if parts and any(parts.groups()):
                partial=True
                if parts[1]:
                    start=int(parts[1])
                    if parts[2]:end=min(end,int(parts[2]))
                else:start=max(0,size-int(parts[2]))
                if start>end:
                    self.send_response(416)
                    self.send_header('Content-Range',f'bytes */{size}')
                    self.send_header('Content-Length','0')
                    self.end_headers()
                    return
        self.send_response(206 if partial else 200)
        self.send_header('Content-Type',mime)
        self.send_header('Accept-Ranges','bytes')
        self.send_header('Cache-Control','public, max-age=3600')
        self.send_header('X-Content-Type-Options','nosniff')
        if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        remaining=end-start+1
        self.send_header('Content-Length',str(remaining))
        self.end_headers()
        if self.command=='HEAD':return
        try:
            with path.open('rb') as source:
                source.seek(start)
                while remaining:
                    chunk=source.read(min(remaining,128*1024))
                    if not chunk:break
                    self.wfile.write(chunk)
                    remaining-=len(chunk)
        except (ConnectionResetError,BrokenPipeError):
            pass

    def handle_api(self):
        port=self.server.server_port
        host=self.headers.get('Host','')
        if host not in (f'127.0.0.1:{port}',f'localhost:{port}') or self.headers.get('Origin','http://'+host)!='http://'+host:
            return self.respond({'error':'Local access only'},403)
        assets={'/favicon.ico':'image/x-icon','/favicon.svg':'image/svg+xml',
                '/promo.mp4':'video/mp4','/promo.jpg':'image/jpeg','/promo.vtt':'text/vtt'}
        if self.command in ('GET','HEAD') and self.path in assets:
            return self.media(self.path[1:],assets[self.path])
        if self.command=='HEAD':return self.send_error(404)
        user=mg.current(self)
        if self.command=='GET':
            if self.path=='/rooms.js':
                return self.respond((ROOT/'static'/'rooms.js').read_bytes(),mime='text/javascript')
            if self.path=='/hotel-demo':
                return self.respond((ROOT/'static'/'hotel-demo.html').read_bytes())
            if self.path=='/demo':
                return self.respond((ROOT/'static'/'demo.html').read_bytes())
            if self.path in ('/','/admin'):
                page='index.html' if self.path=='/' else 'admin.html'
                return self.respond((ROOT/'static'/page).read_bytes())
            if self.path=='/api/session':
                with database() as c:return self.respond(dict(user=user,setup=not mg.configured(c)))
        if not user and not (self.command=='POST' and self.path=='/api/login'):
            return self.respond({'error':'Sign in to continue.'},401)
        if self.command=='GET':
            if self.path=='/api/voices':return self.respond(playback.voices())
            if self.path=='/api/voice': return self.respond({'whisper':bool(voice.config()),'multilingual':voice.multilingual()})
            if self.path=='/api/requests':
                with database() as c:return self.respond(queue(c))
            if self.path=='/api/state': return self.respond(state())
        else:
            size=int(self.headers.get('Content-Length',0))
            if self.path=='/api/transcribe':
                if self.headers.get_content_type()!='application/octet-stream' or not 6400<=size<=voice.LIMIT or size%2:
                    return self.respond({'error':'Expected a short mono PCM clip.'},400)
                try:
                    return self.respond({'text':voice.transcribe(self.rfile.read(size),'hi' if self.headers.get('X-Speech-Language')=='hi-IN' else 'en')})
                except ValueError as e:
                    return self.respond({'error':str(e)},422)
            if self.headers.get_content_type()!='application/json' or not 0<size<=131072:
                return self.respond({'error':'Expected JSON under 128 KB'},400)
            d=json.loads(self.rfile.read(size))
            if not isinstance(d,dict): raise ValueError('Expected an object.')
            if self.path in ('/api/login','/api/logout'):return mg.auth(self,database,d)
            if self.path=='/api/speech':
                try:return self.respond(playback.audio(d),mime='audio/wav')
                except ValueError as e:return self.respond({'error':str(e)},422)
            if connector.URL and not connector.DEMO and self.path.startswith(('/api/book','/api/edit/','/api/rename/','/api/cancel/','/api/availability','/api/stays/')):
                return self.respond({'error':'Reservations are managed by the hotel.'},409)
            if self.path.startswith('/api/stays/'):
                try:
                    with database() as c:result=stays.action(c,HOTEL,self.path.split('/')[-1],d)
                except ValueError as e:return self.respond({'error':str(e)},400)
                return self.respond(result)
            if self.path.startswith('/api/dining/'):
                try:
                    with database() as c:result=dining.action(c,self.path.split('/')[-1],d)
                except (ValueError,AttributeError) as e:return self.respond({'error':str(e) if isinstance(e,ValueError) else 'Invalid dining input.'},400)
                return self.respond(result)
            if self.path.startswith('/api/manage/'):
                try:
                    with mg.lock, database() as c:mg.change(c,HOTEL,self.path.split('/')[-1],d)
                except ValueError as e:return self.respond({'error':str(e)},400)
                return self.respond({'ok':True})
            if self.path=='/api/desk':
                try:
                    with database() as c:result=concierge.link(c,mg.cookie(self),d)
                except ValueError as e:return self.respond({'error':str(e)},400)
                return self.respond(result)
            if self.path=='/api/phone/test':return self.respond(phone.simulate(sys.modules[__name__],d))
            if self.path=='/api/connector/test':
                if connector.URL:connector.availability(str(date.today()),1,1)
                return self.respond(connector.info())
            if self.path=='/api/chat': return self.respond(chat(d,mg.cookie(self)))
            if self.path=='/api/book': return self.respond(book(d))
            if self.path=='/api/availability':
                with database() as c: return self.respond(check(c,d))
            if re.fullmatch('/api/rename/[1-9][0-9]*',self.path):
                return self.respond(rename_guest(int(self.path.split('/')[-1]),d))
            if re.fullmatch('/api/edit/[1-9][0-9]*',self.path):
                return self.respond(book(d,int(self.path.split('/')[-1])))
            if re.fullmatch('/api/resolve/[0-9]+',self.path):
                with database() as c:
                    c.execute("UPDATE requests SET done=1,stage='Resolved',eta='',version=version+1,updated=CURRENT_TIMESTAMP WHERE id=? AND done=0",(int(self.path.split('/')[-1]),))
                return self.respond({'message':'Resolved'})
            if re.fullmatch('/api/cancel/[0-9]+',self.path):
                return self.respond(cancel(int(self.path.split('/')[-1]),d.get('revision')))
        self.respond({'error':'Unknown endpoint'},404)

    def do_GET(self):
        try: self.handle_api()
        except Conflict as e: self.respond({'error':str(e)},409)
        except (ValueError,TypeError,KeyError,OverflowError): self.respond({'error':'Check the name, room and dates or times.'},400)
        except sqlite3.Error: self.respond({'error':'Database unavailable. Check folder permissions.'},503)
    do_HEAD=do_GET
    do_POST=do_GET

if __name__=='__main__':
    init()
    if '--hotel-demo' in sys.argv:
        connector.start_demo(sys.modules[__name__])
    line=None
    if '--phone' in sys.argv:
        try:line=phone.start(sys.modules[__name__])
        except (ValueError,OSError) as e:sys.exit('Phone setup failed: '+str(e))
        print('Phone listener on 127.0.0.1:8765. Forward only this port.')
    print('Reservation source:',connector.info()['source'])
    try: server=ThreadingHTTPServer(('127.0.0.1',8000),Handler)
    except OSError: server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    url=f'http://127.0.0.1:{server.server_port}/'
    with database() as c:
        url+='admin'+('' if mg.configured(c) else '#setup='+mg.setup_key)
    print('StayAssist is running at',url,'\nPress Control+C to stop.',flush=True)
    if '--no-browser' not in sys.argv: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        if line:line.shutdown();line.server_close()
        server.server_close()
