"""Staff-assisted in-house conversations. Only server-held proposals can commit."""
import hashlib
import json
import re
import secrets
import time
from datetime import date
import services
import dining


def migrate(c):
    if 'booking' not in {r[1] for r in c.execute('PRAGMA table_info(requests)')}:
        c.execute('ALTER TABLE requests ADD COLUMN booking INTEGER')
    c.execute("""CREATE TABLE IF NOT EXISTS desk(
        owner TEXT PRIMARY KEY, token TEXT, booking INTEGER, revision INTEGER,
        expires REAL, proposal TEXT DEFAULT '')""")
    c.execute("CREATE TABLE IF NOT EXISTS wishes(booking INTEGER PRIMARY KEY,note TEXT)")
    c.execute('DELETE FROM desk')


def owner(cookie):
    return hashlib.sha256(cookie.encode()).hexdigest()


def link(c, cookie, d):
    c.execute('BEGIN IMMEDIATE')
    who=owner(cookie)
    if d.get('end') is True:
        c.execute('DELETE FROM desk WHERE owner=? AND token=?',(who,d.get('key')))
        return dict(ok=True)
    b=c.execute("""SELECT * FROM bookings WHERE id=? AND status='confirmed'
        AND kind='room' AND unit!=''""",(d.get('id'),)).fetchone()
    if not b or d.get('verified') is not True or d.get('revision')!=b['revision'] or b['unit']!=d.get('unit'):
        raise ValueError('Refresh and verify the checked-in guest first.')
    key=secrets.token_hex(24)
    c.execute('INSERT OR REPLACE INTO desk(owner,token,booking,revision,expires) VALUES(?,?,?,?,?)',
              (who,key,b['id'],b['revision'],time.time()+1800))
    wish=c.execute('SELECT note FROM wishes WHERE booking=?',(b['id'],)).fetchone()
    return dict(key=key,room=b['unit'],name=b['name'],id=b['id'],preference=wish[0] if wish else '')


def normalize(text):
    s=text.lower().translate(str.maketrans('०१२३४५६७८९’','0123456789\'')).strip(' .?!।')
    for pattern,word in [
        ('कमरे|कमरा','room'),('एसी|ए सी|a\\.c\\.','ac'),('नहीं चल रहा|काम नहीं कर रहा|खराब|band hai|kaam nahi kar raha','not working'),
        ('कॉफ़ी|कॉफी|koffee','coffee'),('चाय','chai'),('तौलिये|तौलिया|तौलिए','towels'),
        ('और|\\baur\\b','and'),('भेजिए|भेजो|भेज दें|\\bbhej\\w*\\b|चाहिए','send'),
        ('दो|\\bdo (?=(?:cup|coffee|chai|tea|towel))','two'),('एक|\\bek\\b','one'),('तीन|\\bteen\\b','three'),
        ('कप|\\bcups?(?: of)?\\b',' '),('कहाँ|कहां|\\bkaha+n?\\b','where'),('कब|\\bkab\\b','when'),
        ('टेक्नीशियन|मिस्त्री','technician'),('वाईफाई','wifi')]:
        s=re.sub(pattern,' '+word+' ',s)
    s=re.sub(r'\b(?:shukriya|please)\s*$', '', s)
    return ' '.join(s.split()).strip(' ,.!?')


def parse(c,s):
    tasks=[t for t in services.classify(s,'linked') if t[1]!='Food and drinks']
    # Preserve the original message on the ticket. Only normalize the menu lookup.
    query=re.sub(r"\b(?:need|would like|can i get|could i get|chahiye)\b",'send',s)
    if tasks and ' and ' in s and not re.search('send|bring|deliver|order',s):
        query='send '+query
    food=dining.intent(c,query,combined=True)
    return tasks,food


def status(c,b,s,hi):
    output=[]
    translated={'Placed':'दर्ज','Preparing':'तैयार हो रहा है','Ready':'तैयार','Delivered':'पहुँचा दिया गया',
                'Pending':'लंबित','Assigned':'सौंपा गया','In progress':'काम जारी है','Resolved':'हल हो गया','Cancelled':'रद्द'}
    def stage(value):
        return translated.get(value,value) if hi else value
    ref=re.search(r'\b(ticket|order|request)\s*#?\s*(\d+)\b',s)
    food=bool(re.search(r'coffee|chai|food|order|meal|pizza|dining|sandwich|dosa|biryani|fries|brownie|tea\b',s))
    service=bool(re.search('technician|repair|maintenance|housekeeping|towel|ticket|wifi|wi-fi|\\bac\\b|staff',s))
    if ref:
        food=ref[1]=='order'
        service=not food
    if food or not service:
        orders=c.execute('SELECT * FROM orders WHERE booking=? ORDER BY id DESC',(b['id'],)).fetchall()
        for o in orders:
            if ref and o['id']!=int(ref[2]):continue
            items=json.loads(o['lines'])
            terms=re.findall(r'\b(coffee|chai|pizza|sandwich|dosa|biryani|fries|brownie|tea)s?\b',s)
            if terms and not any(('chai' if t=='tea' else t) in i['name'].lower() for t in terms for i in items):continue
            output.append(('ऑर्डर' if hi else 'Order')+f" #{o['id']} · "+', '.join(f"{i['qty']} × {i['name']}" for i in items)+' · '+stage(o['status']))
            if food:break
    if service or not food:
        for r in c.execute("""SELECT r.*,s.name AS worker FROM requests r LEFT JOIN staff s ON s.id=r.assignee
                            WHERE booking=? ORDER BY r.id DESC""",(b['id'],)):
            if ref and r['id']!=int(ref[2]):continue
            if re.search(r'technician|maintenance|\bac\b',s) and r['department']!='Maintenance':continue
            if 'towel' in s and r['topic']!='Towels':continue
            output.append(' · '.join(filter(None,[f"#{r['id']} {r['topic']}",stage(r['stage']),
                r['worker'] or ('' if r['done'] else ('अभी किसी को नहीं सौंपा गया' if hi else 'No staff assigned yet')),
                r['eta'],r['update_text']])))
    return '. '.join(output) or ('इस बुकिंग के लिए कोई मिलती हुई रिक्वेस्ट नहीं मिली।' if hi else 'No matching request found for this stay.')


def handle(c,cookie,data,msg):
    key=data.get('desk')
    hi=data.get('language')=='hi-IN' or bool(re.search('[ऀ-ॿ]',msg))
    s=normalize(msg)
    def result(reply,**flags):
        c.execute('INSERT INTO chats(guest,reply) VALUES(?,?)',(msg,reply))
        return dict(reply=reply,mode='In-house concierge · Local',service={},draft=data.get('draft') or {},**flags)
    if not key:
        if re.search(r"(?:where|when|status|assigned|कब|कहाँ).*(?:coffee|order|technician|chai|food)|(?:technician|coffee|chai|order).*(?:where|when|assigned|status)",s):
            return result('Please verify and link the checked-in guest to see live updates.',verify=True)
        tasks,food=parse(c,s)
        if tasks and food and food.get('cart'):
            return result('पहले अतिथि की पहचान जाँचें और उनका कमरा चुनें।' if hi else
                          'Please verify the guest and select their room under In-house guest. I can then review both requests. Nothing submitted.',verify=True)
        return
    who=owner(cookie)
    session=c.execute('SELECT * FROM desk WHERE owner=? AND token=? AND expires>?',(who,key,time.time())).fetchone()
    b=session and c.execute("""SELECT * FROM bookings WHERE id=? AND revision=? AND unit!=''
         AND status='confirmed'""",(session['booking'],session['revision'])).fetchone()
    if not b:
        return result('Guest link expired or the stay changed. Verify the guest again.',expired=True)
    room=b['unit']
    def clear():
        c.execute("UPDATE desk SET proposal='' WHERE owner=?",(who,))
    specified=services.room_number(s)
    if re.search(r'\b(?:room|suite|kamra|kamre|rm)\s*(?:number|no\.?)?\s*#?(\d{2,5})\b',s):
        listed=re.findall(r'\b(?:room|suite|kamra|kamre|rm)\s*(?:number|no\.?)?\s*#?(\d{2,5})\b',s)
        specified=next((n for n in listed if n!=room),room)
    if specified and specified!=room:
        clear()
        return result('Room mismatch. Start a new guest session and verify the correct stay.')
    proposal=json.loads(session['proposal'] or '{}')
    if s in ('yes','yes please','confirm','confirm all','go ahead','haan','han','हाँ','हां','ठीक है'):
        if not proposal or proposal['token']!=data.get('proposal') or proposal['expires']<time.time():
            return result('No current review. Ask again or check request status.')
        receipt=[]
        if proposal['items']:
            try:
                order=dining.place(c,dict(items=proposal['items'],booking=b['id'],room=room,
                                         revision=b['revision'],token=proposal['token']))
            except ValueError as e:
                clear()
                return result(str(e)+' Nothing submitted. Please repeat your request.')
            receipt.append(f"#{order['id']} · "+('ऑर्डर' if hi else 'Kitchen order')+f" · ₹{order['total']}")
        for department,topic,priority in proposal['tasks']:
            old=c.execute('SELECT id FROM requests WHERE booking=? AND topic=? AND done=0 AND body=?',
                          (b['id'],topic,proposal['text'])).fetchone()
            number=old[0] if old else c.execute("""INSERT INTO requests(body,room,department,topic,priority,booking)
                   VALUES(?,?,?,?,?,?)""",(proposal['text'],room,department,topic,priority,b['id'])).lastrowid
            receipt.append(f"{department} #{number} · {topic}")
        if proposal.get('note'):
            c.execute('INSERT OR REPLACE INTO wishes VALUES(?,?)',(b['id'],proposal['note']))
            receipt.append('पसंद सेव की गई' if hi else 'Stay preference saved')
        clear()
        return result(('दर्ज किया गया। ' if hi else 'Recorded locally. ')+'. '.join(receipt),submitted=True)
    clear()
    if s in ('cancel','discard','no','no thanks','stop','reset','नहीं','nahi','रद्द'):
        return result('कुछ नहीं भेजा गया।' if hi else 'Draft cleared. Existing orders and tickets are unchanged.')
    if re.search(r"where|when|any update|status|assigned|technician|how long|\beta\b|कितनी देर|अपडेट|पहुंच",s) and not re.search('send|bring|broken|not working|fix',s):
        return result(status(c,b,s,hi))
    note=''
    if re.search(r'preferences?|मेरी पसंद|pasand',s) and not re.search('remember|save|याद',s):
        row=c.execute('SELECT note FROM wishes WHERE booking=?',(b['id'],)).fetchone()
        return result(row[0] if row else 'No preference saved for this stay.')
    if re.match('remember |save my preference |याद रख',s):
        note=msg[:200]
        tasks,food=[],None
    else:
        if re.search(r"allerg|एलर्जी|cancel|don.t |without|instead|no sugar|बिना|मत |mat bhej|no longer|do not |no coffee|no tea|no chai",s):
            return result('Please review changes or dietary requirements directly with staff. Nothing submitted.')
        tasks,food=parse(c,s)
    if food and not food.get('cart'):
        return result(food['reply']+' Nothing submitted.')
    items=food['cart'] if food else []
    if items and not b['start']<=date.today().isoformat()<b['end']:
        return result('Dining is outside the booked dates. Nothing submitted.')
    if not tasks and not items and not note:
        if re.fullmatch(r'(?:what are (?:the )?|what time is |is )?(?:breakfast|check.in|check.out|facilities|parking|pool|rates)(?: included| available)?',s):
            return
        return result('आप कमरे की समस्या, खाने का ऑर्डर या उसका स्टेटस पूछ सकते हैं।' if hi else
                      'I can help with room issues, menu items or request status. For bookings, end this guest session first. Nothing submitted.')
    token=secrets.token_hex(16)
    draft=dict(tasks=tasks,items=items,text=msg,token=token,note=note,expires=time.time()+300)
    c.execute('UPDATE desk SET proposal=? WHERE owner=?',(json.dumps(draft),who))
    lines=[f'{dept} · {topic}' for dept,topic,_ in tasks]
    if hi:
        hindi_topics={'Air conditioning':'एसी की मरम्मत','Towels':'तौलिए','Hot water':'गर्म पानी','Wi-Fi':'वाईफाई','Room cleaning':'कमरे की सफाई'}
        lines=[hindi_topics.get(topic,dept+' · '+topic) for dept,topic,_ in tasks]
    if note:lines.append('Save for this stay · '+note)
    if items:
        labels={'Filter coffee':'फ़िल्टर कॉफी','Masala chai':'मसाला चाय'} if hi else {}
        lines.extend(f"{i['qty']} × {labels.get(i['name'],i['name'])}" for i in items)
        lines.append('₹'+str(sum(i['qty']*i['price'] for i in items)))
    intro=('कमरा ' if hi else 'Room ')+room+' · '
    if any(t[0]=='Maintenance' for t in tasks):
        intro=('असुविधा के लिए खेद है। ' if hi else 'Sorry about the trouble. ')+intro
    return result(intro+' · '.join(lines)+('। पुष्टि करें?' if hi else '. Confirm these items?'),proposal=token,lines=lines)
