"""Local conversational rules shared by web chat and telephone enquiries."""
import re
from datetime import date, timedelta

NUMBERS='zero one two three four five six seven eight nine ten eleven twelve'.split()
ALIASES={
    'chaar':'4','saat':'7','nau':'9','kamre':'room','kamron':'room',
    'din':'days','रातो':'nights','raate':'nights','raatein':'nights','raten':'nights',
    'bade':'adults','बड़े':'adults','वयस्क':'adults','bachche':'children','bacche':'children',
    'बच्चे':'children','बच्चों':'children','जने':'guests','gueston':'guests','डिलक्स':'deluxe',
    'रूम':'room','वाईफ़ाई':'wifi','किराये':'price','लोगो':'guests',
    'दिन':'days','शामिल':'included','ब्रेकफास्ट':'breakfast','सुविधाएँ':'facilities',
    'पार्किंग':'parking','नाश्ता':'breakfast','हफ़्ते':'weeks'
}

def normalize(text,step):
    text=text.lower().strip(' ,.!?।')
    text=re.sub(r'\bdo\b(?=\s+(?:guests?|nights?|adults?|children|raat|din|log|people))','2',text)
    text=re.sub(r'\b(?:do|दो) (?=bacche|bachche|बच्चे)','2 ',text)
    text=re.sub(r'\b(?:we are|we.re|hum|हम) do\b','2 guests',text)
    if text=='do' and step in ('guests','nights'):return '2'
    def word(match):
        w=match[0]
        return str(NUMBERS.index(w)) if w in NUMBERS else ALIASES.get(w,w)
    text=re.sub(r'[\w\u0900-\u097f]+',word,text)
    text=re.sub(r'\b(couple|both of us|just us 2)\b','2 guests',text)
    text=re.sub(r'\b(?:just me|only me|solo|by myself)\b','1 guest',text)
    text=re.sub(r'\b(?:tonight|aaj raat)\b','today 1 night',text) if not re.search(r'\d+ nights?',text) else text
    text=re.sub(r'\b(?:an extra|another) night','add 1 night',text)
    text=re.sub(r'\b(?:a|an) night\b','1 night',text)
    text=re.sub(r'\b(?:there (?:are|will be)|we are|we.re|just|for) (\d+)(?=\s*(?:of us|people|adults|guests|nights|kids|children))',r'\1',text)
    text=re.sub(r'\b(?:hum|ham|हम) (\d+)(?!\d)(?!\s+(?:nights?|guests?|adults?|children))',r'\1 guests',text)
    text=re.sub(r'\b(?:for|we are|we.re|there are|party of|make it for) (\d+)(?: please| of us| instead)?$',r'\1 guests',text)
    text=re.sub(r'\b(\d+) (?:more|extra|additional|aur|और) (nights?|guests?)',r'add \1 \2',text)
    text=re.sub(r'\b(?:another|one more|an extra|ek aur) (night|guest)',r'add 1 \1',text)
    text=re.sub(r'\b(?:a|an) day (earlier|later)',r'1 day \1',text)
    text=re.sub(r'\b(\d+) (?:person|persons)\b',r'\1 guests',text)
    if step in ('nights','guests'):
        short=re.fullmatch(r'(?:(?:actually|just|only|make it|make that|about|around)[, ]+)*(\d+)(?:[, ]+(?:please|instead|thanks|hi))?',text)
        if short:return short[1]
    return text

def facts(hotel,m,hi):
    timing=re.search(r'check[ -]?(?:in|out)|arrival time|departure time|चेक|कितने बजे',m)
    facilities=re.search(r'breakfast|facilit|parking|wi[ -]?fi|pool|amenities|nashta|swimming|सुविधा|नाश्त|पार्किंग|वाईफाई',m)
    result=[]
    if timing:
        t=hotel['checkin']
        if hi and t=='Check-in is at 2 PM and checkout is at 11 AM.':
            t='चेक इन दोपहर दो बजे और चेक आउट सुबह ग्यारह बजे है।'
        result.append(t)
    if facilities:
        f=hotel['facilities']
        if hi and f=='Complimentary Wi-Fi, parking, swimming pool and breakfast are included.':
            f='वाई फाई, पार्किंग, स्विमिंग पूल और नाश्ता शामिल हैं।'
        result.append(f)
    return result

def unsupported(m):
    return bool(re.search(r'\b(?:pets?|dogs?|cats?|puppies|visitors?|refund policy|smoking policy|airport shuttle|pet[- ]friendly|pets allowed)\b|पालतू|कुत्त|बिल्ली',m))

def adjust(m,d,explicit):
    """Return a clarification key for ambiguous or impossible corrections."""
    adults=re.search(r'\b(\d+)\s*adults?\b',m)
    kids=re.search(r'\b(\d+)\s*(?:kids?|child(?:ren)?)\b',m)
    if adults and kids:explicit['guests']=int(adults[1])+int(kids[1])
    if re.search(r'\b(?:my (?:wife|husband|partner) and i|me and my (?:wife|husband|partner))\b',m):
        explicit['guests']=2+(int(kids[1]) if kids else 0)
    shift=re.search(r'\b(?:(?:move|shift|push|change) (?:it |arrival |check[ -]?in )?(?:by )?)?(\d+) days? (later|earlier)',m)
    if shift:
        if not d.get('start') or int(shift[1])>365:return 'date'
        changed=date.fromisoformat(d['start'])+timedelta(days=int(shift[1])*(1 if shift[2]=='later' else -1))
        if changed<date.today():return 'date'
        explicit['start']=str(changed)
    for field,unit in [('nights','nights?'),('guests','guests?|people|adults?')]:
        add=re.search(r'\b(?:add|extend|increase|plus|remove|subtract|reduce|minus|shorten)\s+(?:it |my stay |the stay )?(?:by )?(\d+)\s*(?:'+unit+r')\b',m)
        delta=re.search(r'\b(\d+)\s*(?:'+unit+r')\s*(more|less|fewer|extra|aur|बढ़ा|कम)',m)
        if not add and not delta:continue
        if not d.get(field):return field
        direction=-1 if re.search('remove|subtract|reduce|minus|shorten|less|fewer|कम',(add or delta)[0]) else 1
        value=int(d[field])+direction*int((add or delta)[1])
        if not 1<=value<=(365 if field=='nights' else 100):return field
        explicit[field]=str(value) if field=='nights' else value
    if re.fullmatch(r'(?:(?:make it|make that|actually|instead)[, ]+)*\d+',m) and d.get('step') in ('options','handoff'):
        return 'ambiguous'
    return ''
