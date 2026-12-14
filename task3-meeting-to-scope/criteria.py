"""Proposed offline acceptance checks. Examples are test data, never client commitments."""
import re


def acceptance(description: str) -> str:
    text = " ".join(description.split())
    words = re.sub(r"[-_/]", " ", text.casefold())

    def has(pattern: str) -> bool:
        return bool(re.search(r"\b(?:" + pattern + r")\b", words))

    def clarify(detail: str) -> str:
        return " Clarification required — " + detail + "."

    # Product availability (a calendar) is distinct from service availability.
    booking = has(r"appointments?|bookings?|reservations?|time slots?")
    learning = has(r"courses?|students?|lessons?|instructors?|learners?|classes")
    if has("primary language|english is essential"):
        return "Check the agreed launch language across navigation, registration and validation messages. Flag untranslated text."
    if has("instructor application|submit an application"):
        return ("Submit a complete instructor application. An administrator can retrieve and review the "
                "submitted information. A pending applicant cannot publish course content before approval.")
    if has("passing percentage|passing score"):
        return ("Set a pass threshold as the instructor. Check one result below, at and above the threshold."
                + clarify("confirm rounding, equality and repeat-attempt rules"))
    if has("discounts?|coupons?"):
        return ("An administrator can apply a valid discount to an eligible course. Test a non-eligible "
                "course and a user without discount permissions. Neither receives an unauthorized price change.")
    if has("free and paid courses|individual course purchases"):
        return ("Enroll in a free course without charging the student. A paid purchase grants access to "
                "the selected course only after successful payment. Check that a failed transaction grants no access.")
    if has("update their contact|edit their profile"):
        return ("Edit contact details as the profile owner, reload and verify the saved values. "
                "A different account cannot edit the profile." + clarify("confirm which edits need reapproval"))
    if has("navigate easily"):
        return ("Using a student account, open a course, lesson and quiz and return to the course list. "
                "Verify that links work by keyboard and touch and that progress is retained.")
    if has("course details"):
        return "Save a course with each specified field populated. After reopening, compare all displayed values to the input."
    if has("course materials"):
        return "Open each supported material type from an enrolled account. Test playback, a document download and quiz access."
    if has("approve courses"):
        return "A submitted course stays out of the public catalog until approved. Compare an approved course with a rejected one."
    if has("reliable video"):
        return ("Play a paid lesson with an enrolled account. A non-enrolled account cannot retrieve it "
                "using the same URL." + clarify("agree the minimum playback quality and test connection"))
    if has("payments?") and has("history|receipts?"):
        return ("Complete a test purchase and check the confirmation against the payment record. Only the "
                "paying account can retrieve its transaction details. A declined payment has no success receipt.")
    if has(r"responsive|mobile friendly|mobile devices?|mobile phones?|screen sizes?"):
        return ("Repeat the same workflow on phone and desktop layouts. All controls remain reachable "
                "without clipping, overlapping text or horizontal page scrolling.")
    if has(r"accessibility|wcag|screen readers?"):
        return ("Complete each agreed journey using only the keyboard. Check visible focus, accessible "
                "control names and announced errors against the agreed standard."
                + ("" if has(r"wcag \d\.\d a{1,3}") else clarify("agree the accessibility standard and level")))
    if has(r"scalab\w*|more users|concurrent|uptime|high availability|response times?|load times?|latency|fast|performance") and not has(
            r"student performance|learner performance|course performance"):
        measure = ("successful requests and downtime" if has("uptime|availability") else
                   "response times and failure rates under increasing load")
        return (f"Measure {measure} over the agreed test period. Compare the measurements with “{text[:180]}”."
                + ("" if re.search(r"\d", text) else clarify("define the workload, observation period and pass threshold")))
    if has(r"security|secure|securely|privacy|permissions?|access control|role based"):
        return ("Test each protected action with permitted and unauthorized accounts. Only the permitted "
                "account succeeds. A denied attempt exposes no private data and makes no changes."
                + clarify("confirm the role and access matrix"))
    if has(r"bilingual|multilingual|multiple languages|interface languages|language switch\w*|translations?"):
        return ("Switch between the agreed languages on the same page. Labels and validation messages "
                "use the selected language and the current record stays selected."
                + clarify("identify which content requires translation"))

    if has(r"reminders?"):
        return ("Check delivery before and after the agreed reminder time. Send one reminder per scheduled "
                "event and suppress it for cancelled appointments."
                + ("" if re.search(r"\d+\s*(?:hours?|minutes?|days?)", words)
                   else clarify("agree the reminder interval and delivery channel")))
    if booking and has(r"notif\w*") and has("owner") and has("submits?"):
        return ("Submit a request for one provider. Only the selected provider receives the pending "
                "request with its correct date and time. A failed notification leaves the request available.")
    if booking and has(r"confirmations?|notif\w*|emails?|alerts?"):
        return ("When the business accepts a booking, the customer receives a confirmation with the business "
                "name, date and time. A delivery failure is logged and the accepted booking remains intact.")
    if has(r"notifications?|emails?|alerts?") and not has(r"registration|register|log in|fields|email address|authentication"):
        return ("Trigger the agreed event once. Verify the intended recipient receives one matching message "
                "and that failed delivery is recorded." + clarify("confirm the triggers and recipient list"))
    if booking and has(r"cancel\w*"):
        return ("Cancel an eligible booking and reload it. The customer and business see the cancellation "
                "and other bookings remain unchanged." + clarify("confirm who may cancel and any cutoff"))
    if booking and has(r"approv\w*|accept\w*|reject\w*|declin\w*"):
        return ("Accept one pending request and reject another. Both parties see the corresponding decision "
                "after refresh. A rejected request does not reserve the time slot.")
    if has(r"availability|available slots?|working hours|time slots?"):
        if booking or has(r"business\w*|calendar|working hours|schedules?"):
            return ("Save one available period and one blocked period for a business. Only the available "
                    "period can be selected. Another business's calendar is unchanged.")
        return ("Record service downtime over an agreed interval and compare it with the availability target."
                + clarify("specify the uptime target and measurement window"))
    if booking and has("history|upcoming"):
        return "Sign in with two customer accounts. Past and upcoming appointments show the correct status only for their owner."
    if booking and has("account"):
        return "An anonymous visitor can browse but cannot submit a booking. A signed-in customer can submit a valid request."
    if booking:
        return ("Submit a request for an available appointment. It appears once for the selected business "
                "with the same date and time. Submitting an unavailable slot returns an explanation.")

    if has(r"certificates?|certification"):
        if has(r"verif\w*|validat\w*"):
            return ("Check an issued certificate and an unknown reference. Only the issued certificate "
                    "returns a valid result for the matching learner and course.")
        return ("After the agreed completion conditions are met, the learner can retrieve a certificate "
                "with the correct learner and course. An incomplete course does not issue one."
                + clarify("confirm completion conditions and certificate fields"))
    if has("instructor dashboard"):
        return "An instructor sees enrollment and assessment results only for assigned courses. Verify totals against test enrollments."
    if has(r"quizzes|quiz|assessments?|retakes?"):
        return ("Submit a known set of answers. The recorded result matches the answer key and belongs "
                "to the correct learner. Check boundary scores against the agreed grading rules."
                + clarify("confirm the passing score and retake policy"))
    if has(r"progress|lesson completion") and learning:
        return ("Record completed required lessons for the enrolled student. With 10 of 20 required lessons "
                "complete, progress shows 50%. Repeating a lesson leaves the percentage unchanged. "
                "Progress persists after logout and login and is isolated from other students.")
    if has(r"reports?|reporting|analytics|statistics"):
        return ("Run the report against known records. Totals match an independent count and excluded "
                "records do not affect them." + clarify("agree metrics, filters and reporting period"))
    if has(r"dashboards?|enrolled courses|my courses"):
        if has(r"instructors?|teachers?"):
            return ("Open two instructor accounts. Each dashboard lists the instructor's assigned courses "
                    "and shows changes after refresh without exposing another instructor's private records.")
        if has(r"students?|learners?|enrolled courses|my courses"):
            return ("Sign in as two students with different enrollments. Each dashboard lists the correct "
                    "courses once, opens the selected course and shows an empty state for no enrollments.")
        return ("Compare the dashboard with the underlying records for the signed-in role. Changing a "
                "record updates the corresponding view." + clarify("agree the dashboard fields for each role"))
    if has(r"payment\w*|checkout|gateway\w*|transactions?"):
        return ("Test one successful and one declined transaction. Only the successful transaction is "
                "marked paid for the correct amount. Replaying its confirmation creates no duplicate."
                + clarify("approve the gateway and payment rules"))
    if has(r"enrol\w*"):
        return ("Enroll an eligible student. The chosen course appears in that student's account after "
                "sign-in. Repeating the request does not create a second enrollment.")
    if has(r"search\w*|filters?|filtering|browse|find businesses"):
        if learning:
            return ("Search the course catalog with matching and unmatched criteria. Only eligible matching "
                    "courses appear. No matches produces a clear empty state.")
        filters = [name for name in ("category", "location", "city", "keyword") if has(name + "s?")]
        query = " and ".join(filters) or "the requested filters"
        return (f"Enter {query}. Results contain only matching approved business listings. Unapproved "
                "listings stay hidden from public results. An empty result displays a no-matches message.")
    if has(r"register\w*|registration|sign up|signup"):
        return ("Complete registration using only the required fields. Missing or invalid entries show "
                "a field-specific error and do not create an account." + clarify("confirm required fields"))
    if has(r"login|log in|sign in|authentication"):
        return ("Valid credentials open the correct account. Invalid credentials grant no access. "
                "After logout the previous session cannot open protected pages.")
    if has(r"videos?|downloads?|materials?|pdfs?"):
        return ("Open a sample resource from its assigned lesson. The intended learner sees the correct "
                "file or stream. A missing resource displays an error without blocking other lessons.")
    if has(r"modules?|lessons?"):
        return ("Save a module with two lessons. Reopening the course preserves the lesson content and "
                "order. Changes to one course leave other courses unchanged.")
    if has(r"courses?") and has(r"instructors?|teachers?|creat\w*|manag\w*|publish\w*"):
        return ("Create and edit a course as an authorized user. Reopening it shows the latest details. "
                "A user without editing rights cannot modify it.")
    if has(r"reviews?|ratings?"):
        return ("Submit a review for one business. After the agreed publication checks it appears once "
                "on the correct listing only." + clarify("confirm reviewer eligibility and moderation rules"))
    if has(r"memberships?|subscription\w*|plans?|tiers?"):
        return ("Assign two different plans to test accounts. Each receives only the entitlements "
                "defined for its plan." + clarify("confirm the plan limits and fees"))
    if has(r"listings?|profiles?|businesses"):
        if has(r"approv\w*|reject\w*|moderat\w*"):
            return ("Approve one submitted listing and reject another. Only the approved listing appears "
                    "publicly. The recorded decision remains visible after refresh.")
        return ("Save and reopen a profile. The submitted fields match the saved values. A user without "
                "editing rights cannot change it." + clarify("confirm mandatory and public fields"))
    return f"Clarification required for “{text[:180]}”. Specify the actor, sample input, expected result and failure case before sign-off."
