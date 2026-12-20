import services, stays
"""Local administrator setup, sessions and hotel management."""
from collections import defaultdict
from datetime import date
from http.cookies import SimpleCookie, CookieError
import hashlib, json, secrets, threading, time

setup_key = secrets.token_urlsafe(32)
sessions = {}
failures = []
lock = threading.RLock()
lifetime = 8*3600

def migrate(c,hotel):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS administrator(login TEXT PRIMARY KEY,salt BLOB,digest BLOB);
    CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS staff(id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE);
    CREATE TABLE IF NOT EXISTS profiles(guest TEXT PRIMARY KEY, contact TEXT, notes TEXT);
    """)
    for table,column in [('requests','assignee'),('bookings','rate')]:
        if column not in [r[1] for r in c.execute('PRAGMA table_info('+table+')')]:
            c.execute(f'ALTER TABLE {table} ADD COLUMN {column} INTEGER')
    services.migrate(c)
    row=c.execute('SELECT data FROM settings WHERE id=1').fetchone()
    if row:hotel.update(json.loads(row[0]))
    for item,r in hotel['rooms'].items():
        c.execute("UPDATE bookings SET rate=? WHERE kind='room' AND item=? AND rate IS NULL",(r['price'],item))

def configured(c):
    return bool(c.execute('SELECT 1 FROM administrator').fetchone())

def digest(password,salt):
    return hashlib.scrypt(password.encode(),salt=salt,n=32768,r=8,p=1,maxmem=67108864)

def cookie(h):
    jar=SimpleCookie()
    try:jar.load(h.headers.get('Cookie',''))
    except CookieError:return ''
    key=jar.get('sa4_'+str(h.server.server_port))
    return key.value if key else ''

def current(h):
    with lock:
        user,until=sessions.get(cookie(h),('',0))
        return user if until>time.monotonic() else ''

def auth(h,db,data):
    name='sa4_'+str(h.server.server_port)
    token=cookie(h)
    with lock:
        now=time.monotonic()
        for t,(_,until) in list(sessions.items()):
            if until<=now:sessions.pop(t)
        if h.path=='/api/logout':
            sessions.pop(token,None)
            h.session_cookie=f'{name}=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/'
            return h.respond({'ok':True})
        failures[:]=[v for v in failures if now-v<60]
        if len(failures)>=5:return h.respond({'error':'Wait one minute before trying again.'},429)
        user=data.get('user','')
        password=data.get('password','')
        if not isinstance(user,str) or not isinstance(password,str) or len(password)>256:
            return h.respond({'error':'Invalid login details.'},400)
        user=user.strip()
        with db() as c:
            row=c.execute('SELECT * FROM administrator').fetchone()
            if not row:
                if not secrets.compare_digest(str(data.get('key','')).encode(),setup_key.encode()):
                    return h.respond({'error':'Use the setup link printed in Terminal.'},403)
                if not 2<=len(user)<=60 or len(password.strip())<12:
                    return h.respond({'error':'Use a name of 2–60 characters and a password of at least 12 characters.'},400)
                salt=secrets.token_bytes(16)
                c.execute('INSERT INTO administrator VALUES(?,?,?)',(user,salt,digest(password,salt)))
            elif data.get('key') or not secrets.compare_digest(row['digest'],digest(password,row['salt'])) or row['login']!=user:
                failures.append(now)
                return h.respond({'error':'Incorrect username or password.'},401)
        failures.clear()
        sessions.pop(token,None)
        new=secrets.token_urlsafe(32)
        sessions[new]=(user,now+lifetime)
        h.session_cookie=f'{name}={new}; HttpOnly; SameSite=Strict; Path=/; Max-Age={lifetime}'
    return h.respond({'user':user})

def extra(c):
    return dict(departments=services.DEPARTMENTS,priorities=services.PRIORITIES,stages=services.STATES,today=date.today().isoformat(),
        staff=[dict(r) for r in c.execute('SELECT * FROM staff ORDER BY name')],
        profiles=[dict(r) for r in c.execute('SELECT * FROM profiles')])

def text(value,size,required=True):
    if not isinstance(value,str) or len(value)>size or (required and not value.strip()):
        raise ValueError('Check the text fields and try again.')
    return value.strip()

def change(c,hotel,path,data):
    c.execute('BEGIN IMMEDIATE')
    if path=='request':services.change(c,data)
    elif path=='staff':
        if not c.execute('INSERT OR IGNORE INTO staff(name) VALUES(?)',(text(data['name'],60),)).rowcount:
            raise ValueError('That staff member already exists.')
    elif path=='assign':
        member=data['member']
        if member is not None and not c.execute('SELECT 1 FROM staff WHERE id=?',(member,)).fetchone():
            raise ValueError('Choose an existing staff member.')
        if not c.execute("UPDATE requests SET assignee=?,stage=?,version=version+1 WHERE id=? AND done=0",(member,'Assigned' if member else 'Pending',data['id'])).rowcount:
            raise ValueError('This request is no longer open.')
    elif path=='profile':
        c.execute('INSERT OR REPLACE INTO profiles VALUES(?,?,?)',(text(data['guest'],400),text(data['contact'],180,False),text(data['notes'],1000,False)))
    else:
        updated=hotel.copy()
        if path=='room':
            item=text(data['item'],120)
            if item not in hotel['rooms']:raise ValueError('Unknown category.')
            room={}
            for key,lo,hi in [('price',1,10000000),('count',0,10000),('capacity',1,100)]:
                v=data[key]
                if type(v)!=int or not lo<=v<=hi:raise ValueError('Check the rate, inventory and guest limit.')
                room[key]=v
            events=defaultdict(int)
            today=date.today().isoformat()
            for r in c.execute("SELECT * FROM bookings WHERE status='confirmed' AND kind='room' AND item=? AND end>?",(item,today)):
                if r['guests']>room['capacity']:raise ValueError('Guest limit conflicts with an existing stay.')
                events[max(today,r['start'])]+=1
                events[r['end']]-=1
            used=0
            for day in sorted(events):
                used+=events[day]
                if used>room['count']:raise ValueError('Existing reservations need more rooms on '+day+'.')
            stays.sync(c,item,room['count'])
            updated['rooms']={**hotel['rooms'],item:room}
        elif path=='settings':
            for k,size in [('name',80),('checkin',500),('facilities',800),('instructions',600)]:
                updated[k]=text(data[k],size,k!='instructions')
        else:raise ValueError('Unknown action.')
        c.execute('INSERT OR REPLACE INTO settings VALUES(1,?)',(json.dumps(updated),))
        c.commit()
        hotel.update(updated)
