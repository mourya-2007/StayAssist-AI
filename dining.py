"""Local restaurant ordering. Prices in whole INR, stored at order time."""
from datetime import date
import json
import re

MENU = [
    ('Masala chai','Drinks',80),('Filter coffee','Drinks',110),('Fresh lime soda','Drinks',130),
    ('Paneer sandwich','Light bites',240),('French fries','Light bites',160),
    ('Masala dosa','Light bites',180),('Veg biryani','Mains',320),
    ('Dal khichdi','Mains',260),('Margherita pizza','Mains',420),
    ('Gulab jamun','Dessert',140),('Chocolate brownie','Dessert',190)]
FLOW={'Placed':['Preparing','Cancelled'],'Preparing':['Ready','Cancelled'],
      'Ready':['Delivered','Cancelled'],'Cancelled':[],'Delivered':[]}


def migrate(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS menu(
      id INTEGER PRIMARY KEY,name TEXT UNIQUE COLLATE NOCASE,category TEXT,price INTEGER,available INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS orders(
      id INTEGER PRIMARY KEY,token TEXT UNIQUE,booking INTEGER NOT NULL,room TEXT NOT NULL,
      lines TEXT NOT NULL,total INTEGER NOT NULL,note TEXT,status TEXT DEFAULT 'Placed',
      created TEXT DEFAULT CURRENT_TIMESTAMP,updated TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS orders_stay ON orders(booking,status);
    """)
    if not c.execute('SELECT 1 FROM menu').fetchone():
        c.executemany('INSERT INTO menu(name,category,price) VALUES(?,?,?)',MENU)


def menu(c):
    return [dict(r) for r in c.execute('SELECT * FROM menu ORDER BY id')]


def state(c):
    orders=[]
    for r in c.execute('SELECT * FROM orders ORDER BY id DESC'):
        d=dict(r)
        del d['token']
        d['lines']=json.loads(d['lines'])
        orders.append(d)
    return dict(menu=menu(c),orders=orders,flow=FLOW)


def guard(c,number,cancelling=False):
    if c.execute("SELECT 1 FROM orders WHERE booking=? AND status NOT IN ('Cancelled','Delivered')",(number,)).fetchone():
        return 'Complete or cancel open food orders first.'
    if cancelling and c.execute("SELECT 1 FROM orders WHERE booking=? AND status='Delivered'",(number,)).fetchone():
        return 'This stay already has delivered food charges. Cancellation is blocked.'


def place(c,d):
    key=d.get('token')
    if not isinstance(key,str) or not re.fullmatch('[A-Za-z0-9-]{16,80}',key):
        raise ValueError('Reopen the cart to start a new order.')
    old=c.execute('SELECT id,total FROM orders WHERE token=?',(key,)).fetchone()
    if old:return dict(old)
    b=c.execute("SELECT * FROM bookings WHERE id=? AND kind='room' AND status='confirmed'",(d['booking'],)).fetchone()
    if not b or not b['start']<=date.today().isoformat()<b['end'] or b['revision']!=d['revision']:
        raise ValueError('Select a current confirmed stay. Refresh if the booking changed.')
    room=d['room'].strip().upper()
    if not re.fullmatch('[A-Z]?[0-9]{1,5}[A-Z]?',room):
        raise ValueError('Check the room number.')
    if b['unit'] and room!=b['unit']:
        raise ValueError('Use the assigned room. Refresh stays.')
    if c.execute("SELECT 1 FROM bookings WHERE unit=? AND status='confirmed' AND id!=?",(room,b['id'])).fetchone():
        raise ValueError('Room occupied by another guest.')
    if c.execute('SELECT 1 FROM units WHERE number=? AND dirty=1',(room,)).fetchone():
        raise ValueError('This room is being cleaned.')
    clash=c.execute("""SELECT 1 FROM orders o JOIN bookings b ON o.booking=b.id
        WHERE o.status NOT IN ('Cancelled','Delivered') AND b.status='confirmed' AND b.start<=? AND b.end>?
        AND ((o.booking=? AND o.room!=?) OR (o.booking!=? AND o.room=?))""",
        (str(date.today()),str(date.today()),b['id'],room,b['id'],room)).fetchone()
    if clash:raise ValueError('This room and stay conflict with an existing dining order.')
    items=d.get('items')
    if not isinstance(items,list) or not 1<=len(items)<=50:
        raise ValueError('Choose between 1 and 50 menu items.')
    seen=set()
    lines=[]
    for item in items:
        if not isinstance(item,dict):raise ValueError('Check the order.')
        row=c.execute('SELECT * FROM menu WHERE id=?',(item['id'],)).fetchone()
        if not row or not row['available'] or row['price']!=item['price'] or row['name']!=item['name']:
            raise ValueError('The menu has changed. Refresh and check the cart.')
        qty=item['qty']
        if type(qty)!=int or not 1<=qty<=20 or row['id'] in seen:
            raise ValueError('Use one line per item with a quantity of 1–20.')
        seen.add(row['id'])
        lines.append(dict(name=row['name'],price=row['price'],qty=qty))
    total=sum(i['price']*i['qty'] for i in lines)
    note=d.get('note','')
    if not isinstance(note,str) or len(note)>300:raise ValueError('Keep notes under 300 characters.')
    order=c.execute('INSERT INTO orders(token,booking,room,lines,total,note) VALUES(?,?,?,?,?,?)',
                    (key,b['id'],room,json.dumps(lines),total,note.strip()))
    return dict(id=order.lastrowid,total=total)


def action(c,path,d):
    c.execute('BEGIN IMMEDIATE')
    if path=='place':return place(c,d)
    if path=='stage':
        row=c.execute('SELECT status FROM orders WHERE id=?',(d['id'],)).fetchone()
        if not row or d['status'] not in FLOW[row[0]]:raise ValueError('Order changed. Refresh the kitchen queue.')
        c.execute('UPDATE orders SET status=?,updated=CURRENT_TIMESTAMP WHERE id=?',(d['status'],d['id']))
    elif path=='menu':
        name,cat=d['name'].strip(),d['category'].strip()
        if not 1<=len(name)<=60 or not 1<=len(cat)<=36 or type(d['price'])!=int or not 1<=d['price']<=100000:
            raise ValueError('Enter a dish, category and price of ₹1–100,000.')
        values=(name,cat,d['price'],int(d.get('available') is True))
        if c.execute('SELECT 1 FROM menu WHERE name=? AND id!=?',(name,d.get('id',0))).fetchone():
            raise ValueError('A dish with that name already exists.')
        if d.get('id'):
            c.execute('UPDATE menu SET name=?,category=?,price=?,available=? WHERE id=?',values+(d['id'],))
        else:c.execute('INSERT INTO menu(name,category,price,available) VALUES(?,?,?,?)',values)
    else:raise ValueError('Unknown dining action.')
    return {'ok':True}


def intent(c,msg,combined=False):
    m=msg.lower().strip(' .?!')
    if not combined and re.search(r'\b(?:booking|reservation|night[s]?|complaint|ticket|broken|staff|not working|towels?|allerg\w*|emergency)\b',m):return
    if re.search(r'\b(?:my bill|room bill|show the bill|food bill)\b',m):
        return dict(reply='Open Billing in Admin and select the reservation to see room nights and delivered items.',bill=True)
    if re.search(r'\bmenu\b',m):
        return dict(reply='Here is the menu. Choose items or tell me what you would like.',cart=[])
    if not re.search(r'\b(?:order|bring|send|deliver|add|want|like|please|room service|get me|have a|have two)\b',m):return
    numbers='zero one two three four five six seven eight nine ten eleven twelve'.split()
    aliases={'Masala chai':['chai','tea'],'Filter coffee':['coffee'],'Paneer sandwich':['sandwich'],
             'Margherita pizza':['pizza'],'Veg biryani':['biryani'],'Masala dosa':['dosa'],
             'French fries':['fries'],'Chocolate brownie':['brownie']}
    lines=[]
    for row in menu(c):
        choices=[row['name']]+aliases.get(row['name'],[])
        names='|'.join(re.escape(x.lower()) for x in choices)
        match=re.search(r'\b(?:(\d+|'+'|'.join(numbers)+r')\s+(?:(?:cups?|plates?) of )?)?(?:'+names+r')(?:es|s)?\b',m)
        if not match:continue
        n=match[1] or '1'
        qty=numbers.index(n) if n in numbers else int(n)
        if not row['available']:return dict(reply=row['name']+' is currently sold out. Choose another dish.',cart=[])
        if not 1<=qty<=20:return dict(reply='Choose 1 to 20 portions of each item.',cart=[])
        lines.append(dict(id=row['id'],qty=qty,name=row['name'],price=row['price']))
    if lines:
        summary=', '.join(f"{v['qty']} × {v['name']}" for v in lines)
        return dict(reply='I added these matches to the cart: '+summary+'. Check all items and the delivery room before placing the order.',cart=lines)
    if 'order' in m and re.search('food|dinner|lunch|breakfast|meal',m):
        return dict(reply='Select your dishes from the menu. Nothing has been ordered yet.',cart=[])
