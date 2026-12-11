"""Grounded student-life views derived only from authenticated database records."""
import json
import re
from datetime import date, datetime


SKILLS = (
    "communication", "problem solving", "data structures and algorithms", "machine learning",
    "artificial intelligence", "javascript", "typescript", "python", "java", "c++", "c#",
    "sql", "react", "node.js", "html", "css", "git", "linux", "docker", "aws", "azure",
    "cloud computing", "excel", "power bi", "tableau", "data analysis",
)

BRANCH_ALIASES = {
    "computer science": "cse", "computer science and engineering": "cse", "cs": "cse",
    "information technology": "it", "electronics and communication": "ece",
    "electronics and communication engineering": "ece", "electrical and electronics": "eee",
    "mechanical engineering": "me", "civil engineering": "ce",
}
BRANCH_CODES = {"cse", "it", "ece", "eee", "me", "mech", "ce", "civil", "aiml", "ai", "ds"}


def _norm(value):
    text = re.sub(r"\s+", " ", str(value or "").strip().lower())
    return BRANCH_ALIASES.get(text, text)


def _profile_skills(value):
    return {_norm(skill) for skill in re.split(r"[,;\n]", str(value or "")) if skill.strip()}


def _requirement_skills(text):
    found = set()
    pattern = re.compile(
        r"(?:skills?|proficien(?:cy|t)|experience|knowledge|required|must[- ]have)"
        r"[^.\n;]{0,160}",
        re.I,
    )
    for match in pattern.finditer(text or ""):
        segment = match.group(0).lower()
        for skill in SKILLS:
            if re.search(r"(?<![\w])" + re.escape(skill) + r"(?![\w])", segment):
                found.add(skill)
    return sorted(found)


def _requirements(item):
    eligibility = str(item.get("eligibility") or "")
    role_text = " ".join((str(item.get("title") or ""), str(item.get("summary") or "")))
    text = eligibility + " " + role_text
    result = {"minimum_cgpa": None, "maximum_cgpa": None, "branches": [], "graduation_year": None,
              "maximum_backlogs": None, "skills": _requirement_skills(text)}

    cgpa = re.search(
        r"\b(?:minimum|min(?:imum)?)\s*(?:cgpa|gpa)\s*(?:of|:|>=|>|is)?\s*(\d+(?:\.\d+)?)"
        r"|\b(?:cgpa|gpa)\s*(?:of|:|>=|>|is)?\s*(\d+(?:\.\d+)?)\s*"
        r"(?:and\s+above|or\s+(?:above|higher)|\+)",
        eligibility, re.I,
    )
    cgpa_max = re.search(
        r"\b(?:maximum|max(?:imum)?)\s+(?:cgpa|gpa)\s*(?:of|:|<=|<|is)?\s*(\d+(?:\.\d+)?)"
        r"|\b(?:cgpa|gpa)\s*(?:of|:|<=|<|is)?\s*(\d+(?:\.\d+)?)\s*(?:or\s+(?:less|below|lower)|and\s+below)",
        eligibility, re.I,
    )
    if cgpa:
        result["minimum_cgpa"] = float(cgpa.group(1) or cgpa.group(2))
    if cgpa_max:
        result["maximum_cgpa"] = float(cgpa_max.group(1) or cgpa_max.group(2))

    branches = set()
    for code in BRANCH_CODES:
        if re.search(r"(?<![a-z0-9])" + re.escape(code) + r"(?![a-z0-9])", eligibility, re.I):
            branches.add(_norm(code))
    for name, code in BRANCH_ALIASES.items():
        if name in eligibility.lower():
            branches.add(code)
    result["branches"] = sorted(branches)

    year = re.search(
        r"\b(?:class|batch)\s+(?:of\s+)?(20\d{2})\b|\bgraduat(?:e|ing|ion)\s+(?:in|year\s*:?)\s*(20\d{2})\b",
        text, re.I,
    )
    if year:
        result["graduation_year"] = int(year.group(1) or year.group(2))

    if re.search(r"\b(?:no|zero|without)\s+(?:active\s+)?backlogs?\b", eligibility, re.I):
        result["maximum_backlogs"] = 0
    else:
        backlog = re.search(r"\b(?:maximum|max|up to|no more than)\s*(\d+)\s+(?:active\s+)?backlogs?\b",
                            eligibility, re.I)
        if backlog:
            result["maximum_backlogs"] = int(backlog.group(1))
    return result


def evaluate_opportunity(profile, item):
    requirements = _requirements(item)
    reasons, missing = [], []
    disqualified = False
    criteria_count = 0

    if requirements["minimum_cgpa"] is not None:
        criteria_count += 1
        try:
            cgpa = float(profile.get("cgpa") or "")
        except (TypeError, ValueError):
            missing.append("Add your CGPA to compare the stated minimum.")
        else:
            if cgpa < requirements["minimum_cgpa"]:
                disqualified = True
                reasons.append(f"Your CGPA ({cgpa:g}) is below the stated minimum ({requirements['minimum_cgpa']:g}).")
            else:
                reasons.append(f"Your CGPA meets the stated minimum ({requirements['minimum_cgpa']:g}).")

    if requirements["maximum_cgpa"] is not None:
        criteria_count += 1
        try:
            cgpa = float(profile.get("cgpa") or "")
        except (TypeError, ValueError):
            missing.append("Add your CGPA to compare the stated maximum.")
        else:
            if cgpa > requirements["maximum_cgpa"]:
                disqualified = True
                reasons.append(f"Your CGPA exceeds the stated maximum ({requirements['maximum_cgpa']:g}).")
            else:
                reasons.append("Your CGPA is within the stated range.")

    if requirements["branches"]:
        criteria_count += 1
        department = _norm(profile.get("department"))
        if not department:
            missing.append("Add your department to verify branch eligibility.")
        elif department not in requirements["branches"]:
            disqualified = True
            reasons.append(f"{profile.get('department')} is not among the listed eligible branches.")
        else:
            reasons.append(f"{profile.get('department')} is listed as an eligible branch.")

    if requirements["graduation_year"] is not None:
        criteria_count += 1
        try:
            year = int(profile.get("graduation_year") or "")
        except (TypeError, ValueError):
            missing.append("Add your graduation year to verify batch eligibility.")
        else:
            if year != requirements["graduation_year"]:
                disqualified = True
                reasons.append(f"The notice specifies class of {requirements['graduation_year']}; your year is {year}.")
            else:
                reasons.append(f"Your graduation year matches class of {year}.")

    if requirements["maximum_backlogs"] is not None:
        criteria_count += 1
        try:
            backlogs = int(profile.get("active_backlogs") or "")
        except (TypeError, ValueError):
            missing.append("Add your active backlog count to verify this condition.")
        else:
            if backlogs > requirements["maximum_backlogs"]:
                disqualified = True
                reasons.append("Your active backlog count exceeds the notice requirement.")
            else:
                reasons.append("Your active backlog count meets the notice requirement.")

    skill_gaps = []
    if requirements["skills"]:
        student_skills = _profile_skills(profile.get("skills"))
        skill_gaps = [skill for skill in requirements["skills"] if skill not in student_skills]
        if not profile.get("skills"):
            missing.append("Add your skills to compare the role's stated skill requirements.")
        elif skill_gaps:
            reasons.append("Skills not listed in your profile: " + ", ".join(skill_gaps) + ".")
        else:
            reasons.append("Your listed skills cover the identified role requirements.")

    eligibility_text = str(item.get("eligibility") or "")
    unparsed_conditions = (
        (r"\bcgpa\b|\bgpa\b", requirements["minimum_cgpa"] is None and requirements["maximum_cgpa"] is None),
        (r"\bbranch(?:es)?\b|\bdepartment\b", not requirements["branches"]),
        (r"\bbacklogs?\b", requirements["maximum_backlogs"] is None),
        (r"\bexperience\b|\bwork authorization\b|\bnationality\b|\bage\b|\brelocat(?:e|ion)\b", True),
        (r"\b(?:class|batch|graduat(?:e|ing|ion))\b", requirements["graduation_year"] is None),
        (r"\bskills?\b|\bproficien(?:cy|t)\b|\bknowledge of\b", not requirements["skills"]),
    )
    if any(re.search(pattern, eligibility_text, re.I) and should_flag
           for pattern, should_flag in unparsed_conditions):
        missing.append("Some stated eligibility conditions need manual review against the source notice.")

    if item.get("eligibility") and not criteria_count and not requirements["skills"]:
        missing.append("The source eligibility wording could not be safely interpreted; review the original notice.")
    if item.get("state") == "unverified":
        missing.append("This opportunity is awaiting source verification.")

    status = "not_eligible" if disqualified else "needs_information" if missing else "eligible" if criteria_count else "needs_information"
    if not reasons and not missing:
        missing.append("No verifiable eligibility criteria were extracted from the source.")
        status = "needs_information"
    return {
        "item_id": item["id"],
        "company": item.get("company") or item.get("title") or "Company not stated",
        "role": item.get("title") or "Role not stated",
        "deadline": item.get("deadline"),
        "status": status,
        "requirements": requirements,
        "reasons": reasons,
        "missing_information": missing,
        "skill_gaps": skill_gaps,
        "source_email_id": item.get("email_id"),
        "source_confidence": item.get("confidence"),
        "source_verified": item.get("state") == "verified",
    }


def career_readiness(profile, items, interview_prep):
    matches = [evaluate_opportunity(profile, item) for item in items if item.get("category") == "placement"]
    required = sorted({skill for match in matches for skill in match["requirements"]["skills"]})
    reported = _profile_skills(profile.get("skills"))
    coverage = None
    if required and profile.get("skills"):
        coverage = round(100 * sum(skill in reported for skill in required) / len(required))
    completed = sum(bool(entry.get("completed")) for entry in interview_prep)
    aptitude = [entry for entry in interview_prep if "aptitude" in str(entry.get("topic") or "").lower()]
    coding = [entry for entry in interview_prep if any(term in str(entry.get("topic") or "").lower()
                                                       for term in ("coding", "algorithm", "dsa"))]
    return {
        "skill_coverage_percent": coverage,
        "score_formula": "reported required skills matched / distinct skills extracted from placement notices × 100",
        "skills_matched": sum(skill in reported for skill in required),
        "skills_required": len(required),
        "skill_gaps": [skill for skill in required if skill not in reported],
        "interview_items_completed": completed,
        "interview_items_total": len(interview_prep),
        "aptitude_preparation": {"completed": sum(bool(entry.get("completed")) for entry in aptitude),
                                 "total": len(aptitude)},
        "coding_preparation": {"completed": sum(bool(entry.get("completed")) for entry in coding),
                               "total": len(coding)},
        "score_unavailable_reason": None if coverage is not None else (
            "Add your skills and connect a placement notice with explicit skill requirements to calculate coverage."
        ),
        "matches": matches,
    }


def _record_date(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)[:19]).date()
    except ValueError:
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            return None


def daily_priority(tasks, events, examinations, items, decisions, today=None):
    today = today or date.today()
    decision_map = {row["action_key"]: row for row in decisions}
    candidates = []

    def add(kind, record_id, title, due, user_priority="", source_email_id=None):
        due_date = _record_date(due)
        if not due_date:
            return
        days_left = (due_date - today).days
        if days_left > 30:
            return
        key = f"{kind}:{record_id}"
        choice = decision_map.get(key, {})
        priority = choice.get("priority") or user_priority or "Medium"
        if days_left < 0:
            reason = f"Overdue by {abs(days_left)} day(s); completion is prioritized."
            bucket = "must_do_today"
        elif days_left == 0:
            reason = "Due today."
            bucket = "must_do_today"
        elif days_left <= 7:
            reason = f"Due in {days_left} day(s), within the next week."
            bucket = "important_this_week"
        else:
            reason = f"Due in {days_left} day(s)."
            bucket = "upcoming_opportunities" if kind == "opportunity" else "later"
        if priority == "High":
            reason += " You marked this High priority."
        elif priority == "Low":
            reason += " You marked this Low priority."
        candidates.append({
            "action_key": key, "type": kind, "record_id": record_id, "title": title,
            "due": due, "days_left": days_left, "priority": priority, "reason": reason,
            "bucket": bucket, "dismissed": bool(choice.get("dismissed")),
            "source_email_id": source_email_id,
        })

    for task in tasks:
        if task.get("status") != "Completed":
            add("task", task["id"], task.get("title") or "Task", task.get("deadline"),
                task.get("priority"), task.get("source_email_id"))
    for event in events:
        add("event", event["id"], event.get("title") or "Event", event.get("start_at"),
            source_email_id=event.get("source_email_id"))
    for exam in examinations:
        if exam.get("status") != "Completed":
            add("examination", exam["id"], exam.get("subject") or "Examination",
                exam.get("exam_date"), source_email_id=exam.get("source_email_id"))
    for item in items:
        if item.get("category") == "placement" and item.get("state") == "verified":
            add("opportunity", item["id"], item.get("company") or item.get("title") or "Opportunity",
                item.get("deadline"), source_email_id=item.get("email_id"))

    candidates.sort(key=lambda row: (row["days_left"], {"High": 0, "Medium": 1, "Low": 2}.get(row["priority"], 1), row["title"].lower()))
    visible = [row for row in candidates if not row["dismissed"]]
    return {
        "must_do_today": [row for row in visible if row["bucket"] == "must_do_today"],
        "important_this_week": [row for row in visible if row["bucket"] == "important_this_week"],
        "upcoming_opportunities": [row for row in visible if row["bucket"] == "upcoming_opportunities"],
        "all": candidates,
        "basis": "Stored due dates and user-set task priorities; no score or suggestion is created without a matching record.",
    }


def build_timeline(emails, items, tasks, events, examinations):
    email_map = {row["id"]: row for row in emails}
    timeline = []

    def add(kind, record_id, title, when, source_email_id=None, confidence=None, verified=True, detail=""):
        if not when:
            return
        source = email_map.get(source_email_id)
        if confidence is None and source:
            try:
                confidence = json.loads(source.get("extracted") or "{}").get("confidence")
            except (TypeError, ValueError):
                confidence = None
        timeline.append({
            "key": f"{kind}:{record_id}", "type": kind, "record_id": record_id,
            "title": title, "when": when, "source_email_id": source_email_id,
            "source_subject": source.get("subject") if source else None,
            "source_confidence": confidence, "verified": bool(verified),
            "detail": detail,
        })

    for item in items:
        if item.get("category") == "placement" and item.get("state") == "verified":
            add("placement", item["id"], item.get("company") or item.get("title") or "Placement",
                item.get("deadline"), item.get("email_id"), item.get("confidence"),
                True, item.get("title") or "")
    for task in tasks:
        add(task.get("category") or "assignment", task["id"], task.get("title") or "Task",
            task.get("deadline"), task.get("source_email_id"), task.get("extraction_confidence"),
            True, task.get("description") or "")
    for event in events:
        add(event.get("category") or "event", event["id"], event.get("title") or "Event",
            event.get("start_at"), event.get("source_email_id"), event.get("extraction_confidence"),
            True, event.get("description") or "")
    for exam in examinations:
        add("examination", exam["id"], exam.get("subject") or "Examination",
            exam.get("exam_date"), exam.get("source_email_id"), exam.get("extraction_confidence"),
            True, exam.get("venue") or "")

    unique = {}
    for row in timeline:
        key = (row["type"].lower(), re.sub(r"\W+", " ", row["title"].lower()).strip(),
               str(row["when"])[:16])
        if key not in unique:
            unique[key] = row
        elif not unique[key].get("source_email_id") and row.get("source_email_id"):
            unique[key] = row
    return sorted(unique.values(), key=lambda row: (row["when"], row["title"].lower()))


def deadline_intelligence(approvals, items, emails):
    item_map = {row["id"]: row for row in items}
    email_map = {row["id"]: row for row in emails}
    changes, grouped = [], {}
    for approval in approvals:
        try:
            proposed = json.loads(approval.get("data") or "{}")
        except (TypeError, ValueError):
            proposed = {}
        if "deadline changed" not in str(approval.get("reason") or "").lower():
            continue
        item = item_map.get(approval.get("item_id"), {})
        source = email_map.get(approval.get("email_id"), {})
        previous = approval.get("previous_deadline")
        if not previous:
            match = re.search(r":\s*(.*?)\s*->\s*(.*)$", str(approval.get("reason") or ""))
            previous = match.group(1).strip() if match else item.get("deadline")
        change = {
            "approval_id": approval["id"], "item_id": approval.get("item_id"),
            "previous_deadline": previous, "proposed_deadline": proposed.get("deadline"),
            "decision": approval.get("decision") or "pending", "reason": approval.get("reason"),
            "source_email_id": approval.get("email_id"),
            "source_subject": source.get("subject"),
        }
        changes.append(change)
        grouped.setdefault(approval.get("item_id"), []).append(change)
    conflicts = []
    for item_id, entries in grouped.items():
        pending = [entry for entry in entries if entry.get("decision") == "pending"]
        if not pending:
            continue
        dates = {entry.get("previous_deadline") for entry in pending}
        dates.update(entry.get("proposed_deadline") for entry in pending)
        dates.discard(None)
        dates.discard("")
        if len(dates) > 1:
            conflicts.append({
                "item_id": item_id,
                "title": item_map.get(item_id, {}).get("title") or "Deadline conflict",
                "deadlines": sorted(dates),
                "announcements": pending,
            })
    duplicates = [
        {"email_id": row["id"], "subject": row.get("subject"), "source_email_id": row["id"],
         "status": "duplicate"}
        for row in emails if row.get("status") == "duplicate"
    ]
    return {"changes": changes, "conflicts": conflicts, "duplicates": duplicates}


def answer_from_records(question, profile, emails, items, tasks, events, examinations, interview_prep):
    """Answer by selecting this user's stored records; never synthesize unsupported facts."""
    query = str(question or "").strip().lower()
    if not query:
        raise ValueError("Ask a question")
    references, seen = [], set()
    stopwords = {
        "what", "when", "where", "how", "could", "would", "does", "about", "show", "tell",
        "me", "my", "the", "is", "are", "do", "i", "you", "your", "for", "from", "have",
        "was", "were", "can", "please", "list", "all", "recent", "stored", "these", "this",
        "next", "today", "week", "weeks", "due", "deadline", "deadlines", "pending", "task",
        "tasks", "assignment", "assignments", "exam", "exams", "examination", "examinations",
        "email", "emails", "notice", "notices", "announcement", "announcements", "placement",
        "placements", "company", "drive", "opportunity", "opportunities", "job", "jobs",
        "career", "readiness", "score", "skills", "skill", "gap", "gaps", "interview",
        "interviews", "eligible", "eligibility", "match", "matches", "qualify", "qualifies",
        "prepare", "preparation", "prep", "practice",
    }

    def cite(kind, record_id, title, source_email_id=None):
        key = (kind, record_id)
        if key in seen:
            return
        seen.add(key)
        source = next((email for email in emails if email["id"] == source_email_id), None)
        references.append({
            "type": kind, "id": record_id, "title": title,
            "source_email_id": source_email_id,
            "source_subject": source.get("subject") if source else None,
        })

    def relevant(row, fields):
        haystack = " ".join(str(row.get(field) or "") for field in fields).lower()
        words = [word for word in re.findall(r"[a-z0-9+#.]+", query) if len(word) > 2 and word not in stopwords]
        if not words:
            return True
        return any(word in haystack for word in words)

    want_deadline = any(word in query for word in ("deadline", "deadlines", "due", "pending", "today", "this week"))
    if any(term in query for term in ("my cgpa", "my gpa", "my department", "my graduation year",
                                      "my backlogs", "my skills", "my academic profile")):
        fields = (
            ("Department", profile.get("department")),
            ("Graduation year", profile.get("graduation_year")),
            ("CGPA", profile.get("cgpa")),
            ("Active backlogs", profile.get("active_backlogs")),
            ("Skills", profile.get("skills")),
        )
        stored = [f"{label}: {value}" for label, value in fields if value not in (None, "")]
        missing = [label for label, value in fields if value in (None, "")]
        answer = "Your stored academic profile — " + "; ".join(stored) if stored else "No academic profile details are stored yet."
        if missing:
            answer += " Not provided: " + ", ".join(missing) + "."
        references.append({"type": "profile", "id": "academic", "title": "Your academic profile",
                           "source_email_id": None, "source_subject": None})
    elif any(word in query for word in ("eligible", "eligibility", "match", "qualify")):
        matches = [evaluate_opportunity(profile, item) for item in items if item.get("category") == "placement"]
        selected = [match for match in matches if relevant(match, ("company", "role"))] or matches
        lines = []
        for match in selected[:8]:
            cite("opportunity", match["item_id"], match["company"] + " — " + match["role"],
                 match["source_email_id"])
            details = match["reasons"] + match["missing_information"] + (
                ["Skill gaps: " + ", ".join(match["skill_gaps"])] if match["skill_gaps"] else []
            )
            lines.append(f"{match['company']}: {match['status'].replace('_', ' ')}. " +
                         (" ".join(details) if details else "No additional criteria were extracted."))
        answer = "\n".join(lines) if lines else "No placement opportunities are stored for your account."
    elif any(word in query for word in ("career readiness", "readiness score", "skill gap", "skills")):
        readiness = career_readiness(profile, items, interview_prep)
        if readiness["skill_coverage_percent"] is None:
            answer = readiness["score_unavailable_reason"]
        else:
            answer = (f"Your evidence-based skill coverage is {readiness['skill_coverage_percent']}% "
                      f"({readiness['skills_matched']} of {readiness['skills_required']} distinct skills "
                      "found in stored placement notices are listed in your profile). "
                      f"Interview preparation items completed: {readiness['interview_items_completed']} "
                      f"of {readiness['interview_items_total']}.")
            if readiness["skill_gaps"]:
                answer += " Skill gaps: " + ", ".join(readiness["skill_gaps"]) + "."
        for item in items:
            if item.get("category") == "placement" and item.get("email_id"):
                cite("opportunity", item["id"], item.get("company") or item.get("title"), item["email_id"])
    else:
        want_placement = want_deadline or any(word in query for word in ("placement", "company", "drive", "opportunity", "job"))
        want_exam = want_deadline or any(word in query for word in ("exam", "examination", "timetable", "subject", "academic"))
        want_task = want_deadline or any(word in query for word in ("task", "assignment", "deadline", "due", "pending", "academic"))
        want_interview = any(word in query for word in ("interview", "coding", "aptitude", "preparation"))
        want_email = any(word in query for word in ("email", "announcement", "notice", "message"))
        candidates = []
        if want_task:
            candidates.extend(("task", row, row.get("title"), row.get("deadline"),
                               ("description", "category", "title"), row.get("source_email_id"))
                              for row in tasks if row.get("status") != "Completed")
        if want_exam:
            candidates.extend(("examination", row, row.get("subject"), row.get("exam_date"),
                               ("instructions", "subject", "venue"), row.get("source_email_id"))
                              for row in examinations if row.get("status") != "Completed")
        if want_placement:
            candidates.extend(("opportunity", row, row.get("company") or row.get("title"), row.get("deadline"),
                               ("title", "company", "eligibility", "summary"), row.get("email_id"))
                              for row in items if row.get("category") == "placement")
        if want_interview or want_deadline:
            candidates.extend(("event", row, row.get("title"), row.get("start_at"),
                               ("title", "description", "category"), row.get("source_email_id"))
                              for row in events if want_deadline or "interview" in str(row.get("category") or "").lower())
        if want_interview:
            candidates.extend(("interview preparation", row, row.get("company") or row.get("topic"), None,
                               ("company", "topic", "question", "answer"), None)
                              for row in interview_prep)
        if want_email:
            email_matches = [row for row in emails if relevant(row, ("subject", "sender", "body", "category"))]
            for row in email_matches[:8]:
                cite("email", row["id"], row.get("subject") or "Email")
            email_lines = [f"{row.get('subject') or 'Email'} ({row.get('category') or 'uncategorized'}, {row.get('status')})"
                           for row in email_matches[:8]]
            if email_lines:
                answer = "Matching emails: " + "; ".join(email_lines) + "."
            else:
                answer = ""
        else:
            answer = ""
        if not (want_task or want_exam or want_placement or want_interview or want_email):
            candidates = [
                *(("task", row, row.get("title"), row.get("deadline"), ("title", "description"), row.get("source_email_id"))
                  for row in tasks if row.get("status") != "Completed"),
                *(("examination", row, row.get("subject"), row.get("exam_date"), ("subject", "instructions"), row.get("source_email_id"))
                  for row in examinations if row.get("status") != "Completed"),
                *(("opportunity", row, row.get("company") or row.get("title"), row.get("deadline"),
                   ("title", "company", "eligibility", "summary"), row.get("email_id"))
                  for row in items if row.get("category") == "placement"),
                *(("event", row, row.get("title"), row.get("start_at"),
                   ("title", "description", "category"), row.get("source_email_id"))
                  for row in events),
            ]
            for row in items:
                candidates.append(("opportunity", row, row.get("company") or row.get("title"),
                                   row.get("deadline"), ("title", "company", "eligibility", "summary"),
                                   row.get("email_id")))
            generic_emails = [row for row in emails if relevant(row, ("subject", "sender", "body", "category"))]
            for row in generic_emails[:8]:
                cite("email", row["id"], row.get("subject") or "Email")
            if generic_emails:
                answer = "Matching emails: " + "; ".join(
                    row.get("subject") or "Email" for row in generic_emails[:8]) + "."
        lines = []
        for kind, row, title, due, fields, source_email_id in candidates:
            general_priority_question = any(text in query for text in
                                             ("what should i do", "what is next", "what's next", "anything due"))
            if not (want_deadline or general_priority_question) and not relevant(row, fields):
                continue
            cite(kind, row["id"], title or kind.title(), source_email_id)
            detail = f"{title or kind.title()}"
            if due:
                detail += f" — {due}"
            if kind == "task":
                detail += f" ({row.get('status')}, {row.get('priority')} priority)"
            elif kind == "opportunity":
                detail += f" ({row.get('progress')}, eligibility: {row.get('eligibility') or 'not stated'})"
            lines.append(detail)
        if lines:
            answer = (answer + "\n" if answer else "") + "Matching stored records: " + "; ".join(lines) + "."
        if not answer:
            answer = "I couldn't find a matching stored record for that question, so I won't guess."
    return {
        "ok": True,
        "answer": answer,
        "mode": "grounded_database",
        "references": references,
    }
