"""Find short public research excerpts for the fixed daily-reading seeds."""

import datetime as dt
import html
from http.client import HTTPException
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


# The first term is sent to a provider. The remaining terms are local relevance
# alternatives. A plus joins two phrases that must both occur in the same field.
TOPICS = {
    "statistics-base-rate": "base rate fallacy|base rate neglect|base rate+predictive value|natural frequencies+diagnostic",
    "statistics-simpson": "Simpson paradox|Simpson's paradox",
    "statistics-inspection": "inspection paradox|waiting time paradox|length bias+waiting",
    "statistics-regression": "regression to the mean|regression toward the mean",
    "statistics-birthday": "birthday problem|birthday paradox",
    "statistics-berkson": "Berkson bias|Berkson's bias|Berkson paradox|Berkson's paradox|Berkson+selection bias",
    "causality-posthoc": "post hoc causal inference|post hoc+causal inference|post hoc ergo propter hoc|spontaneous recovery+causation",
    "causality-confounding": "confounding causal inference|confounding+causal inference|confounding variables|confounding bias",
    "causality-collider": "collider bias|collider stratification|conditioning on a collider",
    "causality-counterfactual": "counterfactual causal inference|counterfactual+causality|counterfactual+causal inference|potential outcomes+causal effect",
    "causality-rct": "randomized controlled trials causality|randomization+causal effects|randomised trial+confounding|randomized trial+confounding|randomized controlled trials+causal",
    "causality-predict-intervene": "causal prediction intervention|causal prediction+intervention|prediction+causal intervention|predictive models+causal inference",
    "economics-cobra": "perverse incentives unintended consequences|perverse incentive|perverse incentives|cobra effect|incentives+unintended consequences",
    "economics-goodhart": "Goodhart law|Goodhart's law|Campbell's law|goal displacement+performance",
    "economics-opportunity": "opportunity cost|opportunity costs",
    "economics-sunk": "sunk cost effect|sunk-cost fallacy|sunk cost|sunk costs",
    "economics-comparative": "comparative advantage trade|comparative advantage",
    "economics-mental-accounting": "mental accounting|mental accounts",
    "systems-stock-flow": "stock flow system dynamics|stock flow+system dynamics|stock and flow|stocks and flows",
    "systems-delay": "feedback delay system dynamics|delayed feedback+system dynamics|feedback delays+system dynamics|feedback delay+dynamic decision",
    "systems-reinforcing": "network effects platform|network effects+adoption|network effects+platform|network externalities",
    "systems-leverage": "leverage points systems thinking|leverage points+systems thinking|leverage points+systems change|leverage points+system dynamics",
    "systems-braess": "Braess paradox traffic|Braess paradox+traffic|Braess's paradox+traffic|Braess' paradox+traffic|paradox of traffic planning",
    "systems-commons": "tragedy of the commons|common pool resources|common pool resource",
    "games-prisoner": "prisoner's dilemma|prisoners' dilemma|prisoner dilemma",
    "games-winner-curse": "winner's curse auctions|winner's curse+auction|winner's curse+auctions",
    "games-mixed": "mixed strategies game theory|mixed strategy+game theory|mixed strategies+games|mixed strategy+equilibrium",
    "games-schelling-point": "Schelling focal points|focal points+coordination|focal point+coordination|Schelling point",
    "games-ultimatum": "ultimatum game|ultimatum games",
    "games-commitment": "credible commitment bargaining|credible commitment+negotiation|commitment+game theory|credible commitment+bargaining",
    "cognition-confirmation": "confirmation bias|confirmatory bias",
    "cognition-availability": "availability heuristic|availability+judgment under uncertainty|availability bias",
    "cognition-dunning": "Dunning Kruger effect|Dunning Kruger",
    "cognition-hindsight": "hindsight bias|knew it all along",
    "cognition-framing": "framing effect risky choice|framing+risky choice|framing effects+decision making|framing effect+risk",
    "cognition-anchoring": "anchoring bias|anchoring effect|anchoring and adjustment",
    "evolution-red-queen": "Red Queen hypothesis evolution|Red Queen+evolution|Red Queen hypothesis|Red Queen dynamics",
    "evolution-convergence": "convergent evolution eyes|convergent evolution+eye|convergent evolution+eyes|eye evolution+convergence|parallel evolution+eye",
    "evolution-spandrel": "spandrels adaptation evolution|spandrels+adaptation|evolutionary spandrels|adaptationism+byproducts",
    "evolution-antagonistic-pleiotropy": "antagonistic pleiotropy aging|antagonistic pleiotropy+aging|antagonistic pleiotropy+ageing|antagonistic pleiotropy+senescence",
    "evolution-kin-selection": "kin selection Hamilton rule|kin selection|Hamilton's rule|inclusive fitness",
    "evolution-antibiotic": "antibiotic duration antimicrobial stewardship|antibiotic duration+stewardship|antibiotic treatment duration+stewardship|shorter antibiotic courses",
    "scale-square-cube": "square cube law biomechanics|square cube law|body size scaling+biomechanics|scaling body size+locomotion",
    "scale-schelling-segregation": "Schelling segregation model|Schelling+segregation|dynamic models of segregation",
    "scale-qwerty": "QWERTY path dependence|QWERTY+path dependence|QWERTY+lock in|QWERTY+economics",
    "scale-diamond": "Guns Germs and Steel Jared Diamond|guns germs and steel|Jared Diamond+geography|biogeography+agricultural origins",
    "scale-microhistory": "microhistory historiography|microhistory|microhistorical",
    "scale-archival-silence": "archival silences history|archival silence|archival silences|silencing the past",
    "physics-gyroscope": "bicycle self stability steering|bicycle+self stability|bicycle+gyroscopic|bicycle+steering+stability",
    "physics-entropy": "thermodynamic arrow of time|arrow of time+entropy|irreversibility+statistical mechanics|thermodynamic arrow",
    "physics-gps": "relativity global positioning system|relativity+global positioning system|relativity+GPS|relativistic+GPS",
    "physics-brownian": "Einstein Brownian motion|Einstein+Brownian motion|Perrin+Brownian motion|Brownian movement+atomic",
    "physics-blue-sky": "Rayleigh scattering sky color|Rayleigh scattering+sky|sky colour+scattering|sky color+scattering",
    "physics-eiffel-thermal": "Eiffel tower thermal expansion|Eiffel tower+thermal|steel structures+thermal expansion",
    "information-entropy": "Shannon information entropy|Shannon+information entropy|Shannon entropy",
    "information-error-correction": "Reed Solomon error correction QR code|Reed Solomon+QR code|Reed Solomon+compact disc|QR codes+error correction",
    "information-compression-limit": "Shannon lossless data compression|lossless compression+entropy|lossless data compression+entropy|source coding theorem",
    "information-emergence": "ant colonies self organization|ant colonies+self organization|ant colonies+collective behavior|ant colony+collective behaviour",
    "information-pagerank": "PageRank random walk|PageRank+random walk|PageRank+web",
    "information-preferential-attachment": "preferential attachment power law|preferential attachment+power law|preferential attachment+scale free",
    "decision-st-petersburg": "St Petersburg paradox|St Petersburg paradox|Saint Petersburg paradox|St Petersburg lottery",
    "decision-conjunction": "conjunction fallacy|Linda problem+conjunction",
    "decision-bayes": "Bayesian updating likelihood ratios|Bayesian updating|Bayesian inference+likelihood ratio|Bayes theorem+likelihood ratio",
    "decision-planning-fallacy": "planning fallacy|reference class forecasting",
    "decision-optionality": "real options uncertainty investment|real options+uncertainty|real option+uncertainty|option value+irreversible investment",
    "decision-regret": "minimax regret decision theory|minimax regret|regret theory+decision|regret minimization+decision",
    "time-compound": "rule of 72 compound interest|rule of 72+interest|rule of seventy two|doubling time+compound interest",
    "time-fold-paper": "paper folding exponential growth|paper folding+exponential|folding paper+exponential",
    "time-lindy": "Lindy effect survival analysis|Lindy effect|Gott's rule",
    "time-hyperbolic": "hyperbolic discounting present bias|hyperbolic discounting|present bias+time preferences",
    "time-gapminder": "Gapminder global development misconceptions|Gapminder|Hans Rosling+global development|global development+misperceptions",
    "time-historical-distance": "historical distance temporal perception|historical distance+history|historical distance+historiography|historical time+temporal distance",
}

ENDPOINTS = {
    "europepmc": "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
    "crossref": "https://api.crossref.org/works",
    "openalex": "https://api.openalex.org/works",
}
RESULTS = 20
TIMEOUT = 7
RESPONSE_LIMIT = 3 * 1024 * 1024
CACHE_LIMIT = 32 * 1024
CACHE_AGE = 30 * 24 * 60 * 60
CACHE_VERSION = 2
# Local context for checking hypotheses, methods and limitations. Never reproduced in a note.
EXCERPT_WORDS = 112
DOI = re.compile(r"10\.\d{4,9}/[-._;()/:a-z0-9]+", re.IGNORECASE | re.ASCII)
PMID = re.compile(r"[1-9][0-9]{0,11}")
PMCID = re.compile(r"PMC[1-9][0-9]{0,11}")
OPENALEX_ID = re.compile(r"https://openalex\.org/(W[1-9][0-9]{0,14})")
ARTICLE_TYPES = {"journal article", "research-article", "review", "systematic review", "meta-analysis"}
_PAUSED_UNTIL = {}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _request(provider, params):
    if time.monotonic() < _PAUSED_UNTIL.get(provider, 0):
        return {}
    address = ENDPOINTS[provider] + "?" + urlencode(params)
    request = Request(address, headers={"Accept": "application/json", "User-Agent": "PersonalAI-Public-Reading/1.0"})
    # These fixed hosts are the entire outbound allowlist. No redirect or proxy
    # configuration is read, and neither cookies nor credentials are attached.
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            content_type = response.headers.get_content_type()
            if content_type != "application/json" and not content_type.endswith("+json"):
                return {}
            body = response.read(RESPONSE_LIMIT + 1)
    except HTTPError as error:
        with error:
            if error.code == 429:
                retry = error.headers.get("Retry-After", "")
                delay = max(1, int(retry)) if retry.isascii() and retry.isdigit() and len(retry) <= 9 else 60
                _PAUSED_UNTIL[provider] = time.monotonic() + delay
            return {}
    if len(body) > RESPONSE_LIMIT:
        return {}
    payload = json.loads(body)
    return payload if isinstance(payload, dict) else {}


def _object(value):
    return value if isinstance(value, dict) else {}


def _records(value):
    if not isinstance(value, list):
        return ()
    return (item for item in value if isinstance(item, dict))


def _plain(value):
    if not isinstance(value, str):
        return ""
    text = html.unescape(re.sub(r"<[^<>]*>", " ", value))
    return " ".join(text.replace("\u200b", "").split())


def _normalized(value):
    value = value.replace("’", "'").replace("–", "-").replace("—", "-")
    ascii_text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return " " + " ".join(re.findall(r"[a-z0-9]+", ascii_text.casefold())) + " "


def _term_matches(normalized, options):
    return any(all(_normalized(term) in normalized for term in group.split("+")) for group in options)


def _doi(value):
    if not isinstance(value, str):
        return ""
    value = value.strip().lower().removeprefix("https://doi.org/")
    if DOI.fullmatch(value) and not any(part in ("", ".", "..") for part in value.split("/")):
        return value
    return ""


def _name(given, family, full=None):
    first, last = _plain(given), _plain(family)
    name = " ".join(filter(None, (first, last))) or _plain(full)
    tokens = _normalized(name).split()
    if not tokens or len(name) > 180:
        return "", ""
    if not last:
        last = tokens[-1]
    key = _normalized(last).strip() + ":" + tokens[0][0]
    return name, key


def _excerpt(abstract, options):
    sentences = re.split(r"(?<=[.!?])\s+", abstract)
    pos = next((i for i, item in enumerate(sentences) if _term_matches(_normalized(item), options)), 0)
    words = " ".join(sentences[pos:pos+4]).split()
    if len(words) < 5:
        words = abstract.split()
    if len(words) < 5:
        return ""
    text = " ".join(words[:EXCERPT_WORDS])
    if len(text) > 740:
        return text[:740].rsplit(" ", 1)[0] + " …"
    return text + (" …" if len(words) > EXCERPT_WORDS else "")


def _source(provider, identifiers, title, year, authors, abstract, venue, options):
    title, abstract, venue = _plain(title), _plain(abstract), _plain(venue)
    author_items = [(name, key) for name, key in authors if name and key]
    try:
        year = int(year)
    except (TypeError, ValueError, OverflowError):
        return None
    if not 1500 <= year <= dt.datetime.now(dt.UTC).year + 1:
        return None
    if not (3 <= len(title) <= 500 and venue and author_items and abstract):
        return None
    if title.casefold().startswith(("editorial:", "erratum:", "preface to ", "retraction:")):
        return None
    title_match = _term_matches(_normalized(title), options)
    intro_match = _term_matches(_normalized(" ".join(abstract.split()[:65])), options)
    if not (title_match or intro_match):
        return None
    excerpt = _excerpt(abstract, options)
    url = _citation_url(identifiers)
    if not (url and excerpt):
        return None

    names = ", ".join(name for name, _ in author_items[:4])
    author = names + (" 等" if len(author_items) > 4 else "")
    return {
        "title": title, "author": author, "year": year, "url": url,
        "excerpt": excerpt, "authority": True, "provider": provider, "venue": venue,
        "identifiers": identifiers, "author_keys": sorted({key for _, key in author_items}),
        "match": "title" if title_match else "abstract",
    }


def _citation_url(identifiers):
    pmid = identifiers.get("pmid", "")
    pmcid = identifiers.get("pmcid", "")
    doi = _doi(identifiers.get("doi"))
    openalex = identifiers.get("openalex", "")
    if isinstance(pmid, str) and PMID.fullmatch(pmid):
        return f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    if isinstance(pmcid, str) and PMCID.fullmatch(pmcid):
        return f"https://europepmc.org/articles/{pmcid}"
    if doi:
        return "https://doi.org/" + quote(doi, safe="/._-:;")
    if isinstance(openalex, str) and OPENALEX_ID.fullmatch(openalex):
        return openalex
    return ""


def _europepmc(query, options):
    clauses = ["(" + " AND ".join(f'TITLE_ABS:"{term}"' for term in group.split("+")) + ")" for group in options]
    data = _request("europepmc", {
        "query": "(" + " OR ".join(dict.fromkeys(clauses)) + ") AND HAS_ABSTRACT:y",
        "format": "json", "resultType": "core", "pageSize": RESULTS,
    })
    for item in _records(_object(data.get("resultList")).get("result")):
        types = _object(item.get("pubTypeList")).get("pubType")
        if not isinstance(types, list):
            continue
        types = {value.casefold() for value in types if isinstance(value, str)}
        if not types & ARTICLE_TYPES or any(
            "retract" in value or "erratum" in value or value in ("editorial", "preprint")
            for value in types
        ):
            continue
        if item.get("source") not in ("MED", "PMC", "AGR"):
            continue
        authors = (
            _name(person.get("firstName"), person.get("lastName"), person.get("fullName") or person.get("collectiveName"))
            for person in _records(_object(item.get("authorList")).get("author"))
        )
        venue = item.get("journalTitle") or _object(_object(item.get("journalInfo")).get("journal")).get("title")
        identifiers = {"pmid": item.get("pmid"), "pmcid": item.get("pmcid"), "doi": _doi(item.get("doi"))}
        row = _source("europepmc", identifiers, item.get("title"), item.get("pubYear"), authors,
                      item.get("abstractText"), venue, options)
        if row:
            yield row


def _first(value):
    return value[0] if isinstance(value, list) and value else None


def _crossref(query, options):
    data = _request("crossref", {
        "query.bibliographic": query, "rows": 12, "filter": "has-abstract:true,type:journal-article",
        "select": "title,DOI,author,issued,abstract,container-title,publisher,type,relation,update-to",
    })
    for item in _records(_object(data.get("message")).get("items")):
        if item.get("type") != "journal-article" or item.get("update-to"):
            continue
        if any("retract" in key.casefold() for key in _object(item.get("relation"))):
            continue
        authors = (_name(person.get("given"), person.get("family"), person.get("name"))
                   for person in _records(item.get("author")))
        year = _first(_first(_object(item.get("issued")).get("date-parts")))
        row = _source("crossref", {"doi": _doi(item.get("DOI"))}, _first(item.get("title")), year,
                      authors, item.get("abstract"), _first(item.get("container-title")) or item.get("publisher"), options)
        if row:
            yield row


def _openalex_abstract(index):
    words = {}
    for word, positions in _object(index).items():
        if not isinstance(positions, list):
            return ""
        for position in positions:
            if type(position) is not int or not 0 <= position <= 8192 or position in words:
                return ""
            words[position] = word
    if not words or len(words) != max(words) + 1:
        return ""
    return " ".join(words[position] for position in range(len(words)))


def _openalex(query, options):
    data = _request("openalex", {
        "search": query, "per_page": RESULTS,
        "filter": "has_abstract:true,type:article|review,is_retracted:false",
        "select": "id,doi,display_name,publication_year,authorships,abstract_inverted_index,primary_location,type,is_retracted",
    })
    for item in _records(data.get("results")):
        if item.get("type") not in ("article", "review") or item.get("is_retracted") is not False:
            continue
        source = _object(_object(item.get("primary_location")).get("source"))
        if source.get("type") != "journal":
            continue
        authors = (_name(None, None, _object(person.get("author")).get("display_name"))
                   for person in _records(item.get("authorships")))
        identifiers = {"doi": _doi(item.get("doi")), "openalex": item.get("id")}
        row = _source("openalex", identifiers, item.get("display_name"), item.get("publication_year"), authors,
                      _openalex_abstract(item.get("abstract_inverted_index")), source.get("display_name"), options)
        if row:
            yield row


def _pair(rows):
    ranked = sorted(rows, key=lambda row: row["match"] != "title")
    for index, left in enumerate(ranked):
        for right in ranked[index + 1:]:
            if left["match"] != "title" and right["match"] != "title":
                return []
            if left["url"] == right["url"] or _normalized(left["title"]) == _normalized(right["title"]):
                continue
            left_doi, right_doi = (row["identifiers"].get("doi") for row in (left, right))
            if left_doi and left_doi == right_doi:
                continue
            if not set(left["author_keys"]) & set(right["author_keys"]):
                return [left, right]
    return []


def _cached(path, topic):
    try:
        with path.open("rb") as stream:
            data = stream.read(CACHE_LIMIT + 1)
        if len(data) > CACHE_LIMIT:
            return []
        envelope = _object(json.loads(data))
        if envelope.get("version") != CACHE_VERSION or envelope.get("topic") != topic:
            return []
        age = time.time() - envelope["fetched"]
        if not 0 <= age <= CACHE_AGE:
            return []
        rows = envelope.get("sources")
        if not isinstance(rows, list) or len(rows) != 2:
            return []
        for row in rows:
            if not isinstance(row, dict) or row.get("provider") not in ENDPOINTS:
                return []
            if row.get("authority") is not True or row.get("match") not in ("title", "abstract"):
                return []
            if any(not isinstance(row.get(key), str) or not row[key] for key in ("title", "author", "url", "excerpt", "venue")):
                return []
            keys = row.get("author_keys")
            if not isinstance(keys, list) or not keys or any(not isinstance(key, str) for key in keys):
                return []
            if type(row.get("year")) is not int or row["url"] != _citation_url(_object(row.get("identifiers"))):
                return []
        return _pair(rows)
    except (KeyError, TypeError, ValueError, OSError, RecursionError):
        return []


def _save(path, topic, sources):
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({"version": CACHE_VERSION, "topic": topic, "fetched": time.time(), "sources": sources},
                      stream, ensure_ascii=False)
        temporary.replace(path)
    except OSError:
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def get_sources(topic_id: str, cache: Path) -> list[dict]:
    """Return two independent public article records or an empty list.

    Only fixed seed terms leave the machine. Cache is an application-owned
    directory containing public source metadata and short attributed excerpts.
    """
    if not isinstance(topic_id, str):
        return []
    root = topic_id.removesuffix("-v2")
    spec = TOPICS.get(root)
    if spec is None:
        return []
    path = Path(cache) / f"{root}.json"
    rows = _cached(path, root)
    if rows:
        return rows

    query, *alternatives = spec.split("|")
    options = [query, *alternatives]
    candidates = []
    for provider in (_europepmc, _crossref, _openalex):
        try:
            candidates.extend(provider(query, options))
        except (HTTPException, URLError, OSError, ValueError, RecursionError):
            continue
        rows = _pair(candidates)
        if rows:
            _save(path, root, rows)
            return rows
    return []
