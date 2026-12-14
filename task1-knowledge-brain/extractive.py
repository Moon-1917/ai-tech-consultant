"""Conservative help-center search hints and source span extraction.

The vocabulary identifies help-center sections, never a URL, a price or a
sequence of UI commands. If the required passages change, decline the recipe.
"""
from dataclasses import dataclass
import re
import unicodedata


def normalize(text):
    return " ".join(re.findall(r"[\w]+", unicodedata.normalize("NFKC", text).casefold()))


def visual_question(q):
    return bool(re.search(r"\b(screenshots?|screen shots?|pictured|shown on screen|(?:in|from|on) (?:the |this )?image)\b", normalize(q)))


def clarify(question):
    q = normalize(question)
    if visual_question(q):
        return None
    if re.fullmatch(r"(?:how (?:do|can) i |how to |i (?:want|need) to |can i )?(?:change|switch|update|edit|modify) (?:my |a |the )?(?:membership )?(?:plan|subscription)s?(?: in brilliant directories)?", q):
        return ("Are you editing a plan as an administrator, assigning a different plan to a member, "
                "or changing your own subscription as a member?")
    if re.fullmatch(r"(?:how (?:do|can) i |how to )?(?:troubleshoot|fix|resolve) (?:a |my )?membership (?:problem|issue|error)s?", q):
        return "Which part of membership is failing — signup, billing, login or changing plans? What message appears?"
    if re.fullmatch(r"(?:how (?:do|can) i |how to )?(?:manage|edit|change|set) member permissions", q):
        return "Which permissions do you mean — publishing posts, accessing member features or an administrator’s role?"
    return None


# Prefer these topical sections when the user specifies the corresponding
# action. Term coverage below also prevents appending an unsupported constraint.
SECTIONS = {
    "product": [("directories.*license", "managed saas")],
    "build": [("directories.*license", "website widgets"), ("directories.*license", "website database")],
    "plans": [("membership plans overview", "plan details"), ("membership plans overview", "pricing this section displays lead pricing"),
              ("membership plans overview", "post publishing")],
    "create": [("claimable business listings", "create the claim listing plan"),
               ("membership plans.*sign ups", "account type select"),
               ("membership plans.*sign ups", "select the form new members"),
               ("create new membership plans", "create a test member")],
    "edit": [("membership plans overview", "editing membership plans"),
             ("membership plans overview", "search by keyword"), ("membership plans overview", "documentation for each tab"),
             ("create new membership plans", "navigate to the admin")],
    "assign": [("quick edit.*members", "quick edit section"), ("quick edit.*members", "membership plan displays all membership plans")],
    "member": [("upgrades.*members perspective", "members can change their own")],
    "free": [("membership plans.*sign ups", "account type select"),
             ("membership plans.*sign ups", "selecting the free option")],
    "billing_issue": [("transaction history", "unsuccessful transactions require manual follow"),
                      ("member signups errors", "an error message displaying the payment gateway response")],
    "visibility": [("member search result issues", "require complete profiles setting"),
                   ("listing is not public", "member is in a non searchable membership plan")],
    "activation": [("setup upgrade downgrade options", "account status after the upgrade"),
                   ("manually approve new member signups", "account status as")],
    "status": [("upgrades.*members perspective", "members can see their invoices")],
    "subscriptions": [("finance search subscriptions", "filters to search and edit subscriptions"),
                      ("edit update subscriptions", "subscriptions must be edited individually")],
    "profile": [("design settings member profile pages", "modify the layout of member profile pages")],
    "price": [("membership plans.*sign ups", "this article covers"),
              ("membership plans.*sign ups", "monthly price entering"),
              ("membership plans.*sign ups", "yearly price members"),
              ("membership plans.*sign ups", "preferred payment term select"),
              ("add membership plans", "join page it is important")],
    "members": [("search members overview", "access the section")],
    "design": [("design settings.*main design", "visual guide of the main design"),
               ("design settings.*main design", "use the color picker")],
    "payments": [("setting up a payment gateway", "set up an account"),
                 ("setting up a payment gateway", "add new payment gateway"),
                 ("setting up a payment gateway", "account credentials each gateway"),
                 ("setting up a payment gateway", "verify active status")],
    "publishing": [("membership plans.*post publishing", "navigate to finance"),
                   ("membership plans.*post publishing", "can post if")],
}

COMMON = set("""how do does can could i my me we our it what is are work works in the a an to as
for of with on s you tell about brilliant directories admin administrator by from where and or but change
changing set setting settings up setup create add new edit editing switch different modify update
configure managed manage own myself please want need would like available options""".split())


def intent(question):
    q = normalize(question)
    terms = set(q.split()) - COMMON
    # Only match a single documented goal. Unexpected qualifiers must not be
    # ignored, especially when a customer asks for their own payment outcome.
    focus = terms - {"member", "members", "their", "my", "should", "when", "why", "happens",
                     "there", "any", "after", "before", "being", "be", "one", "make", "those",
                     "that", "this", "these", "them", "if", "using", "and", "or"}
    if focus & {"membership", "plan", "plans"} and "free" in focus and focus <= {
            "membership", "plan", "plans", "free", "type", "account"}:
        return "free"
    if focus & {"payments", "payment", "billing", "transaction", "transactions"} and focus & {
            "failed", "failing", "failures", "failure", "fails", "fail", "declined", "unsuccessful"} and focus <= {
            "payments", "payment", "billing", "transaction", "transactions", "failed", "failing", "failures",
            "failure", "fails", "fail", "declined", "unsuccessful", "troubleshoot", "fix", "signup", "during",
            "upgrade", "membership", "plan", "checkout", "issues", "issue", "error", "errors"}:
        return "billing_issue"
    if focus & {"profile", "listing", "listings", "profiles"} and focus & {
            "missing", "visible", "appear", "appearing", "show", "showing", "hidden", "visibility", "public"} and focus <= {
            "business", "profile", "listing", "listings", "profiles", "search", "directory", "results",
            "missing", "visible", "appear", "appearing", "show", "showing", "hidden", "visibility",
            "public", "not", "isn", "t", "doesn", "find", "website", "site", "reasons", "troubleshoot"}:
        return "visibility"
    if focus & {"membership", "account", "plan"} and focus & {"activated", "activation", "active", "approval", "activate"} and focus <= {
            "membership", "account", "plan", "activated", "activation", "active", "approval", "activate", "automatically",
            "payment", "upgrade", "upgrading", "signup", "successful", "require", "required", "automatic", "manual",
            "immediately", "confirmed", "paid", "become", "will", "an"} and not re.search(r"\b(?:was|has|did|is my|will my)\b", q):
        return "activation"
    if focus & {"check", "view", "see", "verify"} and focus & {"payment", "payments", "billing", "invoices", "membership"} and focus <= {
            "payment", "payments", "billing", "invoices", "membership", "history", "status", "plan", "upgrade",
            "check", "view", "see", "verify", "details", "current", "dashboard"}:
        return "status"
    if focus == {"subscriptions"} and re.search(r"\b(?:manage|update|edit)\b", q):
        return "subscriptions"
    if focus & {"listing","listings","profiles","profile"} and focus <= {
            "customize","customise","business","profile","profiles","listing","listings","layout","design","pages"} and re.search(
            r"\b(?:customize|customise|layout|design)\b", q):
        return "profile"
    if not terms and "brilliant directories" in q:
        return "product" if re.search(r"\b(what|about)\b", q) else None
    if terms == {"build"} and "brilliant directories" in q:
        return "build"
    if terms and terms <= {"membership","plans","plan","members","member","assigned","assign","reassign",
                           "another","subscription","upgrade","downgrade","move","pricing","price","prices",
                           "rates","billing","monthly","yearly","cost","paid","free","dashboard","their"}:
        if terms & {"pricing","price","prices","rates","cost"} and "membership" in terms:
            return "price"
        if terms <= {"member","members"} and "manage" in q:
            return "members"
        if not terms & {"plan","plans","subscription","membership"}:
            return None
        if terms & {"assigned","assign","reassign","another","move"} or "member s" in q:
            return "assign"
        if "as a member" in q or "my own" in q or "member dashboard" in q or (
                terms & {"upgrade","downgrade"} and ("my" in q or "their" in q)):
            return "member"
        if re.search(r"\b(create|add|new)\b", q):
            return "create"
        if re.search(r"\b(edit|modify|update|change|editing)\b", q) and "admin" in q:
            return "edit"
        if "work" in q or q.startswith("what are"):
            return "plans"
    if terms and terms <= {"directory","website","site","design","customize","customise","main","layout","appearance"} and re.search("design|customi[sz]e|appearance", q):
        return "design"
    if terms and terms <= {"payments","payment","gateways","gateway","connect","process"} and "payment" in q:
        return "payments"
    if terms and terms <= {"member","members","permissions","post","posts","publishing","publish","allow","membership","plans","plan"} and terms & {"post","posts","publishing","publish"}:
        return "publishing"
    return None


def preferred(rows, topic):
    """Return matching passages in workflow order, without duplicates."""
    seen = set()
    for section, (title, passage) in enumerate(SECTIONS.get(topic, [])):
        for i, row in enumerate(rows):
            if (i not in seen and row["kind"] == "text" and re.search(title, row["heading"])
                    and passage in row["plain"]):
                seen.add(i)
                yield i, section
                break


@dataclass
class Extract:
    answer: str
    ids: list[str]
    partial: bool = False


def clean(value):
    value = re.sub(r"\s+([,.:;])", r"\1", " ".join(value.split()))
    return value.strip().rstrip(": ")


def extract(question, evidence):
    """Only copy spans actually present. Keep missing mandatory evidence fatal."""
    topic = intent(question)
    by_section = {e["section"]: e for e in evidence if e.get("section") is not None}
    ids = []

    def span(index, pattern):
        item = by_section[index]
        match = re.search(pattern, item["text"], re.I)
        if not match:
            raise KeyError("required passage missing")
        ids.append(item["id"])
        return clean(match.group(1))

    def numbered(steps, intro="", note=""):
        lines = [f"{i}. {step}" for i, step in enumerate(steps, 1)]
        return "\n".join(s for s in [intro, *lines, note] if s)

    try:
        partial = False
        if topic == "product":
            result = span(0, r"(Although [^.]*managed SaaS platform[^.]*\.)")
        elif topic == "build":
            result = "\n".join([span(0,r"(Brilliant Directories provides [^.]+\..*?For example, [^.]+\.)"),
                                span(1,r"(Every Brilliant Directories license [^.]+\.[^.]+\.)")])
            partial = True
        elif topic == "plans":
            result = "\n".join([span(0,r"(Membership Plan Type: [^.]+?\.)"),
                                span(1,r"(This section displays lead pricing [^.]+\.)"),
                                span(2,r"(This section displays all post types [^.]+\.)")])
        elif topic == "create":
            # The start of the procedure comes from a worked example. Stop
            # before its example-specific title or claim-account instructions.
            result = numbered([
                span(0,r"(Finance\s*>>\s*Membership plans\s*>>\s*Click on Membership plan\s*\+)"),
                span(0,r"(For this new membership plan, add a title)"),
                span(1,r"(Select whether this membership plan .*?)(?: The claim option|\.)"),
                span(2,r"(Select the form new members [^.]+\.)"),
                span(3,r"(When everything has been set up, create a test member\.[^:]+)"),
            ], "The documentation gives this setup sequence.",
               span(1,r"(The claim option will only appear [^.]+\.)"))
        elif topic == "edit":
            result = numbered([span(3,r"(Navigate to the admin and click Finance .*?\.)"),
                               span(1,r"(This feature allows admins .*?search bar\.)"),
                               span(0,r"(Membership plans can be edited [^.]+\.)")],
                              by_section[0]["title"],span(0,r"(The membership plan settings [^:]+)") +
                              " — " + re.sub(r"\d+\. ", " · ",span(2,r"section (1\. Sign Ups .*)")).strip(" ·"))
        elif topic == "assign":
            result = numbered([span(0,r"(My Members .*?Actions dropdown)"),
                               span(1,r"^(Membership Plan).*") + " — " + span(1,r"(The administrator may reassign [^.]+\.)")],
                              span(0,r"(The Quick Edit module provides [^.]+\.)"),
                              span(1,r"(Changing the Membership Plan assigned.*?separately\.)"))
        elif topic == "member":
            steps = [span(0, r"1\. (Click .*?Dashboard):"),
                     span(0, r"2\. (Select the new membership plan .*?\(2\)\.)"),
                     span(0, r"3\. (Select a payment option .*?Click Change Membership Plan \(3\)\.)"),
                     span(0, r"4\. (An Order Summary .*?current plan\.)")]
            result = numbered(steps, span(0,r"(The Change Membership Plan button only appears .*?set up)"),
                              span(0,r"(How the amount is calculated [^.]+\.)"))
        elif topic == "free":
            result = numbered([span(0, r"1\. (Account Type Select whether this membership plan .*?)(?: The claim option|\.)")
                               .replace("Type Select", "Type — Select"),
                               span(1, r"(selecting the [\"‘“]?Free[\"’”]? option [^.]+paid membership plans\.)").capitalize()],
                              by_section[0]["title"])
        elif topic == "billing_issue":
            result = "\n".join([
                "For an unsuccessful invoice payment",
                span(0, r"(Since the billing system attempts .*?unsuccessful transactions require manual follow-up\.)"),
                "For a paid signup",
                span(1, r"(If a person enters incorrect credit card information .*?payment gateway response will appear):") + ".",
                "A loading screen alone does not establish a charge or a decline. "
                "Please provide the time and any error message for review, without card details."
            ])
        elif topic == "visibility":
            result = numbered([
                span(0, r"(the member itself may not be active .*?not searchable):").capitalize() + ".",
                span(1, r"(It is important to check the Finance .*?searchable):") + ".",
                span(0, r"(Another possible setting .*?Require Complete Profiles setting\. When this setting is enabled, [^.]+\.)")
            ], "Possible causes to check with the directory administrator")
        elif topic == "activation":
            result = "\n".join([
                "After an upgrade, the plan setting determines the account status.",
                *[span(0, rf"({label} Member [^.]+\.)").replace(" Member ", " — Member ", 1)
                  for label in ("Active Account", "Inactive Account", "Same Status Before Upgrading", "On Hold, Requires Admin Approval")],
                "For a new signup, manual approval can also be configured per plan.",
                span(1, r"(When this option is chosen, if members sign up, [^.]+manually approves them\.)"),
                "The directory administrator can confirm which setting applies to your plan."
            ])
        elif topic == "status":
            result = numbered([span(0, r"5\. (A success message appears when the plan change is processed):") + ".",
                               span(0, r"6\. (The member.s dashboard shows the new plan\.)"),
                               span(0, r"7\. (Members can see their invoices .*?Members tab\)\.)")],
                              "For a membership change")
        elif topic == "subscriptions":
            result = "\n".join([span(0, r"(The Search Subscriptions page provides .*?admin area of a site\.)"),
                                span(1, r"(Currently, subscriptions must be edited individually .*?currently available\.)")])
        elif topic == "profile":
            result = span(0, r"(This article reviews .*?To edit these settings navigate to .*?Profile Pages\s*\.)")
        elif topic == "price":
            region = span(0,r"tab \(1\) of (Finance .*?Edit)\s*:")
            tab = span(0,r'available in the ["‘“]([^"’”]+)["’”] tab')
            result = numbered([region + " » " + tab, span(1,r"(Monthly Price Entering [^.]+\.)").replace("Price Entering","Price — Entering"),
                               span(2,r"\d+\. (Yearly Price Members [^.]+\.[^.]+\.)").replace("Price Members","Price — Members"),
                               span(3,r"\d+\. (Preferred Payment Term Select .*?\)\.)").replace("Term Select","Term — Select")],
                              "The guide describes signup prices by billing period.",
                              span(4,r"(It is important .*?pricing page\s*\.)"))
        elif topic == "members":
            result = numbered([span(0,r"(Navigate to My Members [^.]+\.)"),span(0,r"(Click Search Members\s*\.)")],
                              span(0,r"(It provides access [^.]+\.)"))
        elif topic == "design":
            result = numbered([span(0,r"navigate to: (.+?) Click on"),span(0,r'(Click on .*?toggle it open)').replace(' " module','" module'),
                               span(1,r"(Body Background Use the Color Picker .*?\.)").replace("Background Use", "Background — Use")],
                              by_section[0]["title"])
        elif topic == "payments":
            result = numbered([span(0,r"(If the website [^.]+\.)"),
                               span(1,r"(Navigate to Finance [^.]+\..*?desired gateway\.)"),
                               span(2,r"(Each gateway requires [^.]+\.)"),
                               span(3,r'(Verify " Active " Status Complete a test transaction [^.]+\.)').replace('" Active " Status Complete','"Active" Status — Complete')],
                              note=span(2,r"(Keep in mind that the payment gateway [^.]+\.)"))
        elif topic == "publishing":
            result = numbered([span(0,r"(Navigate to Finance .*?): From here"),
                               span(0,r"(From here, go to .*?)$"),span(1,r"(CAN POST: .*?types of posts\.)")])
        else:
            return general_extract(question, evidence)
        return Extract(result,list(dict.fromkeys(ids)),partial)
    except KeyError:
        return None


def general_extract(question, evidence):
    """Copy tightly matched source sentences for other supported questions."""
    words = set(normalize(question).split()) - COMMON
    if len(words) < 2:
        return None
    # A general product guide cannot establish what happened to one customer's
    # payment or account. Keep those requests in human review.
    if re.search(r"\b(?:my|your)\b.{0,45}\b(?:payment|invoice|transaction|account|membership|subscription|profile|listing)\b"
                 r".{0,45}\b(?:paid|received|active|activated|approved|processed|successful|failed|visible|status)\b",
                 question, re.I):
        return None

    aliases = {"mailboxes":"mailbox", "newsletters":"newsletter", "directories":"directory",
               "tiers":"tier", "categories":"category", "headers":"header", "forwarders":"forwarder",
               "profiles":"profile", "members":"member", "charges":"charge", "invoices":"invoice",
               "actions":"action", "rules":"rule", "suggestions":"suggestion", "fields":"field",
               "results":"result", "statuses":"status", "accounts":"account", "subscriptions":"subscription"}
    words = {aliases.get(word, word) for word in words}
    threshold = max(2, len(words) // 3)

    for item in evidence:
        if item.get("kind") != "text" or item["score"] < 0.14:
            continue
        sentences = [clean(s) for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])", item["text"])
                     if 28 <= len(s.strip()) <= 650]
        ranked = []
        for sentence in sentences:
            sentence_terms = {aliases.get(word, word) for word in normalize(sentence).split()}
            title_terms = {aliases.get(word, word) for word in normalize(item["title"]).split()}
            overlap = len(words & sentence_terms)
            title_overlap = len(words & title_terms)
            if overlap >= threshold:
                ranked.append((overlap * 3 + title_overlap, overlap, sentence))
        ranked.sort(key=lambda value: (-value[0], -value[1], len(value[2])))
        if ranked:
            chosen = []
            for _, _, sentence in ranked:
                if sentence not in chosen:
                    chosen.append(sentence)
                if len(chosen) == 2:
                    break
            coverage = len(words & {aliases.get(word, word)
                                    for sentence in chosen for word in normalize(sentence).split()})
            # A source that mentions only the supported half of a compound
            # request must not be used to answer the unsupported half (for
            # example, plan changes plus forcing a refund).
            if coverage < max(threshold, (len(words) * 3 + 4) // 5):
                continue
            # The reply is verbatim source text; it does not paraphrase a weak
            # match or claim a customer-specific outcome.
            return Extract("Relevant documentation:\n" + "\n".join(chosen), [item["id"]],
                           partial=coverage < max(threshold, (len(words) + 1) // 2))
    # Preserve the previous numbered-procedure fallback for narrowly titled
    # how-to pages whose workflow is present as an ordered list.
    if re.search(r"\bhow\b", question, re.I):
        for item in evidence:
            if item.get("kind") != "text" or item["score"] < 0.32:
                continue
            if not words <= set(normalize(item["title"]).split()):
                continue
            steps = re.findall(
                r"(?:^|\s)([1-9])\.\s+((?:Open|Click|Navigate|Select|Go to|Enter|Choose|Save)\b[^.]{6,200}\.)",
                item["text"], re.I)
            if len(steps) >= 2 and [int(i) for i, _ in steps] == list(range(1, len(steps) + 1)):
                return Extract("\n".join(i + ". " + text for i, text in steps), [item["id"]], partial=True)
    return None
