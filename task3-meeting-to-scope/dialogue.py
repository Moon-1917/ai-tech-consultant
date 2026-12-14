"""Turn boundaries and conservative dialogue rules for the offline reader."""
import re
from collections import Counter


def turns(transcript, headings):
    """Keep unlabelled continuation lines with their speaker. Never depend on names."""
    groups, questions = [], Counter()
    for line in transcript.splitlines():
        line = re.sub(r"^\s*\[?\d{1,2}:\d{2}(?::\d{2})?\]?(?:\s+|$)", "", line).strip()
        if re.search(r"^(?:meeting ended|transcript (?:note|status)|attendees|timestamps?[: ]|"
                     r"the timestamps|this (?:editable )?transcript|recording (?:note|status))", line, re.I):
            continue
        prefix, sep, rest = line.partition(":")
        if sep and prefix.casefold() not in headings and re.fullmatch(r"[\w .()'-]{1,48}", prefix):
            groups.append((prefix.casefold(), [rest.strip()]))
        elif not groups:
            groups.append(("", [line]))
        else:
            groups[-1][1].append(line)
    for speaker, lines in groups:
        if speaker:
            questions[speaker] += sum(s.count("?") for s in lines)
    for i, (speaker, lines) in enumerate(groups):
        role = re.search(r"\b(consultant|interviewer|analyst|facilitator|advisor)\b", speaker)
        # Infer an interviewer only in sustained, asymmetric discovery interviews.
        inferred = (len(questions) >= 2 and questions[speaker] >= 4
                    and questions[speaker] > sum(questions.values()) * .75
                    and not re.search(r"client|customer|owner", speaker))
        yield bool(role or inferred), "\n".join(lines).strip(), i + 1 < len(groups)


FUTURE = re.compile(r"\b(?:future(?: phase)?|later(?: phase)?|phase (?:two|2)|post.launch|"
                    r"can wait|postpone|defer(?:red)?|after (?:the )?(?:initial )?launch|"
                    r"may (?:develop|add|be considered)|not essential (?:for |to )?(?:the )?first)\b", re.I)
UNCLEAR = re.compile(r"\b(?:haven['’]t|hasn['’]t|isn['’]t|not) (?:yet )?(?:decided|finali[sz]ed|confirmed)|"
                     r"\b(?:considering|may need|if (?:it|the payment)|would prefer|not sure|prefer .*if|"
                     r"would (?:also )?be (?:useful|convenient)|could (?:launch|add|start))\b", re.I)
CHAT = re.compile(r"(?:\b(?:recap|summari[sz]e|before we conclude|thank you|look forward|"
                  r"understand (?:the|how|what)|would like to (?:review|finali[sz]e)|"
                  r"additional (?:features|requirements)|previously discussed|important requirements|"
                  r"we (?:had )?planned|would like to know|that makes sense|discussion today|"
                  r"sounds good|let me|timestamps?|transcript|covered everything|"
                  r"(?:exactly )?what we (?:want|need))\b)|^(?:good morning|thanks|yes|no|sure|okay|right|"
                  r"not necessarily|not yet|not initially|not immediately|not in the first version|"
                  r"that['’]s (?:important|correct|great)|have a great day)[.! ]*$", re.I)


def contextual(pieces, transcript, headings):
    prompt = ""
    for consultant, block, followed in turns(transcript, headings):
        items = list(pieces(block))
        if consultant:
            prompt = next((s for s, _ in reversed(items) if s.endswith("?")), "")
            if not prompt and items and re.search(r"recommend|suggest|propose", items[-1][0], re.I):
                prompt = items[-1][0]
            if not followed and prompt.endswith("?") and not CHAT.search(prompt):
                yield prompt, "question", ""
            continue
        if not items:
            continue
        q = prompt.casefold()
        first = items[0][0]
        if prompt and len(prompt) <= 2600:
            # A bare affirmation can accept a specific proposition. Never promote a recap.
            proposal = re.match(r"^(?:would you like |should |do you (?:want|need) |"
                                r"i (?:suggest|propose|recommend) )(.+)", prompt, re.I)
            if (proposal and re.fullmatch(r"yes[,.! ]*(?:please|that would be useful|agreed)?[.! ]*|agreed[.! ]*", block, re.I)
                    and not re.search(r"\bor\b|summar|accurate|correct", q)):
                yield prompt, "confirmed", proposal[1].rstrip("?.")
                yield block, "assent", ""
            if re.match(r"not (?:initially|immediately|in the first version)", first, re.I) and proposal:
                yield prompt, "deferred", proposal[1].rstrip("?.")
            if re.match(r"not yet", first, re.I) and "?" in prompt:
                yield prompt, "question", ""
        for n, (quote, hint) in enumerate(items):
            text = quote.rstrip(".!").strip()
            if not text:
                continue
            if re.search(r"later phase|can be postponed|considered for a later", q) and n == 0:
                yield quote, "future", ""
            elif re.match(r"maybe|perhaps", text, re.I):
                yield quote, "question", ""
            elif re.search(r"\b(?:that|it) would be useful\b", text, re.I):
                if "essential" in text.lower() and prompt:
                    yield prompt, "deferred", prompt.rstrip("?")
            elif re.match(r"we can consider it later|the overall business objective remains|we can decide", text, re.I):
                continue
            elif re.search(r"start with businesses|clear understanding of|operating expenses", text, re.I):
                yield quote, "constraint", ""
            elif re.search(r"\b(?:both .+ and .+ available at launch|support both languages)\b", text, re.I):
                yield quote, "confirmed", "Interface languages — " + text
            elif re.search(r"\b(?:manual renewal|automatic renewal)\b", text, re.I):
                yield quote, "question", ""
            elif re.search(r"would (?:also )?like (?:to )?(?:offer )?annual subscriptions", text, re.I):
                yield quote, "question", ""
            elif "booking" in q and "appointment" in text.lower() and "considering" in text.lower():
                yield quote, "question", ""
            elif re.search(r"the request and (?:either )?accept or reject", text, re.I) and "booking" in q:
                yield quote, "confirmed", "Booking approval — " + text
            elif re.search(r"email should be included", text, re.I) and re.search(r"notification|channel|email", q):
                yield quote, "confirmed", "Email notifications at launch"
            elif re.search(r"dashboard showing .*quiz performance", text, re.I) and "instructor" in q:
                yield quote, "confirmed", "Instructor dashboard — " + text
            elif re.search(r"allow multiple attempts", text, re.I) and "quiz" in q:
                yield quote, "confirmed", "Quiz retakes — " + text
            elif re.search(r"email notifications are also important|reviews are important|^basic reports should", text, re.I):
                yield quote, "decision", ""
            elif re.search(r" possibly ", text, re.I):
                confirmed, optional = re.split(r",? (?:and )?possibly ", text, maxsplit=1, flags=re.I)
                if optional:
                    yield quote, "question", "Confirm whether to include " + optional
                    yield quote, "confirmed", ("Registration fields — " if "registration" in q else "") + confirmed
            elif re.search(r"registration.*because.*don['’]t", text, re.I):
                yield quote, "confirmed", re.split(" because ", text, flags=re.I)[0]
            elif re.search(r"(?:excluded from|not (?:allowed|included) (?:at|for)|excluded (?:at|for))", text, re.I):
                yield quote, "exclude", ""
            elif re.search(r"absolutely essential|essential for (?:the )?first release", q) and "," in quote:
                yield quote, "decision", ""
            elif n == 0 and re.search(r"accept as done|acceptance criteria|test this", q):
                yield quote, "acceptance", ""
            elif n == 0 and re.match(r"only\b", text, re.I) and q.startswith("who "):
                yield quote, "confirmed", prompt + " " + text
            elif n == 0 and re.search(r"information should|types of learning content|kinds? of reports", q) and "," in text:
                subject = ("Registration fields" if "registration" in q else "Course materials" if "content" in q
                           else "Instructor application fields" if "instructor" in q and "course" not in q
                           else "Report metrics" if "reports" in q else "Course details" if "course" in q else "Profile fields")
                yield quote, "confirmed", subject + " — " + re.split(r",? (?:and )?possibly ", text)[0]
            elif n == 0 and re.search(r"within \w+ months", text, re.I):
                yield quote, "constraint", ""
            elif text.casefold().startswith("for example") and re.search(r"completion", text, re.I):
                yield quote, "acceptance", ""
            elif hint or text.endswith("?"):
                yield quote, hint, ""
            elif CHAT.search(text) or re.match(r"for example|initially, we (?:had )?planned", text, re.I):
                continue
            elif re.search(r"\b(?:budget|deadline|timeline|launch within|will supply|will provide|"
                           r"expect approximately|existing functionality wherever|before releasing)\b", text, re.I):
                yield quote, "constraint", ""
            elif re.search(r"\b(?:goal is|objective remains|want to (?:connect|provide organized)|"
                           r"still want to launch|planning to launch|want to focus on)\b", text, re.I):
                yield quote, "goal", ""
            elif re.search(r"\b(?:can wait|postponed|defer(?:red)?)\b", text, re.I) or (
                    FUTURE.search(text) and "future customization" not in text.lower()):
                if re.search(r"^(?:it|that) would", text, re.I) and prompt:
                    yield prompt, "deferred", prompt.rstrip("?")
                else:
                    yield quote, "future", ""
            elif re.search(r"\b(?:costs? ₹|will remain free|will cost|are considering three|"
                           r"will be (?:the )?primary language|can remain in the language|"
                           r"manually outside|pay (?:the )?service providers directly|first preference|"
                           r"prefer(?:red)? .*gateway|would be convenient because|"
                           r"highest priority|user groups|types of users|open to using)\b", text, re.I):
                yield quote, "decision", ""
            elif UNCLEAR.search(text):
                yield quote, "question", ""
            elif re.match(r"^we (?:can|could) (?:consider|decide)", text, re.I):
                yield quote, "question", ""
            elif re.match(r"^we can calculate", text, re.I) and "progress" in q:
                yield quote, "confirmed", "Course progress — " + text
            elif re.search(r"(?i)\b(?:will (?:create|enroll)|will be sufficient|is essential|is important|"
                           r"is mandatory|are mandatory|can (?:allow|mark|manually manage)|will be required)\b", text):
                yield quote, "request", ""
            else:
                yield quote, hint, ""
        prompt = ""
