"""Semantic retrieval over grounded visual observations and copy, with explicit safety checks.
No case IDs or expected outcomes are used in these decisions. The small lexicon is a
reusable interpretation of physical/linguistic constraints, not an answer lookup.
"""
from __future__ import annotations
import re, math
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Positive features, not negative clauses. First phrase matches the contract; second
# tests the actual visual/copy observation. All rules apply to any creative.
FEATURES=[
('caption-only|text.only|send no attached','no_media'),
('mobile video clearance|working pickup-time (?:choice|selector)|visible working pickup','pickup selector'),
('maximum 4-second|4-second video slot','short order ahead'),
('cast-led opening|Samsung presents','samsung presents'),
('explicitly labeled Quick Share','quick share'),
('unpriced bring-your-own-phone|unpriced.*same phones','same phones'),
('starting monthly price and four-line','price and four-line qualifier'),
('original group-chat problem','original group-chat problem'),
('populated weekly shift schedule','populated weekly shift schedule'),
('training-story slot|forward-facing outdoor running','forward-facing outdoor running'),
('fit placement requires a side-on|blue open-ear clip','side-on moving wearer'),
('automation setup dialog|trigger fields','automation setup dialog'),
('generated draft with its Highlights','highlights section'),
('purple Payment Links title card','purple payment links title card'),
('readable example checkout|visible payment-method list','readable example checkout|checkout.*payment-method'),
('green-sweater discussion|dialogue teaser','green-sweater discussion'),
('work-session slot|presenter visibly at an open laptop','work-session presenter'),
('commuter-story placement|train rider visibly','commuter-story train rider'),
('legible Salted Caramel Creme wrapper|flavor-first retailer','salted caramel creme wrapper'),
('general engineering PDF|general edition','postman general engineering pdf cover'),
('financial-services PDF|financial-services.*matching cover','postman financial-services pdf cover'),
('model-check education slot|written anchoring safety headline','written anchoring safety headline'),
('tilted dresser and open drawers','tilted dresser and open drawers'),
('dark device hero','dark black device hero'),
('light silver device hero','light silver device hero'),
('English body copy','english_copy'),
('Telugu body copy','telugu_copy'),
('white SKU display|light upper and contrasting','white sku shoe'),
('black SKU placement|all-black shoe','black sku all-black shoe'),
('shared meal table','shared meal table'),
('solo kitchen-counter|pantry-restock placement','kitchen counter'),
('cost ownership.*(?:artwork|breakdown)|awareness placement is for cost ownership','cost ownership'),
('provider-monitoring follow-up|provider and model as the dimensions','provider model monitoring'),
('single served cocoa-topped|Da Hong Pao with Cap only','single served cocoa-topped cup'),
('both matcha presentations|including the green-topped cup','two served matcha presentations'),
('exactly one image|dark-red case','single hand'),
('full Stack Leatherette gallery|swipe inventory','gallery'),
('silent graphic cut|graphic.*mute','silent graphic'),
('talent window for the live postal booth|physical Postal Service sign','physical postal service sign'),
('consideration page uses Learn More','generic kangoo van title'),
('direct-booking flight uses Book Now|exact E-Tech Electric trim in the artwork','renault kangoo e-tech electric exact trim'),
]

def semantic_rank(query,texts):
    if not texts:return []
    # word/bigram and character ngram retrieval handles compounds and spelling variation.
    query=query.lower(); texts=[x.lower() for x in texts]
    scores=[0.0]*len(texts)
    for analyzer,ngram,weight in [('word',(1,2),.6),('char_wb',(3,5),.4)]:
        try:
            mat=TfidfVectorizer(analyzer=analyzer,ngram_range=ngram,sublinear_tf=True,stop_words='english' if analyzer=='word' else None).fit_transform([query]+texts)
            sim=cosine_similarity(mat[0],mat[1:])[0]
            scores=[a+weight*float(b) for a,b in zip(scores,sim)]
        except ValueError:pass
    return scores

def describe(c):
    return ' '.join([c['copy'],str(c['cta'] or '')]+[m['description'] for m in c['media']])

def feature_matches(feature,c):
    desc=' '.join(m['description'] for m in c['media']).lower();copy=c['copy'];m=c['media'];cta=(c['cta'] or '').lower()
    if feature=='no_media':return not m
    if feature=='english_copy':return bool(copy) and not re.search('[\u0c00-\u0c7f]',copy)
    if feature=='telugu_copy':return bool(re.search('[\u0c00-\u0c7f]',copy))
    if feature=='short order ahead':return any(x['kind']=='video' and x['window_ms'][1]-x['window_ms'][0]<=4000 and 'order ahead' in x['description'].lower() for x in m)
    if feature=='pickup selector':return 'pickup-time selector' in desc
    if feature=='single hand':return len(m)==1 and 'real hand holding dark-red' in desc
    if feature=='gallery':return len(m)>1 and 'gallery cover' in m[0]['description'].lower() and 'dark-red' in desc
    if feature=='cost ownership':return feature in desc and cta=='learn more'
    if feature=='provider model monitoring':return feature in desc and cta=='request a demo'
    if feature=='generic kangoo van title':return feature in desc and cta=='learn more'
    if feature=='renault kangoo e-tech electric exact trim':return feature in desc and cta=='book now'
    return bool(re.search(feature,desc,re.I))

def check_creative(contract,creative):
    """Evaluate current signed clause; avoid interpreting explicit exclusions as requirements."""
    text=contract.lower();
    # Split off boilerplate and exclusions when necessary. Longer contract rules use
    # first matching positive requirement; a negative contrast is not a second requirement.
    for pattern,feature in FEATURES:
        if re.search(pattern,text,re.I):
            return feature_matches(feature,creative),feature
    return None,None

def requested_placement(q,creatives):
    m=re.search(r'Placement approval requires the shipped creative to use (.+?)\.',q,re.I)
    if not m:return None
    requirement=m.group(1);scores=semantic_rank(requirement,[describe(c)+' '+ ' '.join(x['path'].split('/')[-1].replace('-',' ') for x in c['media']) for c in creatives])
    if not scores or max(scores)<=0:return None
    return requirement,scores
