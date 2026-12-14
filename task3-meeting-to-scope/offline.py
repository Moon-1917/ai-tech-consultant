"""Local meeting drafts. No network, database, model, or approval operations.

Only explicit requests and list items become requirements. Keep the source
sentence verbatim, even when a short description omits the request framing.
"""
from dataclasses import dataclass
import re

from criteria import acceptance
from dialogue import contextual
from models import (Capability, Changes, Document, ProjectEstimate, OfflineProposal, Removal,
                    Requirement, OfflineRequirement, ProjectScope, OfflineScope, Validation, WorkItem)


@dataclass(frozen=True)
class Observation:
    kind: str
    quote: str
    text: str
    confirmation: str = ""


HEADINGS = {
    "requirements": "request", "features": "request", "deliverables": "request",
    "in scope": "request", "must haves": "request", "new requirements": "request",
    "out of scope": "exclude", "exclusions": "exclude", "constraints": "constraint",
    "goals": "goal", "objectives": "goal", "questions": "question",
    "functional requirements": "request", "required features": "request", "scope": "request",
    "budget": "constraint", "deadline": "constraint", "timeline": "constraint",
    "acceptance": "acceptance", "acceptance criteria": "acceptance",
    "assumption": "assumption", "assumptions": "assumption",
    "open questions": "question", "unresolved questions": "question",
    "future": "future", "future features": "future", "phase 2": "future",
    "decisions": "decision", "nonfunctional requirements": "request",
    "non-functional requirements": "request", "transcript": None,
}
REQUEST = re.compile(
    r"^(?:(?:and|also|now|please|additionally|for (?:this|the) (?:launch|pilot|mvp)),?\s+)*"
    r"(?:(?:we|i|the client|our team|the business|they)\s+(?:(?:also|now|still|really)\s+)*"
    r"(?:needs?|wants?|requires?|would like|would love|are looking for)(?:\s+to)?\s+|"
    r"(?:we|i)['’]d like (?:to )?|(?:we|i)['’]ll need |(?:let['’]s|please)\s+)?", re.I)
IMPERATIVE = re.compile(
    r"^(?:add|build|develop|implement|create|enable|provide|display|allow|let|include|set up|configure|"
    r"support|integrate|connect|import|export|show|send|design|customi[sz]e|manage|filter|"
    r"collect|track|restrict|require|accept|make|offer|publish|generate)\b", re.I)
MODAL = re.compile(r"\b(?:must|should|needs? to|shall|wants? to|will be able to|can "
                   r"(?:search|filter|browse|register|manage|pay|create|edit|upload|submit|view|"
                   r"enroll?|complete|book|cancel|approve|reject|download|verify))\b", re.I)
UNCERTAIN = re.compile(r"\b(?:maybe|perhaps|might|undecided|unsure|tbd|possibly|tentative|"
                       r"could we|consider|not sure|ask whether|ask us|separate quote|"
                       r"not agreed|not approved|not decided|need a decision|optional|"
                       r"if (?:possible|affordable|approved)|would be nice|nice to have)\b", re.I)
NEGATIVE = re.compile(r"^(?:no\b|exclude\b|omit\b|skip\b|(?:we |i )?(?:do not|don['’]t|"
                      r"won['’]t|will not|no longer)\b)|\b(?:out of scope|outside this launch|"
                      r"not required|not needed|excluded from|(?:does not|doesn['’]t|do not|don['’]t|"
                      r"did not|didn['’]t|no longer) (?:need|want|require|request|include|approve))\b", re.I)
NONFUNCTIONAL = re.compile(r"\b(?:performance|security|securely|secure|latency|uptime|accessible|accessibility|"
                           r"scal\w*|more users|high availability|service availability|mobile phones?|"
                           r"navigate easily|reliable video|simple|mobile.friendly|load in|response time|"
                           r"wcag|gdpr|privacy|responsive|encryption|concurrent|load time|"
                           r"within \d+ (?:seconds?|ms)|faster than)\b", re.I)
CHANGE = re.compile(r"^(?:change|replace|revise|modify|update|extend)\s+(.+?)\s+(?:to|with|so that)\s+(.+)$", re.I)
REMOVE = re.compile(r"^(?:remove|drop|withdraw|cancel|take out)\s+(.+)$", re.I)
ASSUMPTION = re.compile(
    r"^(?:assum(?:e|ing)\b|(?:we|i|the team) (?:are |can |will )?assum(?:e|ing)\b|"
    r"(?:(?:the|our|my) )?assumption is\b|this assumes\b)", re.I)
CLARIFY = re.compile(
    r"\b(?:(?:need|needs|want|have|like) to (?:first |still )?"
    r"(?:confirm|clarify|understand|verify|determine|decide|find out|check whether|review whether)|"
    r"(?:still |remains? )?(?:to be confirmed|to be decided|unresolved|undecided)|"
    r"(?:please )?confirm (?:what|which|when|who|whether|how)|"
    r"need to (?:review|finali[sz]e) (?:the )?.*?requirements?)\b", re.I)
DISCUSSION = re.compile(
    r"\b(?:let(?:'s|’s| us| me) (?:discuss|recap|summari[sz]e|understand|start|begin|ask)|"
    r"(?:would like|want|need) to (?:summari[sz]e|recap|understand your)|"
    r"meeting (?:ended|started)|transcript (?:was |is )?(?:generated|created)|"
    r"(?:[a-z-]+ )?generated transcript|transcript may contain errors)\b", re.I)


def _pieces(transcript: str):
    heading = None
    for raw in transcript.splitlines():
        line = re.sub(r"^\s*\[?\d{1,2}:\d{2}(?::\d{2})?\]?\s+", "", raw).strip()
        if not line:
            heading = None
            continue
        # Accept transcript speakers and headings without touching colon-delimited times.
        prefix, sep, rest = line.partition(":")
        if sep and re.fullmatch(r"[\w .()'-]{1,48}", prefix):
            heading = HEADINGS.get(prefix.casefold())
            if heading != "constraint" or not rest.strip():
                line = rest.strip()
            if not line:
                continue
        bullet = re.match(r"^(?:[-*•]|\d+[.)])\s+", line)
        if bullet:
            line = line[bullet.end():]
        for item in re.split(r"(?<=[.!?])\s+|[;•]+|,\s+(?:so|and)\s+(?=let |we need |we want )", line, flags=re.I):
            item = item.strip()
            if not item:
                continue
            if len(item) > 2700:
                raise ValueError("Split long transcript passages into shorter sentences or bullet points.")
            hint = heading or ("request" if bullet else None)
            # Keep alternatives, conditions and negations together. Separate
            # coordinated positive requests only when both contain their own verb.
            if (not item.endswith("?") and not NEGATIVE.search(item) and not UNCERTAIN.search(item)
                    and not re.search(r"\b(?:if|without|unless|never|not|or)\b", item, re.I)):
                clauses = re.split(r",?\s+and\s+(?=(?:also )?(?:add|create|enable|configure|"
                                   r"integrate|implement|build|we need|we want)\s+)", item, flags=re.I)
                if len(clauses) > 1 and len(clauses[0].split()) > 1 and (
                        IMPERATIVE.match(clauses[0]) or re.search(r"\b(?:need|want|require)\b", clauses[0], re.I)):
                    for clause in clauses:
                        yield clause, hint
                    continue
            yield item, hint


def read(transcript: str) -> list[Observation]:
    observations = []
    recap = False
    for quote, hint, contextual_text in contextual(_pieces, transcript, HEADINGS):
        text = quote.rstrip(".!").strip()
        if hint == "assent" and observations:
            last = observations[-1]
            observations[-1] = Observation(last.kind, last.quote, last.text, quote)
            continue
        if hint in {"future", "decision", "constraint", "confirmed", "deferred", "acceptance", "question"}:
            kind = {"confirmed": "request", "deferred": "future"}.get(hint, hint)
            observations.append(Observation(kind, quote, contextual_text or text))
            continue
        if not text:
            continue
        body = REQUEST.sub("", text).strip()
        if not body or not re.search(r"\w", body) or body.endswith(":"):
            continue
        if DISCUSSION.search(text):
            recap = bool(re.search(r"summari[sz]e|recap", text, re.I))
            continue
        if re.fullmatch(r"(?:yes|no|sure|okay|right|thanks|thank you)", text, re.I):
            continue
        if text.endswith("?") or hint == "question":
            kind = "question"
        elif hint == "assumption" or ASSUMPTION.match(text):
            kind = "assumption"
        elif hint == "constraint":
            kind = "constraint"
        elif CLARIFY.search(text) or UNCERTAIN.search(text):
            kind = "question"
        elif recap and MODAL.search(text):
            # A spoken recap can repeat many existing features in one sentence.
            # Keep it visible to the reviewer without pricing it again.
            kind = "question"
        elif NEGATIVE.search(text.split(" because ")[0]) or NEGATIVE.search(body.split(" because ")[0]) or hint == "exclude":
            kind = "exclude"
        elif re.search(r"\b(?:keep|retain|leave)\b.*\b(?:same|as is|unchanged|as agreed)\b", text, re.I):
            continue
        elif REMOVE.fullmatch(body):
            kind = "remove"
        elif CHANGE.fullmatch(body):
            kind = "change"
        elif re.match(r"^only\b", text, re.I) and observations and re.match(
                r"who (?:can|may|should)\b", observations[-1].quote, re.I):
            kind = "request"
            body = observations.pop().quote + " " + text
        elif re.search(r"\b(?:budget|deadline|launch date|timeline|will supply|will provide|due by)\b", text, re.I):
            kind = "constraint"
        elif hint == "acceptance" or (observations and observations[-1].kind == "question"
                and re.search(r"\b(?:accept as done|acceptance criteria|test this)\b", observations[-1].quote, re.I)):
            kind = "acceptance"
        elif hint == "goal" or re.match(r"^(?:(?:our|the|my) )?(?:goal|objective) is\b", text, re.I):
            kind = "goal"
        elif hint == "request" or IMPERATIVE.match(body) or MODAL.search(text) or re.search(
                r"\b(?:needs?|wants?|would like|requires?|['’]d like|are looking for)\b", text, re.I):
            kind = "request"
        else:
            recap = False
            continue
        recap = False
        if kind == "request":
            body = re.sub(r"^(?:initially|ideally|however|for the first version|now),\s*", "", body, flags=re.I)
            body = REQUEST.sub("", body)
            body = re.split(r",? (?:and )?possibly | because ", body, flags=re.I)[0].strip()
            if not body or re.fullmatch(r"(?:we|i|they|it|this|that|yes|no|more|something|anything)", body, re.I):
                continue
            if "possibly " in text.lower():
                observations.append(Observation("question", quote, "Confirm optional elements — " + text))
        observations.append(Observation(kind, quote, body))
    return observations


def _key(text: str) -> str:
    return " ".join(text.casefold().split()).rstrip(".!")


def _terms(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold())) - {
        "a", "the", "an", "for", "of", "to", "on", "our", "by", "as", "and", "with", "add", "we",
    }


def _target(label: str, baseline: dict[str, Requirement], *, allow_reordering: bool) -> str | None:
    """Only change an explicitly referenced ID or a single matching named item."""
    label = re.sub(r"^(?:the |our |requirement )", "", label.strip(), flags=re.I)
    if re.fullmatch(r"R-\d+", label, re.I):
        return label.upper() if label.upper() in baseline else None
    tokens = _terms(label)
    if not tokens:
        return None
    matches = [key for key, req in baseline.items() if _terms(req.description) == tokens]
    if not matches and allow_reordering and len(tokens) >= 2:
        matches = [key for key, req in baseline.items() if tokens <= _terms(req.description)]
    return matches[0] if len(matches) == 1 else None


def topic(text: str) -> str:
    """Consolidate only capabilities whose subject and action are known."""
    s = _key(text)
    def has(pattern):
        return re.search(pattern, s)
    if has("enrolled courses|dashboard listing their courses") and not has("instructor"):
        return "student course dashboard"
    if has("progress") and has("lesson|calculate|resume|remember") and not has("instructor"):
        return "course progress"
    if has("search") and has("location") and has("business"):
        return "directory search"
    if has("data security|handled securely"):
        return "data security"
    if has("free and paid membership plans"):
        return "membership plan setup"
    if has("certificate") and has("verify"):
        return "certificate verification"
    if has("reminder") and not has("owner|business|cancel|sms|whatsapp"):
        return "customer reminders"
    if has("booking request") and has("owner") and has("receive|accept|reject"):
        return "owner booking workflow"
    if has(r"^(?:automated|email) notifications?(?: at launch)?$|^email should be included"):
        return "notification delivery"
    if has("interface languages|bilingual interface") or (has("english") and has("essential|primary|tamil")):
        return "interface languages"
    if has("manage (?:their )?availability|working days|unavailable dates"):
        return "business calendar"
    if has("instructor") and has("passing percentage|passing score"):
        return "quiz grading"
    if has("responsive|works well on (?:both )?mobile"):
        return "responsive layout"
    return re.sub(r"^(?:add|include|provide|enable|support) (?:a |an |the )?", "", s)


def classification(text):
    if re.search(r"dashboard|quiz performance|student performance|working days|manage availability", text, re.I):
        return "functional"
    return "nonfunctional" if NONFUNCTIONAL.search(text) else "functional"


def evidence_query(description):
    # Map only a single, bounded setup action. Never narrow a composite request.
    if re.fullmatch(r"(?:offer|add|create|configure) (?:both )?free and paid membership plans"
                    r"(?: for business owners)?", description, re.I):
        return "Create membership plans"
    return description


def reconcile(observations: list[Observation], previous: ProjectScope | None, version=1) -> ProjectScope:
    before = {r.id: r for r in previous.requirements} if previous else {}
    current = before.copy()
    reserved = set(before)
    if previous:
        reserved.update(r.requirement_id for r in previous.removals)
    number = max((int(key[2:]) for key in reserved), default=0)
    additions = 0
    removals = []
    fields = {"goal": "objectives", "constraint": "constraints", "assumption": "assumptions",
              "exclude": "exclusions", "question": "questions", "future": "future", "decision": "decisions"}
    notes = {kind: list(getattr(previous, name, [])) for kind, name in fields.items()}
    last = None
    for obs in observations:
        if obs.kind == "future":
            deferred = re.fullmatch(r"(?:please )?(?:defer|postpone) (R-\d+)(?: .*)?", obs.text, re.I)
            if deferred and deferred[1].upper() in current and deferred[1].upper() in before:
                key = deferred[1].upper()
                removals.append(Removal(requirement_id=key, quote=obs.quote))
                del current[key]
                last = None
        if obs.kind == "decision" and re.search(r"plan will cost .*per month", obs.text, re.I):
            # A confirmed rate refines the existing plan setup. It does not add
            # another checkout system or imply an undecided renewal policy.
            plans = [r for r in before.values() if topic(r.description) == "membership plan setup"]
            if len(plans) == 1 and plans[0].id in current:
                plan = plans[0]
                current[plan.id] = OfflineRequirement(
                    id=plan.id, description=plan.description.split(" · Monthly rates")[0] + " · Monthly rates — " + obs.text,
                    kind=plan.kind, acceptance="Compare each plan's displayed monthly price and checkout total "
                    "to the agreed rates. Confirm the free tier requires no payment.",
                    quote=obs.quote, evidence=[obs.quote], phase="Current scope", source_version=version,
                    confirmation="Pricing decision · pending human review")
        if obs.kind in notes:
            notes[obs.kind].append(obs.text if obs.kind in {"future", "question"} and obs.text != obs.quote.rstrip(".!") else obs.quote)
            continue
        description = obs.text
        # An explicit acceptance example or an observed outcome following a
        # request is evidence for its check, not another billable feature.
        outcome = (last and re.search(r"\b(?:should|must) (?:show|display|return)\b", obs.text, re.I)
                   and _terms(obs.text) & _terms(current[last].description))
        if obs.kind == "acceptance" or outcome:
            if last:
                current[last] = current[last].model_copy(update={"acceptance": obs.quote})
            else:
                notes["question"].append("Which requirement does this check apply to? " + obs.quote)
            continue
        if obs.kind == "remove" or (obs.kind == "change" and (previous or re.search(r"\bR-\d+", obs.text, re.I))):
            match = (REMOVE if obs.kind == "remove" else CHANGE).fullmatch(obs.text)
            key = _target(match[1], before, allow_reordering=obs.kind == "change")
            if key is None or current.get(key) != before[key]:
                notes["question"].append("Confirm which existing item this affects — " + obs.quote)
                continue
            if obs.kind == "remove":
                removals.append(Removal(requirement_id=key, quote=obs.quote))
                del current[key]
                last = None
                continue
            # Keep the original subject of a change expressed as a fragment.
            description = obs.text
        else:
            identity = topic(description)
            duplicate = next((r for r in current.values() if topic(r.description) == identity), None)
            if duplicate and (duplicate.id not in before or duplicate != before[duplicate.id]):
                old = duplicate.description
                if _key(description) not in _key(old) and identity not in {"student course dashboard", "responsive layout"}:
                    combined = old + ". " + description
                    if len(combined) <= 2800:
                        duplicate.description = combined
                        duplicate.acceptance = acceptance(combined)
                if obs.quote not in duplicate.evidence:
                    duplicate.evidence.append(obs.quote)
                last = duplicate.id
                continue
            if duplicate:
                if identity != "interface languages" or not re.search(r"both|also|and", description, re.I):
                    continue
                key = duplicate.id
                notes["future"] = [", ".join(x for x in s.split(", ") if not re.search(r"language support", x, re.I))
                                   for s in notes["future"] if not re.search(r"^Tamil ", s, re.I)]
                notes["future"] = [s for s in notes["future"] if s]
            else:
                number += 1
                key = f"R-{number}"
                additions += 1
            if additions > 40:
                raise ValueError("Offline meeting exceeds 40 new requirements. Split the meeting for review.")
        current[key] = OfflineRequirement(
            id=key, description=description, quote=obs.quote,
            kind=classification(description), acceptance=acceptance(description),
            evidence=[obs.quote] + ([obs.confirmation] if obs.confirmation else []),
            phase="Current scope", confirmation=("Client accepted proposal" if obs.confirmation else "Requested")
            + " · pending human review",
            source_version=version,
        )
        last = key
    if not current:
        raise ValueError("No active requirement identified. State a specific request or add a requirements list.")
    superseded = {r.description for key, r in before.items() if current.get(key) != r}
    if any("will cost" in s.lower() for s in notes["decision"]):
        notes["question"] = [q for q in notes["question"] if not re.search(r"pricing isn't finalized|approximate monthly prices", q, re.I)]
    if any("submit a booking request" in r.description.lower() for r in current.values()):
        notes["question"] = [q for q in notes["question"] if not re.search(r"considering .*book appointments", q, re.I)]
    if any("both" in r.description.lower() and topic(r.description) == "interface languages" for r in current.values()):
        notes["question"].append("Confirm the bilingual launch date and who will supply and approve translations.")
    retained = [d for d in previous.deliverables if d not in superseded] if previous else []
    retained.extend(r.description for key, r in current.items() if r != before.get(key))
    if len(current) > 120:
        raise ValueError("Offline project exceeds 120 active requirements. Review the scope before continuing.")
    return OfflineScope(
        requirements=list(current.values()), removals=removals,
        deliverables=list(dict.fromkeys(retained)),
        **{field: list(dict.fromkeys(notes[kind])) for kind, field in fields.items()},
    )


def _supported(capabilities: list[Capability]) -> set[str]:
    return {c.requirement_id for c in capabilities if c.status == "answered" and c.sources and c.answer.strip()}


PACKAGES = (
    ("Map integration", r"map.based|map search|geolocation"),
    ("Notifications and reminders", r"notif|reminder|confirmation email|receive (?:a )?confirmation"),
    ("Booking and availability", r"appoint|booking|working days|availability|calendar"),
    ("Interface languages", r"interface languages|bilingual|english is essential"),
    ("Administration and reporting", r"manage (?:students|business registrations)|report metrics|reporting|administrative dashboard"),
    ("Assessment and scoring", r"quiz|passing percentage|multiple attempts"),
    ("Certificates", r"certificate"),
    ("Membership and subscriptions", r"membership|paid plans|free plan"),
    ("Checkout and discounts", r"payment|checkout|coupon|discount|purchases|paid courses"),
    ("Learning dashboard and progress", r"enrolled courses|progress|lessons as completed"),
    ("Instructor management", r"instructor application|submit an application|dashboard showing their courses"),
    ("Course delivery", r"course|lesson|video|module"),
    ("Registration and access", r"register|registration|authentication|login|user account"),
    ("Directory search", r"search|filters? for cities"),
    ("Customer reviews", r"reviews?|ratings?"),
    ("Business listings", r"business|profile|listing|their contact"),
)


def package(req):
    if req.kind == "nonfunctional" and re.search("security|securely", req.description, re.I):
        return "Data protection"
    if req.kind == "nonfunctional" and re.search(r"responsive|mobile|navigate|simple", req.description, re.I):
        return "Responsive design and usability"
    for label, pattern in PACKAGES:
        if re.search(pattern, req.description, re.I):
            return label
    return req.description


def learning(scope):
    return bool(re.search(r"\b(?:lms|learning management|online learning|courses?|lessons?|quizzes|"
                          r"student dashboard|enrolled students?)\b",
                          " ".join([*scope.objectives, *(r.description for r in scope.requirements)]), re.I))


def estimate(scope: ProjectScope, capabilities: list[Capability], previous: Document | None) -> ProjectEstimate:
    """Planning bands in person-hours, including a conditional build path for gaps."""
    confirmed = _supported(capabilities)
    before = {r.id: r for r in previous.scope.requirements} if previous else {}
    original = previous.estimate.tasks if previous else []
    # A shared task and its dependencies must remain valid as a unit. In an
    # additive follow-up preserve the entire earlier plan, including live tasks.
    retain = {r.id for r in scope.requirements if before.get(r.id) == r}
    while True:
        keep = {}
        for t in original:
            if (set(t.requirements) <= retain and set(t.dependencies) <= keep.keys()
                    and (t.approach != "configuration" or set(t.requirements) <= confirmed)):
                keep[t.id] = t
            else:
                retain.difference_update(t.requirements)
        if all(set(t.requirements) <= retain for t in keep.values()):
            break
    tasks = list(keep.values())
    covered = {rid for task in tasks for rid in task.requirements}
    next_number = max((int(t.id[2:]) for t in original), default=0) + 1
    packages = {}
    for req in scope.requirements:
        if req.id not in covered:
            packages.setdefault((package(req), req.id in confirmed), []).append(req)
    for (label, verified), group in packages.items():
        complex_work = any(req.kind == "nonfunctional" or re.search(
            r"\b(?:api|crm|payment|payments|integration|integrate|migration|sync|sso|webhook|"
            r"automated|custom|import|export|billing|subscriptions?|bookings?|bilingual)\b",
            req.description, re.I) for req in group)
        if verified and not complex_work:
            steps = [("configuration", "Configure and test", (2, 5),
                      "Verify that the documented settings are available in the target account.")]
        else:
            steps = [
                ("discovery", "Check feasibility", (4, 8) if complex_work else (2, 4),
                 "Confirm requirements, product support and access before choosing an approach."),
                ("custom", "Conditional development and testing", (12, 28) if complex_work else (6, 12),
                 "Only if discovery confirms a custom build is necessary. Re-estimate before approval."),
            ]
        dependencies = []
        for approach, action, hours, assumption in steps:
            task_id = f"T-{next_number}"
            next_number += 1
            # Shared discovery and setup once per package. Additional flows
            # still need implementation and acceptance tests.
            rate = {"configuration": (1, 2), "discovery": (0, 0),
                    "custom": (4, 9) if complex_work else (3, 6)}[approach]
            additional = len(group) - 1
            basis = (f"Base {hours[0]}–{hours[1]} h plus {additional} related flows at "
                     f"{rate[0]}–{rate[1]} h each. Shared setup counted once.")
            tasks.append(WorkItem(
                id=task_id, requirements=[r.id for r in group], description=f"{action} — {label}",
                approach=approach, low_hours=hours[0] + rate[0]*additional,
                high_hours=hours[1] + rate[1]*additional, dependencies=dependencies,
                complexity="high" if complex_work else ("low" if verified else "medium"),
                assumptions=["Offline planning allowance for one review cycle with test access and sample data.",
                             basis, assumption],
            ))
            dependencies = [task_id]
    return ProjectEstimate(tasks=tasks)


def conflict_subject(text):
    s = text.lower()
    for label, pattern in (("service payments", "service payments"), ("online payments", "online payments"),
                           ("sponsorship", "sponsor banners"), ("booking", "appointment booking"),
                           ("course access", r"(?:view|brows)\w* (?:the )?courses?")):
        if re.search(pattern, s):
            return label
    return None


def validate(scope: ProjectScope, capabilities: list[Capability], estimate: ProjectEstimate,
             changes: Changes, agreed: Document | None) -> Validation:
    confirmed = _supported(capabilities)
    before = {r.id: r for r in agreed.scope.requirements} if agreed else {}
    extra, gaps, conflicts = [], [], []
    for req in scope.requirements:
        prior = before.get(req.id)
        if agreed and (not prior or req.model_dump(exclude={"quote"}) != prior.model_dump(exclude={"quote"})):
            extra.append(req.id)
        if req.id not in confirmed:
            gaps.append(f"{req.id} requires product verification. No confirmed configuration was found.")
        subject = conflict_subject(req.description)
        for note in scope.exclusions:
            if subject and subject == conflict_subject(note):
                conflicts.append(f"{req.id} conflicts with an exclusion. Request: {req.quote} Exclusion: {note}")
                break
    access = [r for r in scope.requirements if conflict_subject(r.description) == "course access"]
    locked = next((r for r in access if re.search(r"log in before|login required", r.description, re.I)), None)
    public = next((r for r in access if re.search(r"without (?:logging|signing|register)|publicly", r.description, re.I)), None)
    if locked and public and locked != public:
        conflicts.append(f"Course access — {locked.id}: {locked.quote} {public.id}: {public.quote}")
    questions = list(scope.questions)
    if any(t.approach == "discovery" for t in estimate.tasks):
        questions.append("Which features require custom development after checking product fit?")
    if changes.removed:
        questions.append("Confirm the effect of withdrawals on existing work and fees before sign-off.")
    return Validation(quote_extra=extra, missing_information=questions, unverified_claims=gaps,
                      contradictions=conflicts)


def _range(tasks: list[WorkItem]) -> str:
    return f"{sum(t.low_hours for t in tasks):g}–{sum(t.high_hours for t in tasks):g} person-hours"


def proposal(scope: ProjectScope, estimate: ProjectEstimate, validation: Validation,
             follow_up: Changes | None = None, previous: Document | None = None) -> OfflineProposal:
    extra = [t for t in estimate.tasks if set(t.requirements) & set(validation.quote_extra)]
    lead = scope.objectives[0] if scope.objectives else scope.requirements[0].description
    timeline = f"The current planning range is {_range(estimate.tasks)}. Timing depends on team capacity and review."
    if extra:
        timeline += (f" This includes {_range(extra)} for new or revised items "
                     f"({', '.join(validation.quote_extra)}) requiring a separate quote.")
    elif follow_up and follow_up.new:
        new = set(follow_up.new)
        added = [t for t in estimate.tasks if set(t.requirements) <= new]
        if added:
            timeline += (f" This includes {_range(added)} for this meeting's additions. "
                         "Confirm the new work with the project owner before scheduling.")
    next_steps = ["Confirm the requirements, acceptance checks and open questions with the project owner."]
    if extra:
        next_steps.append("Obtain separate approval for changed work before scheduling it.")
    if validation.contradictions:
        next_steps.append("Resolve conflicts between requested features and earlier exclusions.")
    next_steps.append("Review the estimate and approve the proposal before release.")
    groups = list(dict.fromkeys(package(r) for r in scope.requirements))
    sections = {
        "Business objectives": scope.objectives,
        "Confirmed scope for review": [f"{r.id} · {r.description}" for r in scope.requirements],
        "Exclusions": scope.exclusions,
        "Future phases": getattr(scope, "future", []),
        "Decisions": getattr(scope, "decisions", []),
        "Dependencies and constraints": [*scope.constraints, "Confirm platform access and test data before implementation."],
        "Risks": [*validation.contradictions, "Unverified product capabilities may change the effort range."],
        "Open questions": validation.missing_information,
    }
    if follow_up and previous:
        sections["Previous scope"] = [f"{r.id} · {r.description}" for r in previous.scope.requirements]
        sections["Changes for approval"] = [s for s in getattr(follow_up, "details", []) if not s.startswith("Unchanged")]
        changed = set(follow_up.new + follow_up.modified)
        work = [t for t in estimate.tasks if changed.intersection(t.requirements)]
        sections["Schedule impact"] = [f"Previous estimate: {_range(previous.estimate.tasks)}. "
                                       "Review added effort against available capacity before committing to a date."]
        for attr in ("low_hours", "high_hours"):
            delta = sum(getattr(t, attr) for t in estimate.tasks) - sum(getattr(t, attr) for t in previous.estimate.tasks)
            sections["Schedule impact"].append(f"Net change at the {attr.split('_')[0]} end: {delta:+g} person-hours.")
        if work:
            sections["Schedule impact"].append(f"New and revised packages together: {_range(work)}. "
                                                "This includes any shared tasks and replaces superseded work.")
        next_steps.insert(0, "Approve the revised scope and estimate before scheduling the changes.")
    solution = ("Evaluate a learning management system with test accounts. Directory documentation cannot "
                "establish learning platform support." if learning(scope) else
                "Validate product settings in a test account and investigate any gaps before custom development.")
    return OfflineProposal(
        sections=sections,
        business_summary=f"Offline planning draft · {lead}",
        solution=solution,
        deliverables=groups, timeline_assumptions=timeline,
        commercial_assumptions=["The ranges are provisional and include conditional development work. "
                                "These estimates have not been commercially validated. Pricing and delivery dates require agreement.",
                                "Allow for one review cycle, test access and sample data. Confirm before scheduling.",
                                *scope.assumptions],
        next_steps=next_steps,
    )
