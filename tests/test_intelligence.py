import unittest
from datetime import date

from autopilot.intelligence import (
    answer_from_records, career_readiness, daily_priority, evaluate_opportunity,
    build_timeline, deadline_intelligence,
)


class IntelligenceTests(unittest.TestCase):
    def test_match_requires_profile_evidence_and_explains_skill_gaps(self):
        item = {
            "id": 8, "category": "placement", "title": "Engineer, class of 2027",
            "company": "Example Corp",
            "eligibility": "CGPA 7.0 and above, no active backlogs, CSE/IT only. Skills: Python, Java",
            "state": "verified", "confidence": 0.9, "email_id": 12,
        }
        unknown = evaluate_opportunity({}, item)
        self.assertEqual(unknown["status"], "needs_information")
        self.assertTrue(unknown["missing_information"])

        known = evaluate_opportunity({
            "cgpa": "8.2", "department": "CSE", "graduation_year": "2027",
            "active_backlogs": "0", "skills": "Python",
        }, item)
        self.assertEqual(known["status"], "eligible")
        self.assertEqual(known["skill_gaps"], ["java"])
        self.assertTrue(any("meets the stated minimum" in reason for reason in known["reasons"]))

    def test_skill_readiness_only_calculates_from_extracted_requirements(self):
        item = {"id": 1, "category": "placement", "title": "Data Engineer",
                "eligibility": "Skills: Python, SQL", "state": "verified"}
        readiness = career_readiness({"skills": "Python"}, [item], [])
        self.assertEqual(readiness["skill_coverage_percent"], 50)
        self.assertEqual(readiness["skill_gaps"], ["sql"])
        self.assertEqual(readiness["skills_matched"], 1)

        unavailable = career_readiness({}, [], [])
        self.assertIsNone(unavailable["skill_coverage_percent"])
        self.assertTrue(unavailable["score_unavailable_reason"])

    def test_daily_priority_respects_persisted_dismissal_and_priority(self):
        tasks = [{"id": 5, "title": "Lab report", "deadline": "2026-12-10T18:00",
                  "status": "Not Started", "priority": "Medium"}]
        hidden = daily_priority(tasks, [], [], [], [
            {"action_key": "task:5", "dismissed": 1, "priority": "High"},
        ], today=date(2026, 12, 10))
        self.assertEqual(hidden["must_do_today"], [])
        self.assertTrue(hidden["all"][0]["dismissed"])

        restored = daily_priority(tasks, [], [], [], [
            {"action_key": "task:5", "dismissed": 0, "priority": "High"},
        ], today=date(2026, 12, 10))
        self.assertEqual(restored["must_do_today"][0]["priority"], "High")
        self.assertIn("You marked this High priority", restored["must_do_today"][0]["reason"])

    def test_timeline_deduplicates_and_retains_source_evidence(self):
        emails = [{"id": 12, "subject": "Original notice", "extracted": '{"confidence":0.84}'}]
        items = [
            {"id": 1, "category": "placement", "company": "Example Corp", "title": "Engineer",
             "deadline": "2026-12-12", "email_id": 12, "confidence": 0.84, "state": "verified"},
            {"id": 2, "category": "placement", "company": "Example Corp", "title": "Engineer",
             "deadline": "2026-12-12", "email_id": None, "confidence": 0.84, "state": "verified"},
            {"id": 3, "category": "placement", "company": "Unverified Corp", "title": "Role",
             "deadline": "2026-12-12", "email_id": 12, "confidence": 0.4, "state": "unverified"},
        ]
        timeline = build_timeline(emails, items, [], [], [])
        self.assertEqual(len(timeline), 1)
        self.assertEqual(timeline[0]["source_email_id"], 12)
        self.assertEqual(timeline[0]["source_subject"], "Original notice")
        self.assertEqual(timeline[0]["source_confidence"], 0.84)

    def test_deadline_conflicts_include_only_pending_change_reviews(self):
        approvals = [
            {"id": 1, "item_id": 4, "email_id": 12, "data": '{"deadline":"2026-12-16"}',
             "reason": "Deadline changed: 2026-12-14 -> 2026-12-16", "decision": "pending"},
        ]
        result = deadline_intelligence(approvals, [{"id": 4, "title": "Drive"}],
                                       [{"id": 12, "subject": "Drive extended"}])
        self.assertEqual(len(result["changes"]), 1)
        self.assertEqual(len(result["conflicts"]), 1)
        approvals[0]["decision"] = "approved"
        resolved = deadline_intelligence(approvals, [{"id": 4, "title": "Drive"}],
                                         [{"id": 12, "subject": "Drive extended"}])
        self.assertEqual(resolved["conflicts"], [])
        self.assertEqual(len(resolved["changes"]), 1)

    def test_companion_answers_with_database_citations(self):
        item = {"id": 8, "category": "placement", "title": "Engineer",
                "company": "Example Corp", "eligibility": "CGPA 7.0 and above",
                "deadline": "2026-12-20", "progress": "Pending", "state": "verified",
                "email_id": 12, "confidence": 0.9}
        result = answer_from_records(
            "Is Example Corp eligible?", {"cgpa": "8.0"}, [{"id": 12, "subject": "Example Corp notice"}],
            [item], [], [], [], [],
        )
        self.assertEqual(result["mode"], "grounded_database")
        self.assertIn("eligible", result["answer"])
        self.assertEqual(result["references"][0]["source_email_id"], 12)


if __name__ == "__main__":
    unittest.main()
