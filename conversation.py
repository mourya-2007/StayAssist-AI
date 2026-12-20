"""Common English, Hindi and Hinglish front desk phrases."""
import re

WORDS = {
 'कल':'tomorrow','आज':'today','परसों':'day after tomorrow','kal':'tomorrow','aaj':'today','parso':'day after tomorrow',
 'एक':'1','दो':'2','तीन':'3','चार':'4','पाँच':'5','पांच':'5','छह':'6','सात':'7','आठ':'8','नौ':'9','दस':'10',
 'ek':'1','teen':'3','char':'4','chaar':'4','paanch':'5','panch':'5',
 'रात':'nights','रातें':'nights','रातों':'nights','raat':'nights','raatein':'nights','raaton':'nights',
 'मेहमान':'guests','मेहमानों':'guests','लोगों':'guests','लोग':'guests','व्यक्ति':'guests','log':'guests','logon':'guests',
 'कमरा':'room','कमरे':'room','kamra':'room','बुक':'book','डीलक्स':'Deluxe','डिलक्स':'Deluxe','स्टैंडर्ड':'Standard','सुइट':'Suite','सूट':'Suite',
 'बजट':'budget','रुपये':'rupees','रुपए':'rupees','हजार':'thousand','हज़ार':'thousand','hazaar':'thousand','hazar':'thousand',
 'नाश्ता':'breakfast','नाश्ते':'breakfast','nashta':'breakfast','पार्किंग':'parking','वाईफाई':'wifi','पूल':'pool',
 'सोमवार':'monday','मंगलवार':'tuesday','बुधवार':'wednesday','गुरुवार':'thursday','शुक्रवार':'friday','शनिवार':'saturday','रविवार':'sunday',
 'सस्ता':'cheapest','सस्ते':'cheapest','sasta':'cheapest','कीमत':'price','किराया':'price',
}
def norm(text):
    text=text.strip(' ।.!?').translate(str.maketrans('०१२३४५६७८९','0123456789'))
    text=re.sub(r'(?i)^(?:please |कृपया )?(?:मेरा |मेरी |mera |meri )?(?:बुकिंग (?:पर |का |में )?)?(?:नाम|naam) (?:बदलना है|बदलें|बदलो|बदल दो|चेंज करो|badal do|badlo|change karo)$','change my name',text)
    text=re.sub(r'(?i)^(?:बुकिंग|रिजर्वेशन)(?: नंबर)? ', 'booking number ', text)
    text=re.sub(r'(?i)\bdo(?=\s+(?:log|raat|guests?|people|nights?|adults?))','2',text)
    text=re.sub('(?i)(?:प्रति रात|हर रात|per raat|har raat)','per night',text)
    text=re.sub(r'(?i)\b(?:mera naam|मेरा नाम)\s+(.+?)(?: hai| है)?$',r'my name is \1',text)
    text=re.sub(r'(?i)^(?:my name is|नाम) (.+?) (?:kar do|कर दो|बदल दो)$',r'change my name to \1',text)
    if text.lower().startswith(('my name is ','change my name to ')):return text
    for i,w in enumerate('zero one two three four five six seven eight nine ten eleven twelve'.split()):
        text=re.sub(r'(?i)\b'+w+r'(?=\s+thousand)',str(i),text)
    if re.fullmatch(r'(?i)(?:haan|han|हाँ|हां|जी हाँ|ji haan|हाँ कर दो)',text):return 'yes'
    if text.lower() in ('nahi','नहीं','रिसेट'):return 'reset'
    text=re.sub(r'[\w\u0900-\u097f]+',lambda x:WORDS.get(x[0].lower(),x[0]),text)
    return re.sub(r'(?i)\b(\d+)\s*(?:thousand\b|k\b)',r'\g<1>000',text)

def limits(m,d):
    """Apply explicit budget changes. Returns whether the turn concerns a budget."""
    if re.search(r'no budget|remove (?:the )?(?:limit|budget)|any price|ignore (?:the )?budget',m):
        for key in ('limit','scope','strict','cheap'):d.pop(key,None)
        return True
    cheap=bool(re.search(r'\b(?:cheapest|lowest|least expensive|most affordable)\b',m))
    if cheap:d['cheap']=1
    m=re.sub(r'(?<=\d),(?=\d)','',m)
    currency=r'(?:₹|rs\.?|inr)?\s*'
    match=re.search(r'(?:under|below|less than|up to|upto|within|budget(?: of| is|:)?|maximum|max|at most|no more than|तक)\s*'+currency+r'(\d{2,9})\b',m)
    if not match:
        match=re.search(r'(?:₹|inr|rs\.?)\s*(\d{2,9})\b|\b(\d{2,9})\s*(?:rupees|tak|तक|से कम|ke andar|per night|total|ka budget)',m)
    if not match:return cheap
    d['limit']=int(next(x for x in match.groups() if x))
    d['scope']='total' if re.search('total|whole stay|entire stay|in all|कुल|poore stay',m) else 'night'
    d['strict']=int(bool(re.search('under|below|less than|से कम',m)))
    return True

def preferences(m,d):
    if re.search(r'clear (?:my )?preferences|no preferences',m):
        d.pop('wishes',None)
        return True
    found=[]
    for pattern,label in [('quiet|शांत|shaant','Quiet room'),('high(?:er)? floor|ऊपरी मंजिल','High floor'),
                          ('ground floor','Ground floor'),('non[- ]?smoking','Non-smoking'),
                          ('twin beds?','Twin beds'),('king(?: size)? bed','King bed'),('sea view|ocean view','Sea view'),
                          ('accessible room|wheelchair','Accessible room')]:
        if re.search(pattern,m):found.append(label)
    if not found:return False
    old=d.get('wishes','').split(', ') if d.get('wishes') else []
    for pair in [('High floor','Ground floor'),('King bed','Twin beds')]:
        if set(pair)&set(found):old=[x for x in old if x not in pair]
    d['wishes']=', '.join(dict.fromkeys(old+found))
    return True
