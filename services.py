"""Local hotel service queue. No calls, dispatch or external notifications."""
import re

DEPARTMENTS=('Front desk','Maintenance','Housekeeping','IT support','Security','Room service','Transport')
PRIORITIES=('Emergency','High','Medium','Low')
STATES=('Pending','Assigned','In progress','Resolved','Cancelled')
GUIDE=('Call local emergency services now (112 in India). Move to safety if you can and alert hotel staff directly. '
       'Do not wait for this chat. StayAssist cannot call or dispatch help.')
URGENT=r"\b(?:fire(?! extinguisher| exit| drill| safety| escape)|smoke (?:in|coming|from|everywhere)|room is filling with smoke|security threat|someone is trying to break in|smell smoke|gas leak|smell gas|medical emergency|emergency(?! exit| number| contact)|ambulance|heart attack|chest pain|unconscious|not breathing|can.t breathe|cannot breathe|difficulty breathing|severe bleeding|intruder|breaking (?:in|into)|assault|gunman|being attacked|in danger|help me now)\b|आग लगी|आग लग|सांस नहीं|साँस नहीं|एम्बुलेंस|aag lag|gas leak|गैस लीक|धुआँ|धुआं|सीने में दर्द|saans nahi|seene mein dard"
RULES=[
 ('Maintenance','Air conditioning','Medium',r'\b(?:ac|a/c|air con|air condition(?:er|ing))\b|एसी'),
 ('Maintenance','Hot water','Medium',r'hot water|geyser|garam pani|गर्म पानी'),
 ('Maintenance','Room repair','Medium',r'broken|leak(?:ing)?|clogged|blocked|overflowing|won.t flush|won.t drain|maintenance|power (?:out|cut)|no electricity|light.{0,12}not working'),
 ('IT support','Wi-Fi','Medium',r'wi[ -]?fi|internet|वाईफाई'),
 ('Housekeeping','Towels','Low',r'towels?|tauliya|तौलि'),
 ('Housekeeping','Toiletries','Low',r'toiletries|shampoo|toothbrush|toothpaste|soap|razor'),
 ('Housekeeping','Laundry','Low',r'laundry|ironing|press my (?:shirt|clothes)'),
 ('Housekeeping','Room cleaning','Medium',r'housekeeping|clean(?:ing|ed)? (?:my |our |the )?room|room.{0,25}(?:dirty|clean|mess)|safai|सफाई'),
 ('Housekeeping','Bedding','Low',r'pillows?|blankets?|fresh sheets|bed linen'),
 ('Security','Noise complaint','High',r'noisy|noise complaint|noise from|too loud|loud music|making noise|बहुत शोर'),
 ('Front desk','Room key','High',r'my key|key ?card|room key|lost (?:my |the )?key|locked out|key to my room'),
 ('Front desk','Wake-up call','Medium',r'wake[ -]?up|wake me|wake us'),
 ('Transport','Airport transfer','Medium',r'airport (?:taxi|cab|pickup|drop|shuttle|transfer|ride)|(?:ride|cab|taxi|lift|transport).{0,15}airport'),
 ('Room service','Food and drinks','Low',r'room service|order (?:some )?(?:food|dinner|lunch|breakfast|a meal)|(?:send|bring|deliver|need|want|order|like).{0,25}\b(?:tea|coffee|water|meal|pizza|sandwich|drinks?|food|dinner|lunch|breakfast)\b'),
 ('Front desk','Guest complaint','Medium',r'complaint|complain about|unhappy|not working|doesn.t work')
]

def migrate(c):
    cols={r[1] for r in c.execute('PRAGMA table_info(requests)')}
    for field,default in [('room',''),('department','Front desk'),('topic','Guest request'),('priority','Medium'),
                          ('stage','Pending'),('eta',''),('update_text',''),('updated','')]:
        if field not in cols:
            c.execute(f"ALTER TABLE requests ADD COLUMN {field} TEXT NOT NULL DEFAULT '{default}'")
    c.execute("UPDATE requests SET stage='Resolved' WHERE done=1 AND stage='Pending'")
    c.execute("UPDATE requests SET stage='Assigned' WHERE assignee IS NOT NULL AND stage='Pending'")
    if 'version' not in cols:c.execute("ALTER TABLE requests ADD COLUMN version INTEGER DEFAULT 0")

def change(c,d):
    row=c.execute('SELECT * FROM requests WHERE id=?',(d['id'],)).fetchone()
    if not row or row['version']!=d['version']:raise ValueError('Request changed. Refresh and review it.')
    stage,priority,department=d['stage'],d['priority'],d['department']
    if stage not in STATES or priority not in PRIORITIES or department not in DEPARTMENTS:
        raise ValueError('Check status, priority and department.')
    member=d.get('member')
    if member is not None and not c.execute('SELECT id FROM staff WHERE id=?',(member,)).fetchone():
        raise ValueError('Unknown staff member.')
    if member and stage=='Pending':stage='Assigned'
    if stage=='Assigned' and not member:raise ValueError('Choose a team member or use Pending.')
    eta,update=d['eta'].strip(),d['update_text'].strip()
    if len(eta)>80 or len(update)>400:raise ValueError('Shorten the staff update.')
    done=stage in ('Resolved','Cancelled')
    c.execute("""UPDATE requests SET assignee=?,department=?,priority=?,stage=?,done=?,eta=?,update_text=?,
        updated=CURRENT_TIMESTAMP,version=version+1 WHERE id=?""",
        (member,department,priority,stage,int(done),'' if done else eta,update,row['id']))

def room_number(m,waiting=False):
    digits='zero one two three four five six seven eight nine'.split()
    for i,w in enumerate(digits):
        m=re.sub(r'\b'+w+r'\b',str(i),m)
    m=re.sub(r'(?<=\d) (?:oh|o) (?=\d)','0',m)
    m=re.sub(r'(?<=\d) +(?=\d)','',m)
    match=re.search(r'(?:\b(?:room|suite|kamra|kamre|rm)\s*(?:number|no\.?)?\s*(?:is\s+)?#?\s*|कमरा\s*)([a-z]?\d{1,5}[a-z]?)\b(?!\s*(?:nights?|guests?|people|adults?|days?|rooms?))',m)
    if not match:match=re.search(r'\bin (\d{3,4})\b(?!\s*(?:minutes|hours|days|nights))',m)
    if waiting and not match:
        m=re.sub(r'^(?:my )?room (?:number )?(?:is )?', '',m)
        match=re.fullmatch(r"(?:(?:i.m in|it.s|number|#)\s*)?([a-z]?\d{1,5}[a-z]?)",m)
    return match[1].upper() if match else ''

def classify(m,room):
    if re.search(URGENT,m):return [('Security','Emergency','Emergency')]
    issue=re.search(r"broken|disconnect|dropp|not |isn.t|isnt|won.t|doesn.t|no |slow|lost|unstable|weak signal|won.t connect|बंद|kharab|band hai|issue|problem|fail|down|is out|nahi|खराब|नहीं|fix|stopped|too (?:cold|hot)",m)
    found=[]
    for department,topic,priority,pattern in RULES:
        if not re.search(pattern,m):continue
        if topic in ('Wi-Fi','Air conditioning','Hot water') and not issue:continue
        if topic=='Guest complaint' and found:continue
        if topic=='Room repair' and (found or re.search('wi[ -]?fi|internet|key ?card|room key',m)):continue
        if topic=='Food and drinks' and 'hot water' in m:continue
        if topic=='Airport transfer' and not room and re.search('appointment|available|cost|price',m):continue
        if topic=='Room key' and not issue and not re.search('missing|locked|replace|new key',m):continue
        if not room and not issue and re.search('do you (?:have|offer|provide)|is there|how much|included|price of',m):continue
        if re.search('twice|again|already|still|urgent|repeated|third time|second time|complained|flood',m):priority='High'
        found.append((department,topic,priority))
    return found

def follow(c,number,action,s):
    row=c.execute('SELECT * FROM requests WHERE id=?',(number,)).fetchone()
    if not row:
        s.update(follow=action)
        return 'I could not find that ticket. Check its number in History.'
    s['last']=number
    if row['room']:s['room']=row['room']
    s.pop('follow',None)
    if action=='cancel' and not row['done']:
        if row['priority']=='Emergency':return GUIDE+' Staff must review the emergency flag.'
        s.update(confirm=number,version=row['version'])
        return f"Cancel ticket #{number} for {row['topic']}? Say yes or no. This will only change the local request."
    if action=='reopen' and row['priority']!='Emergency':
        c.execute("""UPDATE requests SET priority='High',done=0,stage=CASE WHEN assignee IS NULL THEN 'Pending'
          ELSE 'Assigned' END,eta='',update_text='',version=version+1,updated=CURRENT_TIMESTAMP WHERE id=?""",(number,))
        return f"I’m sorry this is still unresolved. Ticket #{number} is open at high priority in the local queue."
    result=f"Ticket #{number} · {row['topic']} · {row['department']} · {row['stage']}."
    if row['update_text']:result+=' Staff update: '+row['update_text']
    if not row['done']:result+=(' Staff estimate: '+row['eta'] if row['eta'] else ' Staff haven’t provided an arrival time yet.')
    return (GUIDE+' ' if row['priority']=='Emergency' and not row['done'] else '')+result

def handle(database,msg,s):
    m=msg.lower().strip(' .!?।').replace('‑','-').replace('–','-').translate(str.maketrans('०१२३४५६७८९','0123456789'))
    pending=s.get('pending','')
    room=room_number(m,bool(pending))
    matches=classify(m,room)
    urgent=bool(matches and matches[0][2]=='Emergency')
    if m in ('reset','discard','never mind','start over','stop'):
        s.clear()
        return None
    if not urgent:
        if s.get('confirm'):
            n=s.pop('confirm')
            version=s.pop('version',-1)
            if m in ('yes','yes please','confirm','yes cancel it','हाँ','haan'):
                with database() as c:
                    changed=c.execute("""UPDATE requests SET done=1,stage='Cancelled',eta='',updated=CURRENT_TIMESTAMP,
                      version=version+1 WHERE id=? AND version=? AND done=0 AND priority!='Emergency'""",(n,version)).rowcount
                return f'Local request #{n} cancelled.' if changed else 'Ticket changed. Check its status and try again.'
            if m in ('no','cancel','no thanks'):return 'The request is unchanged.'
        action=None
        for n,word in enumerate('zero one two three four five six seven eight nine ten eleven twelve'.split()):
            if s.get('follow') and m==word:m=str(n)
            m=re.sub(r'\b(ticket|complaint|request) (?:number )?'+word+r'\b',r'\1 #'+str(n),m)
        ref=re.search(r'\b(?:ticket|request|complaint)\s*(?:number\s*)?#?\s*(\d{1,12})\b',m)
        if re.search(r'\b(?:status|eta|update on|when will|when is someone|how long|any update|where is|when can i expect)\b',m) and (ref or re.search('complaint|request|ticket|someone|any update|eta|technician|housekeeping|staff',m) or (s.get('last') and not re.search('booking|reservation|check.in|stay|night',m))):action='status'
        if re.search(r'still (?:not|unresolved|broken|isn.t)|not (?:yet )?(?:resolved|fixed)|reopen',m) and (ref or s.get('last')):action='reopen'
        if re.search(r"cancel|don.t need|no longer need",m) and (ref or re.search('ticket|request|service anymore|complaint|need (?:it|this|the service)',m) or (s.get('last') and m=='cancel it')) and not re.search('booking|reservation|appointment',m):action='cancel'
        if ref and not action:action='status'
        if s.get('follow') and m.lstrip('#').isdigit() and len(m)<13:
            action=s['follow']
            s['last']=int(m.lstrip('#'))
        if action:
            number=int(ref[1]) if ref else s.get('last')
            if not number:
                s['follow']=action
                return 'Which ticket number?'
            with database() as c:
                c.execute('BEGIN IMMEDIATE')
                return follow(c,number,action,s)
        if pending and m in ('no','cancel','forget it'):
            s.clear()
            return 'Request discarded. No ticket was created.'
        if pending and room:
            msg=pending
            matches=classify(msg.lower(),room)
        if not matches:
            if room and not pending and re.fullmatch(r"(?:i.m in |my )?room (?:number )?(?:is )?#?\d{1,5}",m):
                s.clear()
                s['room']=room
                return f'Room {room}. What can I help you with?'
            if pending:
                if not re.search('book|reserv|start over',m):return 'Please give the room number, or say cancel.'
                s.pop('pending',None)
            return None
    room=room or s.get('room','')
    if not room and not urgent:
        s['pending']=msg
        intro='I’m sorry about that. ' if matches[0][2]=='High' else ''
        if any(t=='Room key' for _,t,_ in matches):intro+='Please visit reception with ID for key replacement. '
        return intro+'What is your room number?'
    s.clear()
    s['room']=room
    replies=[]
    with database() as c:
        c.execute('BEGIN IMMEDIATE')
        for dept,topic,priority in matches:
            old=c.execute("SELECT * FROM requests WHERE room=? AND topic=? AND done=0 AND body=? AND room!='' ORDER BY id DESC LIMIT 1",(room,topic,msg)).fetchone()
            if old:
                number=old['id']
                replies.append(f'Ticket #{number} for {topic} is already open.')
            else:
                number=c.execute('INSERT INTO requests(body,room,topic,department,priority) VALUES(?,?,?,?,?)',
                                 (msg,room,topic,dept,priority)).lastrowid
                replies.append(f'#{number} · {dept} · {topic} · {priority} priority.')
            s['last']=number
    if urgent:return GUIDE+' Emergency flagged in the local queue. '+replies[0]
    guidance=''
    if any(t=='Wi-Fi' for _,t,_ in matches):guidance+='Try switching Wi-Fi off and back on, then reconnect to the hotel network. '
    if any(t=='Room key' for _,t,_ in matches):guidance+='Please bring ID to reception. Only staff can replace a key. '
    if len(matches)>1:s.pop('last',None)
    return guidance+f"Logged for room {room} in the local staff queue. "+' '.join(replies)+' Staff confirmation is pending.'
