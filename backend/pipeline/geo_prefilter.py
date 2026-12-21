import re


def target(title):
    return bool(
        re.search(
            r"\b(engineers?|developers?|engineering|swe|sre|devops|programmer|desarrollador\w*|ingenier\w*|programador\w*|full[ -]?stack|back[ -]?end|mlops|arquitecto|software architect|científico de datos|data scientist)\b",
            title,
            re.I,
        )
        and not re.search(
            r"\b(intern(ship)?|principal|vp|vice president|director|electrical|mechanical|manufacturing|process engineer|civil engineer|facilities|field service|industrial engineer|hardware engineer|network engineer|customer support|engineering manager|head of engineering|sales engineer|quality engineer|solutions engineer)\b",
            title,
            re.I,
        )
    )


GEO = "geo_incompatible_deterministic"
US = r"(?:u\.?s\.?a?|united states)"
REGION = rf"(?:{US}|eu|european union|uk|united kingdom|canad[aá]|germany|alemania|emea|apac)"
STATES = "alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming"
STRICT = re.compile(
    rf"\b(?:{REGION}[ -]+only|must (?:reside|live|be (?:based|located)) in (?:the )?(?:state of )?(?:{REGION}|{STATES})|(?:debe[n]?|es obligatorio) (?:residir|vivir|estar ubicad[oa]s?) en (?:{REGION}|{STATES})|{US} (?:work authori[zs]ation|citizens?hip) (?:is )?required|must be (?:a )?{US} citizen|no sponsorship\s*/\s*{US} citizen)\b",
    re.I,
)
FOREIGN = rf"(?:{REGION}|{STATES}|london|toronto|berlin|paris|boston|san francisco|seattle|chicago|vancouver|india|germany|spain|brazil|argentina|colombia|poland|australia|france|netherlands|singapore|madrid|new york city)"


def residence_restriction(value):
    value = re.sub("[‑–—]", "-", value or "")
    for m in STRICT.finditer(value):
        before, after = value[: m.start()], value[m.end() :]
        # A residence list can continue beyond the first restricted country.
        if re.match(r"\s*(?:[,/]|and\b|or\b|o\b|y\b)", after, re.I) and re.search(
            r"(?<!new )\b(?:m[eé]xico|mx|latam|latin america|north america|americas)\b",
            re.split(r"[.;!\n]", after, maxsplit=1)[0],
            re.I,
        ):
            continue
        if (
            re.search(
                r"\b(?:salary|pay range|compensation|benefits|401k|stock purchase|eligible plans|concierge service|base pay|wages)\b[^.!?]{0,110}$",
                before,
                re.I,
            )
            and "only" in m.group().lower()
        ):
            continue
        if re.match(
            r"[\s\].:()-]*(?:this range|.{0,60}equal (?:employment )?opportunit|the salary|salary range|compensation|benefits|privacy notice)",
            after,
            re.I,
        ):
            continue
        if not re.search(
            r"\b(?:not|no|do not|don't|not a|not limited to|not restricted to)\s+$", value[: m.start()], re.I
        ) and not re.match(r"\s*(?:is not required|for (?:benefits|salary|pay))", value[m.end() :], re.I):
            return m.group()
    return ""


def incompatible(location, text=""):
    for value in (location or "", text or ""):
        if residence_restriction(value):
            return True
        if not re.search(r"\b(?:mexico|méxico|mx|latam|worldwide|anywhere|or remote|not hybrid)\b", value, re.I):
            if re.search(rf"\b(?:on[ -]?site|hybrid)\b(?: role| position| work)?(?: in| at)?[\s,():-]+{FOREIGN}\b", value, re.I):
                return True
    loc = location or ""
    return bool(
        re.search(r"\b(on[ -]?site|hybrid)\b", loc, re.I)
        and re.search(rf"\b{FOREIGN}\b", loc, re.I)
        and not re.search(r"\b(remote|m[eé]xico|mx|latam|americas)\b", loc, re.I)
    )


# Only interpret geographic tokens as constraints inside a location field or
# explicit work-location clause. Country names in benefits and team bios are noisy.
INCLUSIVE = re.compile(
    r"(?<!new )\b(?:m[eé]xico|mx|mex|cdmx|latam|latin america|am[eé]rica latina|"
    r"north america|americas?|amer|global|worldwide|international|anywhere|world)\b",
    re.I,
)
OUTSIDE = re.compile(
    rf"\b(?:{FOREIGN}|europe|asia|england|ireland|sweden|norway|denmark|finland|italy|"
    r"japan|china|philippines|chile|israel|lithuania|pakistan|portugal|romania|"
    r"uae|south korea|taiwan|indonesia|costa rica|brisbane|bengaluru|bangalore|"
    r"mountain view|oakland|campinas|sofia|guildford|kfar saba|gurugram|"
    r"dubai|melbourne|tokyo|lisbon|dublin|beijing|austin|philadelphia|warsaw|"
    r"croatia|manila|los angeles|denver|atlanta|st louis|santa clara|draper|british columbia|ontario)\b",
    re.I,
)
ACCESS = re.compile(
    r"\b(?:remote (?:from|within|in)|open to (?:applicants|candidates) (?:in|from)|"
    r"work from|hiring (?:in|across)|location\s*:\s*(?:remote\s*[|-]\s*)?)"
    r".{0,38}?\b(?:latam|m[eé]xico|latin america|worldwide|the americas)\b",
    re.I,
)
MANDATORY_OFFICE = re.compile(
    r"(?:required to (?:work from|commute to|attend) the office|"
    r"(?:must|need to|expected to) (?:be in (?:the |our )?office|work (?:on[- ]?site|(?:in|from) (?:the |our )?office))|"
    r"this is a hybrid role.{0,100}(?:office|split your time)|"
    r"the role is hybrid, for candidates based in|"
    r"(?:you will|you.ll) be based in our [\w ]{1,35} office|"
    r"work onsite (?:three|two|four|five|\d) days a week|"
    r"\b(?:on[- ]?site|in[- ]office) (?:is )?required\b|presencial (?:obligatorio|en oficina))",
    re.I,
)


def location_barrier(location, description):
    """Return the exact restriction for Mexico-based remote work, or no hard exclusion."""
    loc = (location or "").strip()
    body = description or ""
    for value in (loc, body):
        restriction = residence_restriction(value)
        if restriction:
            return restriction
    office = MANDATORY_OFFICE.search(body)
    if office and not re.search(r"\b(?:not|never|no longer)(?: be)?\s+$", body[: office.start()], re.I):
        return office.group()
    for match in re.finditer(
        r"\b(?:remote within (?:the )?|residence in |located in (?=EU region)|available location(?:s|\(s\))?\s*[:\-]?\s*|"
        r"locations?:\s*remote\s*\(|work from anywhere in (?:the )?)(?:&nbsp;)?\s*"
        r"([^.!?\n]{1,130})",
        body,
        re.I,
    ):
        clause = match[1]
        if re.search(r"\b(?:not|never|no)\s+$", body[: match.start()], re.I):
            continue
        if OUTSIDE.match(clause) and not INCLUSIVE.search(clause) and not ACCESS.search(body):
            return match.group()
    modality = re.search(
        r"\b(?:on[- ]?site|hybrid|h[ií]brid[oa]|presencial)\b(?: role| position| work)?(?: in| en| at)?[\s,():-]+"
        r"(?:m[eé]xico(?: city)?|ciudad de m[eé]xico|cdmx)\b|"
        r"\b(?:m[eé]xico city|ciudad de m[eé]xico|cdmx)\s+(?:on[- ]?site|hybrid|presencial)\b",
        body,
        re.I,
    )
    if (
        modality
        and not re.search(r"\b(?:or remote|o remoto|not|no)\s*$", body[: modality.start()], re.I)
        and not re.match(r"\s*(?:or remote|o remoto)", body[modality.end() :], re.I)
    ):
        return modality.group()
    if re.search(r"\b(?:reside|live|located|based) in [^.;]{0,95}\b(?:m[eé]xico|latam|mx|americas)\b", body, re.I):
        return ""
    # A location explicitly classified as onsite/hybrid is not remote merely
    # because it is within Mexico. Do not reject an explicit remote alternative.
    onsite = re.search(r"\b(?:on[- ]?site|in[- ]office|hybrid|h[ií]brid[oa]|presencial)\b", loc, re.I)
    if onsite and not re.search(r"\b(?:remote|remoto|not|no)\b", loc, re.I):
        return loc
    if INCLUSIVE.search(loc) or ACCESS.search(body) or re.search(r"(?i)work from anywhere(?! in | within )", body):
        return ""
    if re.search(r"\b(?:GMT|UTC)[+-]\d", body, re.I) and not re.search("remote", loc, re.I):
        return ""
    if not loc or re.search(r"\b(?:not|except|excluding|hours|time ?zone|salary|benefits|overlap|citizen|sponsorship)\b", loc, re.I):
        return ""
    if re.fullmatch(r"(?:in[- ]office|on[- ]site|hybrid)", loc, re.I):
        return loc
    if OUTSIDE.search(loc) and not re.search(r"\b(?:or remote|remote anywhere)\s*$", loc, re.I):
        return loc
    if re.fullmatch(r"Remote\s*-\s*[A-Z]{2}(?:,\s*[A-Z]{2}){4,}", loc):
        return loc
    return ""
