"""Gói tiếng Anh: không cần từ điển tách từ (từ cách nhau bằng khoảng trắng), nhưng phải xử lý số ít/số nhiều."""
import json, re
from .ba_phan import diem_cum, do_hiem
from .du_lieu import doc_kem
ZIPF = json.loads(doc_kem("thong_dung_en.json"))["zipf"]      # độ thông dụng của từ: 'the' 7.7, 'stack' 4.1

_dt = """use make take give get go come see know think find show become allow help need require provide include contain increase decrease
cause lead result occur happen create produce form begin start end keep let put say tell call refer mean describe define consider explain
work act play run move change remain appear seem look try want ask depend involve apply follow support develop reduce affect influence
determine represent receive send return hold bring build choose compare connect continue control cover divide enter exist expect face
fail fall feel fill grow identify improve indicate join learn leave live lose maintain manage measure meet notice offer open pass pay
perform place prefer prevent protect reach read relate rely remove replace report respond rise select serve set share speak spend stand
stop study suggest suppose tend test treat turn understand visit wait walk watch write discuss examine experience focus locate associate
base combine compose consist convert decide deliver demonstrate design discover display distinguish enable ensure establish evaluate
exceed express extend generate illustrate imagine implement interact introduce invent observe obtain organize participate predict
prepare promote propose prove recognize record release resolve respond retain reveal separate solve specify store suffer surround
transfer transform vary print assign execute""".split()
def _bien(v):
    y = [v + "s", v + "ed", v + "ing", v]
    if v.endswith("e"): y += [v + "d", v[:-1] + "ing"]
    if v.endswith("y"): y += [v[:-1] + "ies", v[:-1] + "ied"]
    if re.search(r"[^aeiou][aeiou][bdgmnprt]$", v): y += [v + v[-1] + "ed", v + v[-1] + "ing"]
    return y
HU_TU = set("""a an the and or but nor so yet if then else when while where whereas because although though since until unless than as at by for
from in into of off on onto out over per to toward towards up upon via with within without about above across after against along among
around before behind below beneath beside besides between beyond despite down during except inside like near next outside past through
throughout under underneath i me my we us our you your he him his she her it its they them their this that these those who whom whose
which what why how there here is are was were be been being am do does did done have has had having can could may might must shall should
will would not no yes also only just even still already always never often sometimes usually generally typically commonly very more most
less least much many few several some any all both each every either neither other others another such same own too quite rather almost
again ever once twice one two three four five six seven eight nine ten first second third last final new old good better best bad worse
worst great large larger largest small smaller big high higher low lower long longer short shorter full whole entire main major minor
important different similar various certain specific particular general possible likely unlikely available able necessary common usual
normal typical simple complex easy difficult hard early late recent current modern single multiple total average real true false right
wrong clear strong weak known unknown called named known given made done seen found went gone came began took taken gave got became
way ways thing things kind kinds type types part parts case cases example examples number numbers amount amounts lot fact facts reason
reasons point points people person someone something anything everything nothing year years day days time times today however therefore
thus hence moreover furthermore instead otherwise additionally finally together away back ago etc et al vs well due based according
regarding including involving using resulting following related compared overall idea ideas term terms word words name names""".split()) \
 | {w for v in _dt for w in _bien(v)} | {"made", "built", "held", "kept", "led", "left", "lost", "met", "paid", "ran", "read", "said", "sent", "set",
    "shown", "sold", "spent", "stood", "taught", "thought", "told", "understood", "written", "wrote", "chosen", "grown", "fell", "felt", "brought"}
HU_TU -= {"stores", "design", "experience", "record", "records", "test", "tests", "study"} - {"study"}

MO_HO = re.compile(r"\b(this|these|those|such|above|below|aforementioned|previous|previously|earlier|latter|former|following|here|chapter|section|module|figure|table|"
                   r"figure \d|table \d)\b|\(\s*[,.)]|\s,|\b(?:in|see|and|by|from)\s*(?:[.)]|$)", re.I)
MO_HO_OK = re.compile(r"\bsuch as\b", re.I)
Y_KIEN = re.compile(r"\b(may|might|perhaps|probably|seems?|appears? to|some (?:people|researchers|scientists|experts)|i|we|you|your|our|us|let['’]s|believed?s?|"
                    r"argued?s?|suggests?|think|maybe|imagine|recall)\b", re.I)
P_DAITU = re.compile(r"^(It|They)\s+(?!(?:is|was|has been|would be|may be|can be) (?:also |very |often |not |quite )*(?:important|possible|impossible|necessary|clear|likely|"
                     r"unlikely|easy|difficult|hard|common|true|estimated|believed|thought|known|said|worth|helpful|useful|essential|critical|crucial|interesting|best|better)\b|"
                     r"(?:seems|appears|turns out|takes)\b)(?=\S)")
_NAY = re.compile(r"^(?:This|These|That|Those|Such an?|Such) (?!is\b|are\b|was\b|were\b|can\b|may\b|will\b|has\b|have\b|means\b|allows\b)(?=[a-z])")
P_MENH_DE = re.compile(r"^(This|That|These|Those) (is|are|was|were|means|can|could|may|might|will|would|has|have|had|does|do|makes?|allows?|leads?|results?|gives?|helps?|"
                       r"happens?|occurs?|includes?|shows?|suggests?|causes?|creates?|enables?|explains?)\b|"
                       r"^(Thus|Therefore|Hence|So|Consequently|As a result|Accordingly|In (?:this|that|these) \w+|Here|Then|At this point|Because of this|For this reason|"
                       r"He|She|His|Her|Their|Its|One|Another|Others|Some|Both|Neither|Each of these|In doing so|After all|If so|By doing)\b")
P_NOI = re.compile(r"^(However|In addition|Additionally|Moreover|Furthermore|Also|Similarly|Likewise|In contrast|On the other hand|Conversely|In fact|Indeed|Generally|"
                   r"In general|Typically|Usually|Often|Specifically|In other words|Nevertheless|Nonetheless|Finally|First|Second|Third|Next|Interestingly|Importantly|"
                   r"Recall that|Note that|Notice that|Remember that|Technically|Basically|Broadly speaking),?\s+")
P_VIDU = re.compile(r"^(For example|For instance|Examples?\b|Consider|Imagine|Suppose|e\.g|Let['’]s|Let us|Think|Say)\b", re.I)
SO_CHU = dict(two=2, three=3, four=4, five=5, six=6, seven=7, eight=8, nine=9, ten=10)
P_BAO_TRUOC = re.compile(r"(\b)(two|three|four|five|six|seven|eight|\d+)\s+[^.,;:]{2,60}$", re.I)
NHAN = {"advantage", "disadvantage", "benefit", "drawback", "definition", "purpose", "feature", "property", "goal",
        "objective", "application", "use", "pro", "con", "syntax", "output", "input", "result", "reason", "cause", "effect", "limitation"}
NHAN_BO = {"note", "example", "summary", "step", "tip", "warning", "remark", "remarks", "caution", "reminder",
           "recap", "overview", "conclusion", "hint", "aside"}
NHAN_TRON = {"output", "input", "result", "answer", "solution"}; NHAN |= NHAN_TRON      # chỉ khi đứng một mình: "input device" vẫn là thuật ngữ
THU_TU = {"first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
          "last", "final", "next", "previous", "former", "latter"}
_NHAN_SO = re.compile(r"^(?:step|note|example|tip|warning|remark|stage|phase|part|rule|case|item|point|section|chapter)\s+(?:\d+|[ivx]+|[a-z])$", re.I)
DINH_TRAI = set()
DINH_PHAI = {
    "thing", "things", "kind", "kinds", "type", "types", "part", "parts", "case", "cases",
    "example", "examples", "number", "numbers", "amount", "amounts", "fact", "facts",
    "reason", "reasons", "point", "points", "way", "ways", "time", "times", "day", "days",
    "year", "years", "term", "terms", "word", "words", "name", "names", "idea", "ideas",
    "people", "person", "system", "systems", "process", "processes", "group", "groups",
}

DN = re.compile(r"^(?:In [^,]{3,60}, |For [^,]{3,40}, )?(?:An? |The |Each |Every )?(?P<x>[^,;:“”\"()]{2,60}?)(?: ?\((?P<g>[^)]{2,60})\))?(?:, or [^,]{2,40},)? "
                r"(?P<v>(?:is|are|refers? to|(?:is|are) defined as|(?:is|are) the (?:term|name) for|means|describes|(?:states?|holds?|asserts?|proposes?)\s+that)\b|(?=(?:occurs? (?:when|if)|involves?)\b))(?:\s+|(?<= ))(?P<y>.+)$")
# định nghĩa nằm giữa câu: "the pinna, which is the visible part of the ear" và "vertigo (a sense of spinning)"
DN_GIUA = [re.compile(r"(?:\b(?:an?|the) )?(?P<x>[A-Za-z][A-Za-z '’\u2010\u2011\u2012–-]{2,45}?), which (?:is|are) (?P<y>(?:an?|the) [^.;]{18,})$"),
           re.compile(r"(?P<x>[A-Za-z][A-Za-z '’\u2010\u2011\u2012–-]{2,45}?) \((?P<y>(?:an?|the) [^()]{12,90})\)")]
DONG_NGHIA = re.compile(
    r"(?P<x>[A-Za-z][A-Za-z '’\u2010\u2011\u2012–-]{2,40})(?:,\s*(?:or|also called|also known as|also termed|also referred to as)(?: an?| the)?|\s*\((?:or|also called|also known as|i\.e\.)(?: an?| the)?)\s+(?P<g>[A-Za-z][A-Za-z '’\u2010\u2011\u2012–-]{2,40}?)(?=[,.;)]|$)",
    re.I,
)
DN2 = re.compile(r"^(?:An? |The )?(?P<x>[^,;:“”\"–—]{2,50}?)(?: ?\((?P<g>[^)]{2,60})\))? ?(?::|–|—| - ) ?(?P<y>[^\d].{18,})$")
_DN2_COLON = re.compile(r"^(?:An? |The )?(?P<x>[^,;:“”\"—]{2,55}?)(?: ?\((?P<g>[^)]{2,60})\))? ?: ?(?P<y>[^\d].{18,})$")
LIET = re.compile(r"^(?P<dau>.{8,90}?\b(?:includes?|consists? of|comprises?|(?:is|are) (?:made up|composed) of))(?::)? (?P<ds>[^.;:()]+)$")
TACH_DS = re.compile(r",\s*(?:and\s+|or\s+)?|\s+and\s+")
KHONG_LA = re.compile(r"\b(there|it|this|that|what|which|who|here|these|those|and|or|but|not|also|only|both|one|some|all|most|many|if|when|because|he|she|they|we|you|i|"
                      r"example|reason|goal|purpose|result|difference|problem|idea|point|question|answer|step|key|how|why|where|then|so|to|of|in|on|for|with|by|from|as|"
                      r"sometimes|often|usually|always|never|rarely|seldom|frequently|occasionally|generally|typically|normally|commonly)$", re.I)
_Y_TOT = re.compile(r"^(an?|the|any|all|those)\b(?! (?:same|most|only|first|second|last|result|good|great|bad|little|lot|few|bit|key|main|best|reason|case|example)\b)", re.I)
_Y_QH = re.compile(r"^(?:[a-z-]+ ){1,7}?(?:(?<!\bso )(?<!\bsuch )(?<!\border )(that|which|who|whose|where|by which|in which)|used\s+(?:to|for|in|by))\b", re.I)
Y_XAU = re.compile(r"^(not|no|very|more|most|less|also|often|usually|always|never|called|known|used|made|found|based|likely|able|important|necessary|possible|responsible|"
                   r"similar|different|in|on|at|by|for|from|to|of|with|as|when|where|because|how|why|that|what|there|it|its|this|these|only|just|now|still|being|going|shown|"
                   r"given|said|located|composed|divided|due|part of|one of|an example|examples|about|among|both|either|so|too|all of|many|some|several|two|three|an important|a type of$|"
                   r"between|inside|outside|above|below|under|beneath|beside|behind|near|around|within|without|across|through|throughout|along|beyond|toward|towards|into|onto|upon|"
                   r"if|unless|whenever|provided|assuming|in case|(?:one|an?|another)\s+(?:[a-z]+\s+)?way\s+(?:to|of))\b", re.I)
_ED_ING = re.compile(r"^\w+(?:ed|ing)\b", re.I)
Y_XAU2 = re.compile(r"^(in addition|most|usually|all|many|for example|see|please|you|we|if|when|unless|whenever|provided|assuming|the following)\b", re.I)
GOI = re.compile(
    r"\b(?:called|known as|referred to as|termed)(?: an?| the)? (?P<x>[^,;:.()“”\"]{2,45}?)(?: ?\((?P<g>[^)]{2,60})\))?"
    r"(?=$|[,;.]|\s+(?:located|found|situated|positioned|embedded|enclosed|surrounded|composed|formed|derived|produced|generated|attached|connected|made|built|used|stored|divided|associated|related|linked|bound|held|taken|given|known|seen|shown|written|containing|carrying|lining|covering|connecting|regulating|preventing|enclosing|supporting)\s+(?:in|on|at|by|to|for|from|of|with|into|onto|within|under|above|below|between|among|around|near|through|across|during|as|the|an?)\b"
    r"| because\b| and\b| or\b| when\b| which\b| that\b| is\b| are\b| in\b| by\b| to\b| for\b| on\b| from\b| where\b| who\b| have\b| has\b| can\b)"
)
GLOSS = re.compile(r"(?P<x>[A-Za-z][^,;:.()“”\"]{1,60}?) ?\((?P<g>[A-Z]{2,6}s?)\)")
NAM = re.compile(r"(?<![\w-])in (1\d{3}|20\d{2})(?![\d-])", re.I)
BO_MAO_TU = re.compile(r"^(?:an?|the) ", re.I)
BO_DAU = re.compile(r"^(an?|the|any|type of|kind of|form of|set of) ")
BO_CHU_NGU = re.compile(r"^(an?|the|each|every|in [^,]{3,40},) ")
MO_CUOI = re.compile(r"\bat that time\b", re.I)
BO_THAY = re.compile(r"^(This|These|That|Those|Such an?|Such|It|They) ")
HOI = {"dn": "Which term matches this description: “{}”?", "la": "What does “{}” mean?", "ke": "List all {}: {}...", "nhan": "{} – {}?"}
NGUONG_DN = 0.0                                                    # 'class', 'object' là từ thông dụng, nhưng đã được định nghĩa thì vẫn nhận

_GIU = {"series", "species", "analysis", "basis", "lens", "gas", "bus", "bias", "process", "class", "access", "status", "virus", "focus", "axis", "news", "diabetes", "always"}
def _so_it_ses(w):
    """"viruses" -> "virus", "hypotheses" -> "hypothesis", "diseases" -> "disease": dạng nào thông dụng hơn; đều lạ thì theo đuôi từ."""
    goc = w[:-2]; dang = [w[:-1]] * (w != "theses")                      # "these" không phải số ít của "theses"
    if goc in _GIU or (goc.endswith("us") and len(goc) > 2): dang.append(goc)
    if re.search(r"(?:[aeiou]s|ys)$", goc): dang.append(goc + "is")
    biet = [x for x in dang if x in ZIPF]
    if biet: return max(biet, key=ZIPF.get)
    return goc + "is" if re.search(r"(?:thes|stas|lys)$", goc) else w[:-1]
DUOI_DONG_TU = frozenset()
DUNG_NHU_DONG_TU = r"(?i)\b(?:can|will|must|may|might|could|would|should|cannot|they|(?:do|does|did)(?: not|n['’]t)) (?:also |then |often |usually )?{}\b"      # "they dissociate"
def so_it(w):
    if len(w) < 4 or w in _GIU or w.endswith(("'s", "’s", "'", "’")) or re.search(r"(ss|us|is|ics|ous)$", w): return w
    if w.endswith("ies") and len(w) > 4: return w[:-3] + "y"
    if re.search(r"(sses|xes|ches|shes|zzes)$", w): return w[:-2]
    if w.endswith("ses") and len(w) > 4: return _so_it_ses(w)
    return w[:-1] if w.endswith("s") else w
def dang_goc(t):
    w = t.split()
    if len(w) > 3 and w[-3:-1] == ["of", "the"]: return t                 # "tragedy of the commons" là tên trọn vẹn
    return " ".join(w[:-1] + [so_it(w[-1])]) if w else t
_HYPHENS = ("-", "–", "\u2010", "\u2011", "\u2012")
_EN_SO_DEM = {
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
    "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
    "hundred", "thousand", "million", "billion", "dozen", "couple", "pair", "half", "quarter",
    "several", "many", "few",
}
_EN_COUNT_OF = {"number", "count", "amount", "total", "pair", "couple", "dozen", "hundreds", "thousands", "millions"}

def _dau_so_dem(ws):
    return bool(ws) and (
        ws[0][0].isdigit()
        or ws[0] in _EN_SO_DEM
        or (len(ws) >= 2 and ws[0] in _EN_COUNT_OF and ws[1] == "of")
    )

def mau(t):
    w = t.split(); c = w[-1]
    if c.endswith("y") and len(c) > 2: c = re.escape(c[:-1]) + "(?:y|ies)"
    elif c.endswith("sis"): c = re.escape(c[:-2]) + "(?:is|es)"
    else: c = re.escape(c) + "(?:es|s)?"
    pat = " ".join([re.escape(x) for x in w[:-1]] + [c])
    return re.sub(r"(?:\\ )?(?:\\?[-–\u2010\u2011\u2012])(?:\\ )?", lambda _: r"\s*[-–\u2010\u2011\u2012]\s*", pat)
def chuan(s): return dang_goc(re.sub(r"^(an?|the|each|every|like|as|by|of|in|with|called|known as|include|includes|and|or|from) ", "", re.sub(r"\s+", " ", s).strip(" .,;:“”\"'‘’").lower()))
TOKEN = re.compile(r"\d+(?:[.,]\d+)*%?|_*[A-Za-zÀ-ÿ0-9]+(?:_[A-Za-zÀ-ÿ0-9]+)+_*|_[A-Za-zÀ-ÿ0-9_]+|[A-Za-zÀ-ÿ]+(?:[-–\u2010\u2011\u2012'’/][A-Za-zÀ-ÿ]+)*|_+|[^\w\s]")
def tach(s): return TOKEN.findall(s)
def am_tiet(s): return [so_it(x) for x in re.findall(r"[a-zà-ÿ0-9]+", s.lower())]
def hiem(w): return do_hiem(max(ZIPF.get(w, 2.5), ZIPF.get(so_it(w), 2.5)), 5.2, 2.2)
_EN_NON_NOUN_ED = {
    "speed", "need", "feed", "seed", "weed", "bleed", "breed", "creed", "deed", "reed",
    "steed", "heed", "exceed", "proceed", "succeed", "hundred", "red", "bed",
    "shed", "sled", "wed", "biped", "quadruped", "infrared", "thoroughbred", "watershed", "bloodshed",
}

def _la_phan_tu_sau(w):
    """True when token is a past participle rather than a head noun."""
    return w in _EN_PART_IRR or (len(w) >= 4 and w.endswith("ed") and w not in _EN_NON_NOUN_ED)

def danh_tu(ws):
    return 1 <= len(ws) <= 4 and all(w[0].isalpha() and "_" not in w and w not in HU_TU and len(w) > 1 for w in ws) and not any(w.endswith("ly") for w in ws) \
        and not _dau_so_dem(ws) \
        and not ws[-1].endswith(("'s", "’s", "'", "’")) \
        and not re.search(r"(ed|ing)$", ws[0] if len(ws) > 1 and ws[0] not in ZIPF else "") \
        and not (len(ws) >= 2 and _la_phan_tu_sau(ws[-1]))
HU_CHUC = set("""a an the and or but nor so yet if then else when while where whereas because although though since until unless than as at by for from in into of off on onto out
over per to toward up upon via with within without about above across after against along among around before behind below between beyond during i me my we us our you your
he him his she her it its they them their this that these those who whom whose which what why how there here is are was were be been being am do does did have has had can could
may might must shall should will would not no also only just even most more many some any all each every both one another other such same""".split())
def la_nhan_mo_dau(t):
    """Labels opening a remark, summary, step, or ordinal item are not terms."""
    w = [so_it(x) for x in t.split()]
    return t in NHAN_BO or bool(_NHAN_SO.match(t)) or (bool(w) and (w[0] in NHAN_BO or w[0] in THU_TU))

def danh_tu_rong(ws):
    """Tên khái niệm nằm ở vị trí được định nghĩa: cho phép 'of the'/'and'/'-' ở giữa và từ chung như 'public good', 'theory of ...'."""
    if not 1 <= len(ws) <= 9 or not all((w[0].isalpha() and "_" not in w) or w in _HYPHENS for w in ws): return False
    if not ws[0][0].isalpha() or not ws[-1][0].isalpha() or ws[-1].endswith("ly") or ws[-1].endswith(("'s", "’s", "'", "’")): return False
    if any(w in _EN_ADV_FREQ for w in ws) or ws[-1] + "s" in _EN_ADV_FREQ: return False
    if _dau_so_dem(ws) or ws[0] in THU_TU or ws[0] in NHAN_BO or so_it(ws[0]) in NHAN_BO: return False
    if len(ws) == 1: return ws[0] not in HU_TU and len(ws[0]) > 2
    if _la_phan_tu_sau(ws[-1]) or any(_la_phan_tu_sau(ws[i]) for i in range(1, len(ws) - 1) if ws[i + 1] in ("of", "to", "for", "and", "or")):
        return False
    for i, w in enumerate(ws):
        if w in _HYPHENS:
            if i == 0 or i == len(ws) - 1 or ws[i - 1] in HU_CHUC or ws[i + 1] in HU_CHUC:
                return False
            continue
        if w in HU_CHUC:
            if w in ("of", "and", "or", "to", "for") and 0 < i < len(ws) - 1:
                continue
            if w == "the" and 1 <= i < len(ws) - 1 and ws[i - 1] in ("of", "in", "for", "to", "on", "by", "at", "from", "into"):
                continue
            return False
    return any(w[0].isalpha() and w not in HU_TU for w in ws)
def lap(f, d, n): return (f >= 4 and d >= (.62 if n == 1 else .5)) or (n >= 2 and f >= 2 and d >= .85)
def dac_trung(cum):
    ws = cum.split()
    if not danh_tu(ws): return .5 if danh_tu_rong(ws) and len(ws) > 1 else 0.0
    return diem_cum([hiem(w) for w in ws])
_EN_AUX_FINITE = {"is", "are", "was", "were", "has", "have", "had", "can", "could", "will", "would",
                  "shall", "should", "must", "may", "might", "do", "does", "did"}
_EN_LINK_FINITE = {"remain", "remains", "remained", "become", "becomes", "became",
                   "seem", "seems", "seemed", "appear", "appears", "appeared"}
_EN_VERBS_3SG = {w for v in _dt for w in _bien(v) if w.endswith("s") and w not in {
    "uses", "makes", "takes", "gives", "works", "acts", "plays", "runs", "moves", "changes",
    "looks", "tries", "calls", "means", "leads", "states", "results", "faces", "falls", "feels",
    "passes", "places", "reports", "returns", "sets", "shares", "shows", "stands", "starts",
    "stops", "studies", "turns", "visits", "waits", "walks", "watches", "controls", "covers",
    "displays", "focuses", "measures", "offers", "processes", "stores", "tests", "records",
    "designs", "experiences", "transfers", "transforms"}}
_EN_DET = {"a", "an", "the", "this", "that", "these", "those", "its", "their", "his", "her",
           "my", "our", "your", "each", "every", "some", "any", "no", "many", "few", "several",
           "another", "such"}
_EN_PREP_CONJ = {"in", "on", "at", "to", "for", "from", "by", "with", "of", "as", "into", "onto",
                 "upon", "through", "throughout", "during", "under", "beneath", "below", "above",
                 "over", "between", "among", "along", "across", "against", "within", "without", "before",
                 "after", "around", "about", "via", "per", "toward", "towards", "near", "beside",
                 "besides", "beyond", "despite", "except", "inside", "outside", "past", "behind",
                 "until", "till", "than", "like", "unlike", "versus", "vs", "and", "or", "nor",
                 "but", "all", "both", "half", "such", "quite", "rather", "what", "not", "no",
                 "only", "just", "even", "also", "especially", "mainly", "mostly", "notably",
                 "particularly", "specifically", "primarily", "generally", "typically", "usually",
                 "often", "sometimes", "nearly", "almost", "roughly", "approximately", "including",
                 "excluding", "regarding", "concerning", "following", "using", "given", "called",
                 "named", "termed", "labeled", "denoted", "considered", "known", "made", "born",
                 "due", "according", "based"}
_EN_ADV_FREQ = {"often", "always", "never", "seldom", "rarely", "usually", "normally", "typically",
                "frequently", "generally", "sometimes", "occasionally"}
_EN_PART_IRR = {"seen", "found", "made", "built", "held", "kept", "sent", "taken", "given", "known",
                "shown", "written", "done", "drawn", "chosen", "broken", "spoken", "driven", "hidden",
                "stolen", "lost", "met", "paid", "sold", "told", "thought", "taught", "brought",
                "caught", "fought", "worn", "torn", "borne", "grown", "thrown", "blown", "flown"}
_EN_NON_ED = {"speed", "need", "feed", "seed", "weed", "bleed", "breed", "creed", "deed", "reed",
              "steed", "heed", "indeed", "exceed", "proceed", "succeed", "hundred", "red", "bed",
              "shed", "sled", "wed", "wicked", "sacred", "naked", "beloved", "ragged", "jagged",
              "crooked", "alleged", "advanced", "related", "detailed", "limited", "fixed",
              "balanced", "defined", "shared", "connected", "sorted", "weighted", "directed",
              "linked", "stored", "closed", "mixed", "required", "expected", "observed", "proposed",
              "measured", "estimated", "combined", "extended", "modified"}
_EN_ADV_STOP = {"earlier", "later", "here", "there", "together", "away", "back", "out", "up", "down",
                "off", "apart", "well", "first", "once", "twice", "worldwide", "locally", "yesterday",
                "today", "inward", "outward", "upward", "downward", "forward", "backward", "sideways",
                "often", "always", "never", "usually", "normally", "typically", "recently"}
_EN_NUM = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"}
_EN_QH_CAT = re.compile(
    r"(?<=\S)\s+(?:that|which|who|whom|whose|where|when|while|because|although|though|since|until|unless|whereas|how|why|whether)\b",
    re.I,
)
_EN_MO_DAU_DN = re.compile(r"^(?:is|are|was|were|means|refers|occurs|involves|describes|represents)\b", re.I)
_EN_TRANG_TU_DAU = {
    "today", "yesterday", "tomorrow", "now", "then", "here", "there", "however", "therefore",
    "meanwhile", "moreover", "furthermore", "instead", "otherwise", "initially", "finally",
    "recently", "overall", "also", "perhaps", "maybe", "probably",
} | _EN_ADV_FREQ

_EN_SUB_STOP = {"before", "after", "when", "while", "until", "once", "since", "because", "although", "though", "unless", "where", "that", "which", "as", "than"}

def _la_menh_de_quan_he_rut_gon(toks, raw):
    """True when toks starts with a head noun directly followed by an omitted-that/which relative clause and no second finite verb."""
    if len(toks) < 4 or toks[0] in _EN_TRANG_TU_DAU or "," in toks or ";" in toks:
        return False
    p = 1 if toks[0] in {"a", "an", "the"} else 0
    if p >= len(toks) - 2:
        return False
    head_end = None
    for h in (p, p + 1):
        if h >= len(toks) - 2:
            break
        hw = toks[h]
        if (
            not hw[0].isalpha()
            or hw in _EN_AUX_FINITE
            or hw in _EN_LINK_FINITE
            or hw in _EN_PREP_CONJ
            or hw in _EN_DET
            or hw in _EN_PRON_OBJ
            or (h > p and (hw in _EN_VERBS_3SG or (len(hw) >= 4 and hw.endswith("ed") and hw not in _EN_NON_ED)))
        ):
            break
        r = h + 1
        if toks[r] in {"it", "they", "we", "you", "he", "she", "one"}:
            head_end = h
            break
        if toks[r] in _EN_DET:
            head_end = h
            break
    if head_end is None:
        return False
    r = head_end + 1
    if toks[r] in {"it", "they", "we", "you", "he", "she", "one"}:
        s_end = r + 1
    else:
        s_end = r + 1
        while s_end < len(toks) and s_end <= r + 3:
            tw = toks[s_end]
            if (
                not tw[0].isalpha()
                or tw in _EN_AUX_FINITE
                or tw in _EN_LINK_FINITE
                or tw in _EN_VERBS_3SG
                or (tw.endswith("s") and tw not in _GIU and not re.search(r"(ss|us|is|ics|ous)$", tw))
                or (len(tw) >= 4 and tw.endswith("ed") and tw not in _EN_NON_ED)
            ):
                break
            s_end += 1
        if s_end == r + 1 or s_end >= len(toks):
            return False
    if s_end >= len(toks):
        return False
    vw = toks[s_end]
    is_verb = (
        vw in _EN_AUX_FINITE
        or vw in _EN_LINK_FINITE
        or vw in _EN_VERBS_3SG
        or vw in _EN_NON_ED
        or (len(vw) >= 4 and vw.endswith("ed"))
        or (vw.endswith("s") and vw not in _GIU and not re.search(r"(ss|us|is|ics|ous)$", vw))
    )
    if not is_verb:
        return False
    for k in range(s_end + 1, len(toks)):
        w = toks[k]
        if w in _EN_SUB_STOP:
            break
        if not w[0].isalpha():
            continue
        prev = toks[k - 1]
        if prev == "to":
            continue
        if w in _EN_AUX_FINITE or w in _EN_LINK_FINITE or w in _EN_VERBS_3SG:
            return False
        if len(w) >= 4 and w.endswith("ed") and w not in _EN_NON_ED and prev not in _EN_DET and prev not in _EN_PREP_CONJ:
            return False
    return True

def _co_menh_de_chinh(s):
    """True when the main clause of s has its own subject and a finite verb."""
    if _EN_MO_DAU_DN.match(s):
        return False
    dau = _EN_QH_CAT.split(s, 1)[0]
    raw = re.findall(r"[A-Za-z0-9'’-]+|[,;():]", dau)
    toks = [t.lower() for t in raw]
    if _la_menh_de_quan_he_rut_gon(toks, raw):
        return False
    for i, w in enumerate(toks):
        if i == 0 or not w[0].isalpha():
            continue
        prev = toks[i - 1]
        prev2 = toks[i - 2] if i >= 2 else ""
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        sau_to = prev == "to" or prev2 == "to" or (prev2 in ("and", "or") and "to" in toks[:i - 1])
        prev_mo = prev in _EN_DET or prev in _EN_PREP_CONJ or prev in _EN_NUM or prev.isdigit() or prev in ",;():" or prev.endswith("ing")
        if w in _EN_AUX_FINITE:
            if prev == "to" or (raw[i] == "May" and prev in _EN_PREP_CONJ) or (w in ("can", "will") and prev in _EN_DET):
                continue
            return True
        if w in _EN_LINK_FINITE and prev != "to" and not prev_mo:
            return True
        if i >= 2 and w in _EN_DET and prev not in _EN_PREP_CONJ and not prev.endswith("ing") and not prev.endswith("ly") and prev not in ",;():" and not sau_to:
            return True
        if w in (_EN_VERBS_3SG | {"emerges"}) and not prev_mo and prev != "to":
            if nxt and nxt not in _EN_PREP_CONJ and nxt not in ",;():":
                return True
            if (nxt or dau != s) and w in {
                "refers", "consists", "depends", "occurs", "applies", "relies", "responds",
                "belongs", "corresponds", "reacts", "converges", "diverges", "interacts",
                "originates", "arises", "emerges", "exists", "happens", "persists", "differs", "varies",
            }:
                return True
        if prev in _EN_ADV_FREQ and not w.endswith(("ed", "ing")) and w not in _EN_PART_IRR and w not in _EN_PREP_CONJ and nxt and nxt not in _EN_PREP_CONJ and nxt not in ",;():":
            return True
        if prev.endswith("s") and prev not in _GIU and w not in _EN_DET | _EN_PREP_CONJ | _EN_ADV_STOP and not w.endswith(("s", "ed", "ing", "ly")) and nxt in {
            "away", "out", "up", "down", "off", "back", "apart", "together", "forward", "backward", "inward", "outward",
        }:
            return True
        if len(w) >= 4 and w.endswith("ed") and w not in _EN_NON_ED and not re.match(r"^un[a-z]{3,}ed$", w) and not prev_mo and prev != "to":
            if nxt and nxt not in _EN_PREP_CONJ and nxt not in _EN_ADV_STOP and not nxt.endswith("ly") and nxt not in ",;():":
                return True
    return False

def _y_cau_khac(y):
    """True when Y in X: Y is an independent clause about another subject rather than a definition of X."""
    return _co_menh_de_chinh(y)

_Y_SO_SANH = re.compile(
    r"^(?:(?:an?|the)\s+(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|\d+(?:st|nd|rd|th))|"
    r"the\s+(?:only|sole|single|most|least|best|worst|largest|smallest|highest|lowest|longest|shortest|fastest|slowest|"
    r"oldest|newest|earliest|latest|greatest|strongest|weakest|simplest|easiest|hardest|closest|widest|deepest|nearest|"
    r"heaviest|lightest|commonest))\b",
    re.I,
)
_EN_MUC_DO = re.compile(r"^(?:an?|the)\s+(?:very|quite|rather|extremely|fairly|pretty|really|highly|too|so)\b", re.I)
_EN_DAC_TRUNG = re.compile(
    r"\b(?:that|which|who|whom|whose|where|when|of|for|to|with|from|by|in|on|at|into|through|between|among|"
    r"against|within|without|during|under|above|below|around|across|upon|via)\b|[:,;]|\b[a-z]{3,}(?:ing|ed)\b",
    re.I,
)
_EN_MENH_DE_PHAY = re.compile(r"^(?:and |or |then |finally )?(?:the|an?|each|every|it|they|you|we)\s+[a-z]+", re.I)
_EN_NOI_PHAY = re.compile(r"^(?:and|or|then|finally)\s+", re.I)

def _chuoi_menh_de_en(y):
    ve = [p.strip() for p in re.split(r"[,;]", y) if p.strip()]
    if len(ve) < 2:
        return False
    hop = [p for p in ve if _EN_MENH_DE_PHAY.match(p) and len(p.split()) >= 4]
    return len(hop) >= 2 and any(_co_menh_de_chinh(_EN_NOI_PHAY.sub("", p)) for p in hop)

_Y_TRANG_TU_KE = re.compile(
    r"^(?:actually|basically|essentially|simply|merely|really|truly|literally|strictly|carefully|"
    r"tightly|closely|heavily|largely|mostly|mainly|primarily|widely|commonly|frequently|"
    r"typically|generally|usually|normally|often|always|never|only|just|also|even|still|already)\b",
    re.I,
)
_Y_DONG_TU_KE = re.compile(
    r"^(?:states?|asserts?|proposes?|suggests?|holds?|claims?|argues?|explains?|shows?|"
    r"demonstrates?|indicates?|implies?|predicts?|notes?|mentions?|reports?)\s+that\b",
    re.I,
)
_Y_ADV_PHAN_TU = re.compile(r"^[a-z]+ly\s+(?:an?|the|[a-z]+(?:ed|ing))\b", re.I)
_Y_NHAN_XET = re.compile(
    r"^(?:an?|the)\s+(?:[a-z-]+\s+)?(?:threat|danger|risk|hazard|problem|issue|challenge|obstacle|barrier|"
    r"advantage|disadvantage|benefit|drawback|strength|weakness|limitation|concern|factor|"
    r"mistake|error|burden|asset|priority)\b",
    re.I,
)
_Y_DAC_TRUNG_NHAN_XET = re.compile(
    r"\b(?:that|which|who|whom|whose|where|when|in which|by which|whereby)\b|"
    r"\b(?:used|designed|intended|made|built|formed|created)\s+(?:to|for|by|from)\b",
    re.I,
)
_Y_DANH_GIA_MO_HO = re.compile(
    r"^(?:an?|the)\s+[a-z]+\s+(?:particularly|especially|mainly|mostly|primarily|largely|chiefly)\s+(?:to|for|in|on|against|among)\b",
    re.I,
)

_Y_KHEN = re.compile(r"^(?:an?|the)\s+(?:very |more |most )?(?:common|major|critical|crucial|vital|key|essential|useful|valuable|powerful|popular|famous|significant|central)\b", re.I)
_Y_KE_THEM = re.compile(r",?\s(?:but|yet|although|though)\s(?:(?:we|you|they|he|she|it|people)\b|[A-Z][a-z]+ (?:never|did|has|had)\b)")

_Y_VIEC_NO_LAM = re.compile(r"^(?:an?|the)(?:\s+(?!(?:for|of|in|to|with|and|along|on|by)\b)[\w-]+){2,4}?\s+(?!during\b|including\b|morning\b)\w{3,}ing\s+\w", re.I)      # "a crucial coating keeping the ink ..."

def _dn_xau_en(y, v=""):
    y = y.strip()
    if re.match(r"(?:another|the other|the others?|yet another|a further|an additional)\b", y, re.I): return True      # đếm tiếp từ câu trước
    if _Y_KE_THEM.search(y) or (_Y_KHEN.match(y) and not _Y_DAC_TRUNG_NHAN_XET.search(y) and not _Y_VIEC_NO_LAM.match(y)): return True      # khen chê hay kể chuyện, không nêu đặc điểm
    if (Y_XAU.match(y) or _Y_SO_SANH.match(y) or _chuoi_menh_de_en(y)
            or _Y_TRANG_TU_KE.match(y) or _Y_DONG_TU_KE.match(y) or _Y_ADV_PHAN_TU.match(y)):
        return True
    if (_Y_NHAN_XET.match(y) or _Y_DANH_GIA_MO_HO.match(y)) and not _Y_DAC_TRUNG_NHAN_XET.search(y):
        return True
    if v in ("is", "are"):
        if _EN_MUC_DO.match(y) and not _Y_QH.search(y) and not re.search(r",\s*(?:which|that|who|where)\b", y, re.I):
            return True
        if not _EN_DAC_TRUNG.search(y):
            return True
    return False

_EN_DT_BASE = set(_dt) - {"use", "make", "take", "give", "work", "act", "play", "run", "move", "change", "look", "try", "call", "mean", "lead", "face", "fall", "feel", "pass", "place", "report", "return", "set", "share", "show", "stand", "start", "stop", "study", "turn", "control", "cover", "display", "focus", "measure", "offer", "store", "test", "design", "experience", "transfer", "transform", "divide"}
_EN_PURE_VERBS = set(_dt) | {v + "s" for v in _dt} | {v + "es" for v in _dt if v.endswith(("s", "x", "z", "ch", "sh", "o"))} | {
    "inspect", "inspects", "regulate", "regulates", "govern", "governs", "monitor", "monitors",
    "verify", "verifies", "split", "splits", "carry", "carries", "send", "sends",
}
_EN_DT_3SG = {v + "s" for v in _dt} | {v + "es" for v in _dt if v.endswith(("s", "x", "z", "ch", "sh", "o"))}
_EN_PLURAL_MOD = {"systems", "operations", "records"}
_EN_HOMOGRAPH_NOUNS = set(_dt) & {
    "control", "process", "study", "test", "design", "record", "store", "change", "work", "form",
    "use", "transfer", "measure", "support", "limit", "order", "force", "cause", "result",
    "report", "return", "set", "share", "show", "place", "state", "cover", "focus", "display",
    "transform", "need", "help", "move", "act", "play", "run", "divide",
}
_EN_WH_SUB = {"what", "who", "whom", "whose", "which", "where", "when", "why", "how", "if", "whether", "that", "because", "although", "while", "since"}

def la_danh_tu_sau(w, lw, i, n):
    """True when the token immediately after w[i:i+n] is acting as a head noun rather than a verb."""
    if i + n >= len(lw):
        return False
    sau = lw[i + n]
    if sau not in _EN_HOMOGRAPH_NOUNS:
        return False
    truoc = lw[i - 1] if i else ""
    sau2 = lw[i + n + 1] if i + n + 1 < len(lw) else "."
    last_tok = lw[i + n - 1]
    if truoc in _EN_MODAL_AUX or truoc == "to":
        return False
    if not last_tok.endswith("s") and last_tok not in {"people", "men", "women", "children", "bacteria", "fungi", "data"}:
        return True
    if truoc in _EN_DET or sau2 in _EN_AUX_FINITE or sau2 in _EN_LINK_FINITE or sau2 in _EN_VERBS_3SG or sau2 in _EN_PREP_CONJ or sau2 in ",.;:()":
        return True
    return False

def _x_la_menh_de(x):
    """True when the left-hand subject X is itself a clause containing a finite verb."""
    if _co_menh_de_chinh(x):
        return True
    raw = [t for t in tach(x) if t[0].isalpha()]
    toks = [t.lower() for t in raw]
    if len(toks) < 2:
        return False
    if toks[0] in _EN_WH_SUB or any(t in {"that", "which", "who", "whom", "whose", "where", "when"} for t in toks[1:]):       # "the war that began" is no term
        return True
    if sum(t[0].isupper() for t in raw) >= 2:
        return False
    for i in range(1, len(toks) - 1):
        w = toks[i]
        if w in _EN_AUX_FINITE or w in _EN_LINK_FINITE or w in _EN_VERBS_3SG:
            return True
        if raw[i].islower() and w in _EN_DT_3SG and w not in _EN_PLURAL_MOD and not re.search(r"(ss|us|is|ics|ous)$", w):
            return True
        if raw[i].islower() and w in _EN_PURE_VERBS and toks[i - 1] not in _EN_DET and toks[i - 1] not in _EN_PREP_CONJ:
            return True
    if (
        len(toks) >= 3
        and raw[0].islower()
        and toks[0].endswith("s")
        and toks[0] not in _GIU
        and not re.search(r"(ss|us|is|ics|ous)$", toks[0])
        and toks[0] not in {"this", "its", "his", "as"}
        and raw[1].islower()
        and toks[1] not in {"and", "or", "of", "in", "for", "to", "on", "by", "with"}
        and not toks[1].endswith(("ing", "ed", "tion", "sion", "ment", "ness", "ity", "ship", "ance", "ence", "al", "ic", "ous", "ive", "ary", "ory", "ly", "s"))
    ):
        return True
    return False

_EN_CHIA_VE_Y = re.compile(r"\s*,\s*(?:and|but|while|whereas|yet)\s+|\s+(?:and|but|while|whereas|yet)\s+|\s*[,;]\s+", re.I)
_EN_TIEP_PHU = re.compile(
    r"^(?:which|who|whom|whose|where|when|while|whereas|that|what|how|why|whether|if|unless|because|although|though|since|until|as|than|"
    r"even if|even though|even when|and|or|but|nor|yet|so|not|of|in|on|at|to|for|from|by|with|into|onto|upon|through|throughout|during|"
    r"under|beneath|below|above|over|between|among|across|against|within|without|before|after|around|about|via|per|toward|towards|near|"
    r"beside|besides|beyond|despite|except|inside|outside|behind|like|unlike|versus|vs|is|are|was|were|has|have|had|can|could|will|would|"
    r"may|might|must|shall|should|do|does|did|remain|remains|become|becomes|seem|seems|appear|appears|"
    r"such as|for example|for instance|especially|typically|particularly|mainly|mostly|notably|specifically|primarily|generally|usually|often|"
    r"including|excluding|called|known as|named|termed|meaning|regarding|concerning|following|using|given|due to|according to|based on|"
    r"composed of|made up of|located|found|used|a type of|a kind of|a form of)\b",
    re.I,
)
_EN_CLAUSE_STOP = re.compile(r"[,;—–]|\s+(?:which|who|whom|whose|where|when|while|whereas|because|although|though|since|until|unless|whether|if|as|than)\b|(?<!^)\s+that\b", re.I)
_EN_TR_CAT_XAU = (
    _EN_PREP_CONJ | _EN_DET | _EN_AUX_FINITE | _EN_SUB_STOP
    | {"who", "whom", "whose", "where", "when", "while", "whereas", "why", "how", "whether", "and", "or", "nor", "but", "yet", "so", "up", "out", "off", "down", "away"}
)
_EN_NOI_DS_TRUOC = re.compile(r"\b(?:made up of|composed of|consisting of|a mixture of|a combination of|a series of|a group of|a list of|with|from|by|between|among|including|excluding|like|such as)\s+(?:[A-Za-z0-9'’-]+\s+){0,3}[A-Za-z0-9'’-]+$", re.I)

_EN_ADV_DAU_VP = _EN_ADV_FREQ | {
    "also", "then", "still", "even", "only", "just", "already", "soon", "now",
    "thereby", "thus", "hence", "further",
}
_EN_LY_NOUN_ADJ = {
    "family", "supply", "reply", "assembly", "jelly", "belly", "ally", "monopoly", "anomaly",
    "butterfly", "poly", "italy", "july", "early", "daily", "weekly", "monthly", "yearly",
    "friendly", "likely", "lively", "deadly", "costly", "timely", "orderly", "bodily",
    "earthly", "elderly", "silly", "ugly", "lonely", "lovely",
}

def _la_dong_tu_dau_en(w):
    return (
        w in _EN_VERBS_3SG
        or w in _EN_AUX_FINITE
        or w in _EN_LINK_FINITE
        or w in _EN_DT_BASE
        or (len(w) >= 4 and w.endswith(("s", "ed")) and w not in _GIU and w not in _EN_NON_ED and not re.search(r"(ss|us|is|ics|ous)$", w))
    )

def _ve_co_vi_ngu_en(s):
    """True if the leading clause of s (outside parens) has its own subject and finite verb."""
    s = re.sub(r"\([^)]*\)", "", s).strip()
    if not s or _EN_TIEP_PHU.match(s):
        return False
    first_clause = _EN_CLAUSE_STOP.split(s, 1)[0].strip()
    if not first_clause:
        return False
    toks = [t.lower() for t in tach(first_clause) if t[0].isalpha()]
    if len(toks) < 2:
        return False
    if toks[0] in _EN_VERBS_3SG or toks[0] in _EN_AUX_FINITE or toks[0] in _EN_LINK_FINITE:
        return False
    if (toks[0] in _EN_ADV_DAU_VP or (toks[0].endswith("ly") and toks[0] not in _EN_LY_NOUN_ADJ)) and _la_dong_tu_dau_en(toks[1]):
        return False
    if _co_menh_de_chinh(first_clause):
        return True
    for i in range(1, len(toks)):
        w, prev = toks[i], toks[i - 1]
        if prev in _EN_DET or prev in _EN_PREP_CONJ or prev == "to":
            continue
        if w in _EN_VERBS_3SG:
            return True
        if w in _EN_DT_BASE and prev.endswith("s") and i + 1 < len(toks):
            return True
    return False

def _co_cap_mo_en(tail):
    tl = re.sub(r"\([^)]*\)", "", tail).lower()
    for a, b in (("between", "and"), ("both", "and"), ("either", "or"), ("neither", "nor"), ("not only", "but")):
        ms = list(re.finditer(rf"\b{a}\b", tl))
        if ms and not re.search(rf"\b{b}\b", tl[ms[-1].end():]):
            return True
    return False

_EN_SEMICOLON_CONT = re.compile(r"^(?:however|therefore|thus|hence|moreover|furthermore|nevertheless|nonetheless|consequently|otherwise|instead|accordingly|meanwhile|namely|specifically|i\.e\.|e\.g\.)\b", re.I)

def _cat_menh_de_y(y):
    """Trim trailing independent clause; return (trimmed_y, 'cut'|'keep'|'drop')."""
    if _chuoi_menh_de_en(y):
        return y, "keep"
    for m in _EN_CHIA_VE_Y.finditer(y):
        seg = y[:m.start()]
        if (seg.count("(") > seg.count(")") or seg.count("[") > seg.count("]")
                or (seg.count('"') % 2 == 1) or ((seg.count("“") - seg.count("”")) > 0)):
            continue
        left_y = seg.strip()
        right_y = re.sub(r"\([^)]*\)", "", y[m.end():]).strip()
        if not left_y or not right_y or _EN_TIEP_PHU.match(right_y):
            continue
        sep_s = m.group(0).strip().lower()
        is_semi = sep_s == ";" and len(right_y.split()) >= 4 and not _EN_SEMICOLON_CONT.match(right_y)
        if not (is_semi or _ve_co_vi_ngu_en(right_y)):
            continue
        if (left_y.count("(") != left_y.count(")") or left_y.count("[") != left_y.count("]")
                or left_y.count('"') % 2 == 1 or left_y.count("“") != left_y.count("”") or left_y[-1] in ",;:-–—/"):
            continue
        lw = [t.lower() for t in tach(left_y) if t[0].isalpha()]
        if not lw or lw[-1] in _EN_TR_CAT_XAU:
            continue
        tail = re.sub(r"\([^)]*\)", "", left_y).strip()
        if _co_cap_mo_en(tail):
            return y, "drop"
        if sep_s in (", and", "and", ", or", "or"):
            sau_phay = tail.rsplit(",", 1)[-1].strip()
            in_sub = bool(re.search(r"\b(?:that|which|who|whom|whose|where|when|while|because|if|although|since|unless)\b", sau_phay, re.I))
            if "," not in sep_s and in_sub:
                continue
            if "," in tail and not _ve_co_vi_ngu_en(sau_phay) and not in_sub:
                return y, "drop"
            if "," not in sep_s and _EN_NOI_DS_TRUOC.search(tail):
                return y, "drop"
        elif sep_s == ",":
            if re.match(r"^[^,;]{1,40},\s*(?:and|or)\b", right_y, re.I) or _EN_NOI_DS_TRUOC.search(tail):
                continue
            sau_phay = tail.rsplit(",", 1)[-1].strip()
            if re.search(r"\b(?:that|which|who|whom|whose|where|when|while|because|if|although|since|unless)\b", sau_phay, re.I):
                continue
        return left_y, "cut"
    return y, "keep"

_EN_STATEMENT_NOUNS = {
    "law", "laws", "rule", "rules", "principle", "principles",
    "theory", "theories", "hypothesis", "hypotheses",
    "theorem", "theorems", "postulate", "postulates",
}
_EN_STATEMENT_VERBS = re.compile(r"^(?:states?|holds?|asserts?|proposes?)\s+that$", re.I)
_EN_LAW_EXTRA_VERBS = {
    "equal", "equals", "equaled", "conserve", "conserves", "conserved",
    "evolve", "evolves", "evolved", "flow", "flows", "flowed",
    "scale", "scales", "scaled", "double", "doubles", "doubled",
    "halve", "halves", "halved", "govern", "governs", "governed",
    "obey", "obeys", "obeyed", "emit", "emits", "absorb", "absorbs",
    "attract", "attracts", "repel", "repels", "correspond", "corresponds",
    "converge", "converges", "diverge", "diverges", "vanish", "vanishes",
    "cancel", "cancels", "sum", "sums",
    "shift", "shifts", "shifted", "pass", "passes", "passed",
    "occupy", "occupies", "occupied",
}
_EN_CONTRACTIONS = {"cannot", "can't", "won't", "don't", "doesn't", "didn't", "isn't", "aren't", "wasn't", "weren't"}

def _la_ten_menh_de_en(x):
    """True when the head noun of X names a law, rule, principle, theory, hypothesis, theorem, or postulate."""
    head_np = re.split(r"\s+(?:of|on|about|regarding|concerning|in|for)\s+", x.strip(), maxsplit=1, flags=re.I)[0]
    ws = [t.lower().strip(".,;:“”\"'‘’()") for t in head_np.split() if t.strip(".,;:“”\"'‘’()")]
    return bool(ws) and ws[-1] in _EN_STATEMENT_NOUNS

def _la_menh_de_tron_ven_en(y):
    """True when Y in 'X states that Y' is a whole clause (subject and finite verb)."""
    if len(y.split()) < 5:
        return False
    if _co_menh_de_chinh(y) or _ve_co_vi_ngu_en(y):
        return True
    dau = _EN_QH_CAT.split(y, 1)[0]
    toks = [t.lower() for t in re.findall(r"[A-Za-z0-9'’-]+|[,;():]", dau)]
    for i in range(1, len(toks)):
        w, prev = toks[i], toks[i - 1]
        if not w[0].isalpha() or prev == "to":
            continue
        if w in _EN_CONTRACTIONS:
            return True
        if w in _EN_LAW_EXTRA_VERBS and prev not in _EN_DET and prev not in _EN_PREP_CONJ:
            return True
    if _EN_QH_CAT.search(y):
        rest = _EN_QH_CAT.split(y, 1)[1]
        rtoks = [t.lower() for t in re.findall(r"[A-Za-z0-9'’-]+|[,;():]", rest)]
        verbs_after = 0
        for i in range(1, len(rtoks)):
            w, prev = rtoks[i], rtoks[i - 1]
            if not w[0].isalpha() or prev == "to":
                continue
            if (w in _EN_AUX_FINITE or w in _EN_LINK_FINITE or w in _EN_VERBS_3SG
                    or w in _EN_CONTRACTIONS or w in _EN_LAW_EXTRA_VERBS):
                verbs_after += 1
        if verbs_after >= 2:
            return True
    return False

_EN_CODE_ENTITY = re.compile(r"^(?:an?|the)\s+(?:subclass|superclass|class|instance|object|variable|attribute|method|function|module|parameter|argument)\b", re.I)

def _la_dinh_danh_code_x(c, x, y, code_ids=None):
    """True when an unarticled capitalized identifier X occurring in document code is defined as a code entity."""
    if not code_ids:
        return False
    xs = x.strip()
    if xs.lower() not in code_ids:
        return False
    if not re.fullmatch(r"[A-Z][A-Za-z0-9_]+", xs) or re.match(r"^(?:In [^,]{3,60}, |For [^,]{3,40}, )?(?:An?|The|Each|Every)\s+", c):
        return False
    return bool(_EN_CODE_ENTITY.match(y.strip()))

# a sentence that goes on from the one before: many answers fit a gap in it
DUA_CAU_TRUOC = re.compile(r"^(?:(?:rather|instead|then|at the same time|in turn),|(?:(?:one|two|three|four|the|some|many) )?other\b"
                           r"|(?:[\w-]+ ){1,4}(?:is |are |was |were |can |may |has |have )?also (?!(?:known|called|referred|termed|named)\b)|the (?:[\w-]+ ){1,3}then\b)", re.I)

# a sentence with a subordinate clause only: opens with "Because", "Although", "Which" and has no comma before a main clause
MENH_DE_PHU = re.compile(r"^(?:because|although|though|even though|whereas|which|whose|whom)\b(?! of\b)", re.I)
MENH_DE_CHINH = re.compile(r"\?$")

# ---------- a sentence that only makes sense inside its text ----------
_THU_TU_EN = r"(?:second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|\d+(?:st|nd|rd|th))"
_LOAI_SU_KIEN = r"(?:meeting|conference|congress|session|summit|election|campaign|edition|season|round|phase|stage|step|period|trial|attempt|experiment|expedition|term)"
_SU_KIEN_THU = re.compile(rf"\b[Tt]he {_THU_TU_EN} {_LOAI_SU_KIEN}s?\b(?P<sau>.{{0,12}})")
_CO_TEN = re.compile(r"^\s+(?:of|in|for|to|on|between|at)\b")
_DA_KE = re.compile(rf"\b(?:first|(?:two|three|four|five|six|seven|eight|nine|ten) (?:[a-z]+ )?{_LOAI_SU_KIEN}e?s)\b", re.I)

def thieu_ten(c):
    """True when the sentence is about "the sixth conference" or "the third phase" and does not say of what."""
    return any(not _CO_TEN.match(m["sau"]) and not _DA_KE.search(c[:m.start()]) for m in _SU_KIEN_THU.finditer(c))

_BO_MOC = re.compile(r"^(?:in|by|during|since|around|until) (?:early |late |the )?\d{4},?\s+", re.I)
_TU_DAU_MO = re.compile(r"^(?:(?:since|by|until|from) then|(?:before|after) that|at that time|that year)\b", re.I)
_MO_TRANG = re.compile(r"^(?:because|although|though|after|before|when|while|as|at|in|on|by|with|during|from|under|upon|despite)\b", re.I)
_DAI_TU_DAU = {"he", "she", "it", "they", "his", "her", "its", "their", "this", "that", "these", "those", "one", "both", "others", "some", "who", "which", "we"}

def su_kien_mo(c):
    """True when a sentence with a year has a pronoun as its subject, or only "the" and one common noun ("the company")."""
    s = _BO_MOC.sub("", c)
    if _TU_DAU_MO.match(s):
        return True
    dau, _, sau = s.partition(", ")
    if sau and _MO_TRANG.match(dau) and not any(x[0].isupper() for x in dau.split()[1:]):
        s = sau                                                    # the subject of the main clause, after "Although ...," or "After ...,"
    w = [x for x in tach(s) if x[0].isalpha()]
    if len(w) < 3 or w[0].lower() in _DAI_TU_DAU:
        return True
    if w[0].lower() != "the" or not w[1].islower():
        return False
    v = w[2].lower()
    return v in _EN_AUX_FINITE or v in _EN_LINK_FINITE or v in _EN_VERBS_3SG or v in _EN_PART_IRR or v in {"began", "ended", "became", "won", "fell", "rose", "left", "took", "met"} \
        or (len(v) >= 4 and v.endswith("ed") and v not in _EN_NON_NOUN_ED)

# a definition that needs another thing to be understood, or that only sets a task
SO_SANH = re.compile(r"^(?:(?:an?|the) (?:concept|idea|notion|thing) |something )?(?:(?:very|much|quite|just|almost|nearly|rather|somewhat|[a-z]+ly) )*"
                     r"(?:the same (?:thing )?as|similar to|like|akin to|analogous to|comparable to|identical to)\b", re.I)
MO_LOAI = re.compile(r"^(?:an?|the|any)\b", re.I)
Y_GIAO_BAI = re.compile(r"^(?:an?|the) (?:[a-z-]+ ){0,2}(?:exercise|assignment|task|homework|activity|problem|question)s? (?:for|of) (?:the |all )?(?:students?|learners?|pupils?|participants?|class)\b", re.I)

def khop_dn(c, code_ids=None):
    m = DN.match(c)
    if m and not KHONG_LA.search(m["x"]) and not la_nhan_mo_dau(chuan(m["x"])) and not _x_la_menh_de(m["x"]) and not _la_dinh_danh_code_x(c, m["x"], m["y"], code_ids=code_ids):
        is_stmt = bool(m["v"] and _EN_STATEMENT_VERBS.match(m["v"]))
        if is_stmt and not _la_ten_menh_de_en(m["x"]):
            return None
        if _dn_xau_en(m["y"], m["v"] or ""): return None
        y, st = _cat_menh_de_y(m["y"])
        if st == "drop": return None
        if st == "cut":
            if len(y.split()) < 5:
                return None
            m = DN.match(c[:m.start("y")] + y)
            if not m or _dn_xau_en(y, m["v"] or ""): return None
        if is_stmt and not _la_menh_de_tron_ven_en(y):
            return None
        if not m["v"] and not re.match(r"(occurs?|involves?)\b", y) and not re.search(r"\b(theory|hypothesis|principle|model|law|rule|effect|approach|paradox|doctrine|theorem|view|perspective)s?\b", m["x"], re.I): return None
        if (m["v"] or "x") not in ("is", "are") or _Y_TOT.match(y) or (not _ED_ING.match(y) and not re.match(r"^[a-z]+\s+\w+(?:ed|ing)\b", y, re.I) and _Y_QH.match(y)): return m
    m = _DN2_COLON.match(c) or DN2.match(c)
    if m and not Y_XAU2.match(m["y"]) and m["y"].count(",") < 5 and sum(t not in ("-", "–") for t in m["x"].split()) <= 6 and not KHONG_LA.search(m["x"]):
        x = chuan(m["x"])
        if not la_nhan_mo_dau(x) and not _x_la_menh_de(m["x"]) and danh_tu_rong([w.lower() for w in tach(x)]):
            if _dn_xau_en(m["y"]): return None
            y, st = _cat_menh_de_y(m["y"])
            if st == "drop": return None
            if st == "cut":
                if len(y.split()) < 5:
                    return None
                m = m.re.match(c[:m.start("y")] + y)
                if not m or _dn_xau_en(y): return None
            if not _y_cau_khac(y.strip()): return m
# ---------- the answer almost stands in the question ----------
_DUOI = set("""s es ed ing e er ers or ors ion ions ation ations ition itions ative itive ive ives al ally ic ics ical ically ment ments ness ity ities y ly
ist ists ism ize izes ized izing izer ization ise ises ised ising isation ate ates ated ating ator ators able ible ance ances ence ences ancy ency ant ants ent ents
ous ful sis ses tic t te tes ted ting""".split()) | {""}

def cung_goc(a, b):
    """True when both words are one stem of 5 letters or more with general endings: execution, executes."""
    k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return any(a[i:] in _DUOI and b[i:] in _DUOI for i in range(k, 4, -1))

def gan_giong(d, thieu, h):
    """True when every word of the answer that is missing in the question stands there misspelt or in another form."""
    from .sinh_cau_hoi import _lech_mot_chu
    ung = [y for y in set(h) if len(y) >= 5]
    return all(len(x) >= 5 and any(x[0] == y[0] and (cung_goc(x, y) or (y not in ZIPF and _lech_mot_chu(x, y))) for y in ung) for x in thieu)

def viet_tat(t): return "".join(a[0] for a in t.split())
def co_danh_nay(c): return bool(_NAY.match(c))
def thay_danh_nay(c, cd, loai):
    """'This structure ...' <- 'A stack is a data STRUCTURE ...': danh từ sau 'This' phải nằm trong phần đầu định nghĩa của chủ đề."""
    m = _NAY.match(c); w = c[m.end():].split(); dau = [so_it(x) for x in loai.get(cd, "").split()[:4]]
    for n in (3, 2, 1):
        p = [so_it(x.lower()) for x in w[:n]]
        if len(w) > n and p and any(dau[i:i + n] == p for i in range(len(dau))): return chu_ngu(cd, "It") + " " + " ".join(w[n:])
def chu_ngu(cd, dt): return ("A " if dt == "It" and cd[0] not in "aeiou" else "An " if dt == "It" else "") + (cd if dt == "It" else cd + "s")
def hoi_ten(c, m, boi_canh):
    q = c[:m.start("x")] + "_____" + c[m.end("x"):]
    return sua_hoi(q) if len(q.split()) >= (5 if boi_canh else 8) else None
_EN_KET_DUT = {
    "a", "an", "the", "this", "that", "these", "those", "its", "their", "his", "her", "my", "our", "your",
    "each", "every", "some", "any", "such", "another",
    "is", "are", "was", "were", "be", "been", "being", "am", "has", "have", "had",
    "can", "could", "will", "would", "shall", "should", "may", "might", "must", "do", "does", "did",
    "equals", "means", "becomes", "become", "became",
    "and", "or", "but", "nor", "yet", "which", "who", "whom", "whose", "where", "when", "while", "whereas",
    "if", "unless", "until", "although", "though", "since", "because", "whether", "than",
    "of", "at", "to", "for", "from", "by", "with", "into", "onto", "upon", "through", "throughout",
    "during", "under", "beneath", "below", "above", "between", "among", "along", "across", "against",
    "within", "without", "toward", "towards", "via", "per", "regarding", "including", "containing", "using", "as", "in", "on",
}
_EN_IN_OK = {"built", "plug", "log", "check"}

def cau_ket_dut(s):
    """True when sentence ends in a word requiring continuation (copula, article, preposition, conjunction)."""
    s = re.sub(r"[.!?;:,\"”’')\]\s]+$", "", s.strip())
    if not s:
        return False
    ws = [w.strip(".,;:()\"'“”").lower() for w in s.split() if w.strip(".,;:()\"'“”")]
    if not ws:
        return False
    last = ws[-1]
    prev = ws[-2] if len(ws) >= 2 else ""
    if last == "in" and prev in _EN_IN_OK:
        return False
    if last == "on" and prev == "so":
        return False
    return last in _EN_KET_DUT

def sua_hoi(q): return re.sub(r"\b([Aa])n? _____", r"\1(n) _____", q)
_EN_MODAL_AUX = {"can", "could", "may", "might", "must", "shall", "should", "will", "would", "do", "does", "did"}
_EN_TO_INF_TRIGGERS = {
    "used", "able", "unable", "allowed", "need", "needs", "needed", "try", "tries", "tried",
    "designed", "intended", "required", "forced", "helps", "help", "tend", "tends",
    "begin", "begins", "began", "continue", "continues", "order", "way", "how",
}
_EN_PRON_OBJ = {"it", "them", "him", "her", "us", "me", "more", "another", "each", "all", "both", "any", "some"}
_EN_REL_STOP = {".", ",", ";", "a", "an", "the", "from", "to", "by", "with", "in", "on", "into"}

def hiem_tu(t):
    """Độ hiếm cao nhất của từng từ đơn trong cụm tiếng Anh."""
    return max((hiem(x) for x in t.split()), default=0.0)

def la_dong_tu(w, lw, i, n):
    """True khi cụm tại vị trí i..i+n đang đóng vai trò động từ trong câu."""
    tr = lw[i - 1] if i else ""
    sau = lw[i + n] if i + n < len(lw) else "."
    if tr in _EN_MODAL_AUX and (tr != "may" or w[i - 1].islower() or i == 1):
        if n == 1 or (lw[i + n - 1].islower() and sau in _EN_REL_STOP):
            return True
    if n != 1:
        return False
    tok = lw[i]
    tr2 = lw[i - 2] if i >= 2 else ""
    if tr in {"is", "are", "was", "were", "be", "been", "being"} and (tok.endswith(("ed", "ing")) or tok in _EN_PART_IRR):
        return True
    if tr in {"have", "has", "had"} and (tok.endswith("ed") or tok in _EN_PART_IRR):
        return True
    if tr in {"that", "which", "who"} and (
        (tok.endswith("s") and tok not in _GIU and not re.search(r"(ss|us|is|ics|ous)$", tok))
        or (tok.endswith("ed") and tok not in _EN_NON_ED)
        or sau in _EN_REL_STOP or sau in _EN_DET or sau in _EN_PRON_OBJ or (w[i].islower() and sau in {"and", "or"})
    ):
        return True
    if len(tok) >= 4 and tok.endswith("ed") and tok not in _EN_NON_ED:
        return True
    if tok.endswith("ing") and (tr in _EN_AUX_FINITE or sau in _EN_DET or sau in {"it", "them"}):
        return True
    if tr == "to" and w[i].islower() and (sau in _EN_DET or sau in _EN_PRON_OBJ or sau in {"and", "or"} or tr2 in _EN_TO_INF_TRIGGERS):
        return True
    if tr in (_EN_ADV_FREQ | {"also", "not", "only"}) and w[i].islower() and (sau in {"and", "or"} | _EN_DET | _EN_PRON_OBJ):
        return True
    return False

P_BAI_TAP = re.compile(r"^(Construct|Develop|Implement|Explain|Describe|Write|Calculate|List|Identify|Discuss|Define|Compare|Create|Use|Complete|Answer|Fill|Draw|Show|By the end of)\b")
_EN_IMP_UNAMB = re.compile(
    r"^(?:Construct|Develop|Implement|Explain|Describe|Calculate|Identify|Discuss|Define|Compare|Create|Complete|Answer|Fill|"
    r"Analyze|Apply|Assess|Classify|Compute|Configure|Convert|Demonstrate|Derive|Determine|Distinguish|Evaluate|Examine|"
    r"Formulate|Generate|Illustrate|Interpret|Investigate|Modify|Predict|Prepare|Prove|Relate|Solve|Summarize|Verify)\b"
)
_EN_IMP_AMB = re.compile(r"^(?:Write|List|Use|Draw|Show|Design|Name|Outline|Select|Sketch|State|Test|Trace)\s+(?:a|an|the|this|that|these|those|your|each|every|all|both|how|what|which|why|whether)\b")
_EN_OBJ_NOTE = re.compile(
    r"\b(?:learning\s+objectives?|course\s+objectives?|lesson\s+objectives?|instructional\s+objectives?|teacher\s+notes?|instructor\s+notes?)\b"
    r"|^(?:By\s+the\s+end\s+of|Upon\s+completion\s+of|After\s+completing)\b"
    r"|^(?:students?|learners?|pupils?|participants?)\s+(?:will|should|must|are\s+(?:able|expected|asked|required)\s+to)\b"
    r"|^(?:this|the)\s+(?:exercise|activity|assignment|problem|question|worksheet|lab)\s+(?:is\s+an\s+application|asks?|requires?|focuses?|tests?)\b",
    re.I,
)

def la_bai_tap(c):
    """True when sentence is a learning objective, teacher note, or imperative exercise."""
    if _EN_OBJ_NOTE.search(c):
        return True
    if (_EN_IMP_UNAMB.match(c) or _EN_IMP_AMB.match(c)) and not _co_menh_de_chinh(c):
        return True
    return False
VIET_TAT_CHAM = re.compile(r"\b(e\.g|i\.e|etc|vs|Dr|Mr|Mrs|Ms|Prof|St|U\.S|U\.K|Fig|No|al)\.(?=\s)")

# ---------- khái niệm nằm ở tiêu đề, định nghĩa nằm ở dòng dưới ----------
TD_SO = re.compile(r"^(?:(?:Chapter|Section|Unit|Lesson|Part|Lecture|Module) *)?(?:\d+(?:\.\d+)*|[IVX]+(?=[.):]))[.):]* *[-–:]? *", re.I)
TD_DAU = re.compile(r"^(?:Definition of|Definition:|Introduction to|Overview of|What (?:is|are)|Concept of|The concept of) +(?:an? |the )?", re.I)
TD_DUOI = re.compile(r" *(?:\?|\((?:continued|cont\.?|cont['’]d|\d+(?:/\d+)?)\)|\d+/\d+)$", re.I)
TD_XAU = re.compile(r"^(?:Examples?|Exercises?|Questions?|Contents?|Outline|Agenda|Objectives?|Summary|Conclusions?|References|Applications?|Types|Advantages?|Disadvantages?|How|Why|When|Comparison|History|Review|Some|More)\b", re.I)
TD_LA = re.compile(r"^(?:Is|Are|Refers to) (?P<y>(?:an?|the) \S.{14,})$")
TD_NHAN = re.compile(r"^(?:Definition|Def\.?) ?[:–-] ?(?P<y>\S.{14,})$", re.I)
KIEU_BIEN = re.compile(r"^(?:set|function|variable|unknown|number|coefficient|constant|value|point|vertex|edge|node|angle|segment|line|plane|interval|vector|matrix|element|proposition|statement|relation|graph|tree|array|sequence|string|event|triangle) [a-z]$")      # "set U", "function f"
def cum_dinh_nghia(d): return bool(re.match(r"An? ", d)) and 6 <= len(d.split()) <= 40 and bool(re.match(r"An? (?:[\w-]+ ){1,6}?(?:that|which|used|where|for|of|to|in)\b", d)) and not re.search(r"[:?!]| (?:is|are|was|were|can|will|must|should) ", d)
def ghep(kn, y): return f"{kn} is {y[:1].lower() + y[1:]}"
