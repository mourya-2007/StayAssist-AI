"""Physical inventory and final room bills."""
from datetime import date, datetime
import json
import dining


def migrate(c, hotel):
    c.execute('CREATE TABLE IF NOT EXISTS units(number TEXT PRIMARY KEY,item TEXT,dirty INTEGER DEFAULT 0)')
    c.execute('CREATE TABLE IF NOT EXISTS bills(booking INTEGER PRIMARY KEY, snapshot TEXT)')
    columns = {r[1] for r in c.execute('PRAGMA table_info(bookings)')}
    for field in ('unit', 'arrived', 'departed', 'planned'):
        if field not in columns:
            c.execute(f"ALTER TABLE bookings ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")
    c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS occupied ON bookings(unit)
                 WHERE status='confirmed' AND unit!=''""")
    for item, room in hotel['rooms'].items():
        sync(c, item, room['count'])


def sync(c, item, count):
    numbers = {r[0] for r in c.execute('SELECT number FROM units WHERE item=?',(item,))}
    if count < len(numbers):
        free = c.execute("""SELECT number FROM units WHERE item=? AND dirty=0 AND
            number NOT IN (SELECT unit FROM bookings WHERE status='confirmed')
            AND number NOT IN (SELECT planned FROM bookings WHERE status='confirmed' AND end>=date('now','localtime'))
            ORDER BY CAST(number AS INTEGER) DESC LIMIT ?""",(item,len(numbers)-count)).fetchall()
        if len(free) < len(numbers)-count:
            raise ValueError('Check occupied rooms, future assignments and cleaning before reducing inventory.')
        c.executemany('DELETE FROM units WHERE number=?',[(r[0],) for r in free])
    elif count > len(numbers):
        used = {int(r[0]) for r in c.execute('SELECT number FROM units')}
        n = {'Standard':101,'Deluxe':201,'Suite':301}.get(item,401)
        for _ in range(count-len(numbers)):
            while n in used:
                n += 1
            c.execute('INSERT INTO units(number,item) VALUES(?,?)',(str(n),item))
            n += 1


def state(c):
    return dict(units=[dict(r) for r in c.execute('SELECT * FROM units ORDER BY CAST(number AS INTEGER)')],
                bills={r[0]:json.loads(r[1]) for r in c.execute('SELECT * FROM bills')})


def action(c, hotel, op, d):
    c.execute('BEGIN IMMEDIATE')
    room = d.get('unit','')
    if not isinstance(room,str):
        raise ValueError('Select a room.')
    if op == 'ready':
        if not c.execute('UPDATE units SET dirty=0 WHERE number=? AND dirty=1',(room,)).rowcount:
            raise ValueError('Room status changed. Refresh the board.')
        return dict(unit=room)
    if type(d.get('id')) is not int:
        raise ValueError('Select a stay.')
    key = d['id']
    b = c.execute("SELECT * FROM bookings WHERE id=? AND status='confirmed' AND kind='room'",(key,)).fetchone()
    if not b or b['revision'] != d.get('revision'):
        raise ValueError('Reservation changed. Refresh the board.')
    now = datetime.now().astimezone().isoformat(timespec='seconds')
    if op in ('plan','arrive'):
        if b['unit'] or b['end']<=now[:10]:
            raise ValueError('This stay is already in house or has ended.')
        if op=='plan' and not room:
            c.execute("UPDATE bookings SET planned='',revision=revision+1 WHERE id=?",(key,))
            return dict(planned='')
        unit=c.execute('SELECT * FROM units WHERE number=? AND item=?',(room,b['item'])).fetchone()
        if not unit:
            raise ValueError('Select a room in the booked category.')
        if c.execute('''SELECT 1 FROM bookings WHERE status='confirmed' AND id!=?
                AND (unit=? OR planned=?) AND start<? AND end>?''',
                (key,room,room,b['end'],b['start'])).fetchone():
            raise ValueError('That room is assigned for overlapping dates. Select another room.')
        if op=='plan':
            if b['start']<=now[:10] and (unit['dirty'] or c.execute(
                    "SELECT 1 FROM bookings WHERE unit=? AND status='confirmed'",(room,)).fetchone()):
                raise ValueError('Choose a ready room for today.')
            c.execute('UPDATE bookings SET planned=?,revision=revision+1 WHERE id=?',(room,key))
            return dict(planned=room)
    if op == 'arrive':
        if b['unit'] or not b['start'] <= now[:10] < b['end']:
            raise ValueError('Check in once, during the reserved dates.')
        if not c.execute("""SELECT 1 FROM units WHERE number=? AND item=? AND dirty=0
            AND NOT EXISTS(SELECT 1 FROM bookings WHERE unit=? AND status='confirmed')""",
            (room,b['item'],room)).fetchone():
            raise ValueError('Choose a ready room in the booked category.')
        if c.execute("""SELECT 1 FROM orders WHERE status NOT IN ('Delivered','Cancelled')
            AND ((booking=? AND room!=?) OR (booking!=? AND room=?))""",(key,room,key,room)).fetchone():
            raise ValueError('Resolve the conflicting kitchen order first.')
        c.execute("UPDATE bookings SET unit=?,arrived=?,planned='',revision=revision+1 WHERE id=?",(room,now,key))
        return dict(unit=room)
    if op != 'depart' or not b['unit']:
        raise ValueError('Check in first.')
    problem = dining.guard(c,key)
    if problem:
        raise ValueError(problem)
    meals = [dict(r) for r in c.execute("""SELECT id,room,lines,total,created FROM orders
        WHERE booking=? AND status='Delivered' ORDER BY id""",(key,))]
    for order in meals:
        order['lines'] = json.loads(order['lines'])
    nights = (date.fromisoformat(b['end'])-date.fromisoformat(b['start'])).days
    total = nights*b['rate'] + sum(o['total'] for o in meals)
    if total != d.get('total'):
        raise ValueError('Charges changed. Refresh and review the new total.')
    bill = dict(hotel=hotel['name'],stay=dict(b,status='checked_out',departed=now),
                orders=meals,total=total,nights=nights)
    c.execute('INSERT INTO bills VALUES(?,?)',(key,json.dumps(bill)))
    c.execute("UPDATE bookings SET status='checked_out',departed=?,revision=revision+1 WHERE id=?",(now,key))
    c.execute('UPDATE units SET dirty=1 WHERE number=?',(b['unit'],))
    return bill
