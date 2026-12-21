"""Public demo. Server-held drafts, no reservation identities or private ticket lookups."""
import math, re, secrets, time
from collections import Counter, OrderedDict
from threading import RLock
import app, connector, services, dialogue

# Small nearest-neighbour model trained from public hotel questions at startup.
EXAMPLES = {
    'room rates': ['room tariff', 'how expensive is a stay', 'nightly fee', 'how much is a night',
                   'what do you charge per night', 'kamre ka kiraya', 'कमरे की कीमत', 'कमरे का किराया'],
    'facilities': ['what is included', 'what comes with my stay', 'what is complimentary',
                   'do you have internet', 'can i park my car', 'क्या क्या मिलता है', 'kya kya milta hai'],
    'check in': ['when can i arrive', 'when should i leave', 'when must i vacate', 'arrival and departure',
                 'when can we get the keys', 'कब आ सकते हैं', 'कब जाना होगा', 'kab aa sakte hain']
}


def features(text):
    words = re.sub(r'[^\w\u0900-\u097f]+', ' ', text.lower()).split()
    vector = Counter(' '+word+' ' for word in words)
    for word in words:
        token = '^'+word+'$'
        vector.update(token[i:i+3] for i in range(len(token)-2))
    norm = math.sqrt(sum(v*v for v in vector.values())) or 1
    return {k:v/norm for k,v in vector.items()}


MODEL = [(intent,features(sample)) for intent,samples in EXAMPLES.items() for sample in samples]


def predict(text):
    vec = features(text)
    scores = {intent:0. for intent in EXAMPLES}
    for label,sample in MODEL:
        scores[label] = max(scores[label],sum(weight*vec.get(k,0) for k,weight in sample.items()))
    a,b,*_ = sorted(scores,key=scores.get,reverse=True)
    if scores[a] >= .71 and scores[a]-scores[b] > .15:
        return a


sessions = OrderedDict()
guard = RLock()


def respond(token, message, lang, reset):
    now = time.monotonic()
    with guard:
        while sessions and (len(sessions)>=500 or next(iter(sessions.values()))[0]<now-1800):
            sessions.popitem(last=False)
        if reset or token not in sessions:
            if reset:sessions.pop(token,None)
            token = secrets.token_urlsafe(32)
            sessions[token] = (now,{},RLock())
        _,state,lock = sessions[token]
        sessions[token] = (now,state,lock)
        sessions.move_to_end(token)
    if reset:
        return token,dict(reset=True)
    with lock:
        out = handle(state,message,lang=='hi-IN')
        with app.database() as db:
            db.execute('INSERT INTO chats(guest,reply) VALUES (?,?)',(message,out['reply']))
        return token,out


def handle(state,msg,hi):
    def say(en,hindi):return hindi if hi else en
    def result(reply,**kwargs):return dict(reply=reply,**kwargs)
    m = msg.lower().strip(' .!?।')
    if m in ('reset','new guest','start over','रीसेट'):
        state.clear()
        return result(say('Ready for a new enquiry.','नया सवाल पूछिए।'))
    room = services.room_number(m,bool(state.get('pending')))
    matches = services.classify(m,room)
    if matches and matches[0][2]=='Emergency':
        return result(services.GUIDE)
    if re.search(r'\b(ticket|update|status|cancel|rename|change my name|edit my name|correct.*name)\b|नाम बदल|रद्द',m):
        return result(say('For private details or changes, please contact reception directly.',
                          'निजी जानकारी या बदलाव के लिए रिसेप्शन से संपर्क करें।'))
    if room and state.get('pending') and not matches:
        msg = state.pop('pending')
        matches = services.classify(msg.lower(),room)
    if matches and not room:
        state['pending']=msg
        return result(say('What is your demo room number?','आपका डेमो कमरा नंबर क्या है?'))
    if matches:
        state.pop('pending',None)
        with app.database() as db:
            for dept,topic,priority in matches:
                db.execute('INSERT INTO requests(body,room,topic,department,priority) VALUES(?,?,?,?,?)',
                           ('[Public demo] '+msg,room,topic,dept,priority))
        return result(say('Request saved in the demo queue for ', 'डेमो अनुरोध दर्ज हुआ · ')+
                      ', '.join(dict.fromkeys(row[0] for row in matches))+'.')
    state.pop('pending',None)
    draft=state.setdefault('draft',{})
    text=app.cv.norm(msg)
    view={}
    if not re.search(r'\d|deluxe|suite|standard|tomorrow|tonight|today|booking|book |reserve|nights|guests|staff|manager|human|name',m) and not dialogue.unsupported(m):
        text=predict(m) or text
    # Block the simulator's staff-only record correction flow.
    if re.search('name|नाम',text.lower()):
        return result(say('For a name correction please contact reception.','नाम सुधारने के लिए रिसेप्शन से संपर्क करें।'))
    reply=connector.converse(app,text,draft,hi,view)
    if not reply:
        reply=say('I can help with rooms and hotel amenities. Try asking for room rates.',
                  'आप कमरे का किराया या सुविधाएँ पूछ सकते हैं।')
    return result(reply,link=view.get('link')=='/hotel-demo',speech=view.get('speech',reply))
