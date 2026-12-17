import re

def target(title):
    return bool(re.search(r"\b(engineers?|developers?|engineering|swe|sre|devops|programmer|desarrollador\w*|ingenier\w*|programador\w*|full[ -]?stack|back[ -]?end|mlops|arquitecto|software architect|científico de datos|data scientist)\b",title,re.I)
        and not re.search(r"\b(intern(ship)?|principal|vp|vice president|director|electrical|mechanical|manufacturing|process engineer|civil engineer|facilities|field service|industrial engineer|hardware engineer|network engineer|customer support|engineering manager|head of engineering|sales engineer|quality engineer|solutions engineer)\b",title,re.I))

GEO="geo_incompatible_deterministic"
US=r"(?:u\.?s\.?a?|united states)"
REGION=rf"(?:{US}|eu|european union|uk|united kingdom|canada|emea|apac)"
STATES="alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming"
STRICT=re.compile(rf"\b(?:{REGION}[ -]+only|must (?:reside|live|be (?:based|located)) in (?:the )?(?:state of )?(?:{REGION}|{STATES})|{US} (?:work authori[zs]ation|citizens?hip) (?:is )?required|must be (?:a )?{US} citizen|no sponsorship\s*/\s*{US} citizen)\b",re.I)
FOREIGN=rf"(?:{REGION}|{STATES}|london|toronto|berlin|paris|boston|san francisco|seattle|chicago|vancouver|india|germany|spain|brazil|argentina|colombia|poland|australia|france|netherlands|singapore|madrid|new york city)"

def incompatible(location,text=""):
    for value in (location or "",text or ""):
        value=re.sub("[‑–—]","-",value)
        for m in STRICT.finditer(value):
            before,after=value[:m.start()],value[m.end():]
            # A residence list can continue beyond the first restricted country.
            if re.match(r"\s*(?:[,/]|and\b)",after,re.I) and re.search(
                r"(?<!new )\b(?:m[eé]xico|mx|latam|latin america|north america|americas)\b",
                re.split(r"[.;!\n]",after,maxsplit=1)[0],re.I
            ):
                continue
            if re.search(r"\b(?:salary|pay range|compensation|benefits|401k|stock purchase|eligible plans|concierge service|base pay|wages)\b[^.!?]{0,110}$",before,re.I) and "only" in m.group().lower():
                continue
            if re.match(r"[\s\].:()-]*(?:this range|.{0,60}equal (?:employment )?opportunit|the salary|salary range|compensation|benefits|privacy notice)",after,re.I):
                continue
            if not re.search(r"\b(?:not|no|do not|don't|not a|not limited to|not restricted to)\s+$",value[:m.start()],re.I) and not re.match(r"\s*(?:/|,?\s*or\b|and Mexico|is not required|for (?:benefits|salary|pay))",value[m.end():],re.I):
                return True
        if not re.search(r"\b(?:mexico|méxico|mx|latam|worldwide|anywhere|or remote|not hybrid)\b",value,re.I):
            if re.search(rf"\b(?:on[ -]?site|hybrid)\b(?: role| position| work)?(?: in| at)?[\s,():-]+{FOREIGN}\b",value,re.I):
                return True
    loc=location or ""
    return bool(re.search(r"\b(on[ -]?site|hybrid)\b",loc,re.I) and re.search(rf"\b{FOREIGN}\b",loc,re.I) and not re.search(r"\b(remote|m[eé]xico|mx|latam|americas)\b",loc,re.I))
