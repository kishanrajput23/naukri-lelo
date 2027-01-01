import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from main import _job_ids
from naukri_lelo.config import ConfigError, parse_config
from naukri_lelo.jobs import apply_filters, contains_term, parse_job, rejection_reason
from naukri_lelo.report import read_excel_statuses, write_reports
from naukri_lelo.search import build_search_url, is_search_response, slugify
from naukri_lelo.storage import JobStore

RAW = {
    "title": "Senior Python Developer",
    "jobId": "281226500853",
    "companyName": "Acme &amp; Co",
    "tagsAndSkills": "Python,Django,AWS,SQL",
    "placeholders": [
        {"type": "experience", "label": "3-6 Yrs"},
        {"type": "salary", "label": "12-18 Lacs PA"},
        {"type": "location", "label": "Bengaluru"},
    ],
    "jdURL": "/job-listings-senior-python-developer-acme-281226500853",
    "jobDescription": "Build APIs with <b>Django</b><br>and REST.",
    "createdDate": 1798458346000,
    "salaryDetail": {"minimumSalary": 1200000, "maximumSalary": 1800000, "hideSalary": False},
    "experienceText": "3-6 Yrs",
}


def cfg(**filters):
    return parse_config({"search": {"keywords": ["python"]}, "filters": filters})


class ParseJobTests(unittest.TestCase):
    def test_parses_fields(self):
        job = parse_job(RAW)
        self.assertEqual(job.company, "Acme & Co")
        self.assertEqual(job.url, "https://www.naukri.com/job-listings-senior-python-developer-acme-281226500853")
        self.assertEqual((job.min_salary_lpa, job.max_salary_lpa), (12.0, 18.0))
        self.assertEqual(job.description, "Build APIs with Django and REST.")
        self.assertEqual(job.apply_on, "Naukri")

    def test_hidden_salary_and_missing_id(self):
        job = parse_job(dict(RAW, salaryDetail={"hideSalary": True}, applyRedirectUrl="https://x.com/j"))
        self.assertIsNone(job.max_salary_lpa)
        self.assertEqual(job.apply_on, "Company site")
        self.assertIsNone(parse_job(dict(RAW, jobId="")))
        self.assertIsNone(parse_job("not a dict"))


class FilterTests(unittest.TestCase):
    def test_term_boundaries(self):
        self.assertFalse(contains_term("JavaScript developer", "java"))
        self.assertTrue(contains_term("Strong C++ skills", "c++"))
        self.assertTrue(contains_term("Node.js, React", "node.js"))
        self.assertTrue(contains_term("Modern C++17 and Qt6/QML", "c++"))
        self.assertTrue(contains_term("Modern C++17 and Qt6/QML", "qt"))
        self.assertFalse(contains_term("QtQuick only", "qt"))

    def test_score_and_threshold(self):
        f = cfg(skills=["python", "django", "kafka", "go"], min_match_score=50).filters
        kept, _ = apply_filters([parse_job(RAW)], f)
        self.assertEqual(kept[0].matched_skills, ["python", "django"])
        self.assertEqual(kept[0].match_score, 50.0)
        f = cfg(skills=["python", "kafka", "go", "rust"], min_match_score=50).filters
        self.assertEqual(apply_filters([parse_job(RAW)], f)[0], [])

    def test_rejections(self):
        job = parse_job(RAW)
        cases = [
            ({"exclude_keywords": ["senior"]}, "excluded keyword"),
            ({"exclude_companies": ["acme"]}, "excluded company"),
            ({"title_must_include_any": ["java"]}, "title has none of title_must_include_any"),
            ({"min_salary_lpa": 20}, "salary below 20 LPA"),
            ({"apply_type": "company_site_only"}, "applies on Naukri"),
        ]
        for filters, reason in cases:
            _, rejected = apply_filters([job], cfg(**filters).filters)
            self.assertEqual(list(rejected), [reason], filters)

    def test_undisclosed_salary_option(self):
        job = parse_job(dict(RAW, salaryDetail={"hideSalary": True}))
        self.assertEqual(len(apply_filters([job], cfg(min_salary_lpa=10).filters)[0]), 1)
        f = cfg(min_salary_lpa=10, include_undisclosed_salary=False).filters
        self.assertEqual(apply_filters([job], f)[0], [])

    def test_local_freshness_and_experience_checks(self):
        job = parse_job(dict(RAW, minimumExperience="3", maximumExperience="6"))
        posted = datetime.strptime(job.posted_at, "%Y-%m-%d %H:%M")
        f = cfg().filters
        self.assertIsNone(rejection_reason(job, f, 3, 4, now=posted + timedelta(days=2)))
        self.assertEqual(rejection_reason(job, f, 3, None, now=posted + timedelta(days=10)), "older than 3 days")
        self.assertEqual(rejection_reason(job, f, None, 2), "experience mismatch")
        self.assertEqual(rejection_reason(job, f, None, 8), "experience mismatch")


class SearchUrlTests(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("C++ Developer"), "c-plus-plus-developer")
        self.assertEqual(slugify(".NET core"), "dot-net-core")
        self.assertEqual(slugify("  Data   Analyst "), "data-analyst")

    def test_build_url_with_filters_and_page(self):
        c = parse_config({"search": {
            "keywords": ["python developer"], "experience_years": 3, "freshness_days": 7,
            "work_modes": ["remote", "hybrid"], "salary_ranges": ["10to15"], "company_types": ["startup"],
        }})
        self.assertEqual(
            build_search_url(c, "python developer", "Bangalore", page=2),
            "https://www.naukri.com/python-developer-jobs-in-bangalore-2?experience=3&jobAge=7"
            "&wfhType=2&wfhType=3&ctcFilter=10to15&qbusinessSize=62",
        )
        self.assertEqual(build_search_url(cfg(), "python"), "https://www.naukri.com/python-jobs")

    def test_is_search_response(self):
        api = "https://www.naukri.com/jobapi/v3/search?noOfResults=20&location=bangalore&keyword=python%20developer&pageNo=2"
        self.assertTrue(is_search_response(api, "Python Developer", "Bangalore", 2))
        self.assertFalse(is_search_response(api, "python developer", "bangalore", 1))
        self.assertFalse(is_search_response(api, "python developer", "pune", 2))
        self.assertFalse(is_search_response(api.replace("search", "other"), "python developer", "bangalore", 2))


class ConfigTests(unittest.TestCase):
    def test_invalid_values(self):
        bad = [
            {"search": {"keywords": []}},
            {"search": {"keywords": ["x"], "work_modes": ["moon"]}},
            {"search": {"keywords": ["x"], "freshness_days": 2}},
            {"search": {"keywords": ["x"], "experience_years": -1}},
            {"search": {"keywords": ["x"]}, "filters": {"apply_type": "any"}},
            {"search": {"keywords": ["x"]}, "run": {"delay_seconds": [5, 1]}},
            {"search": {"keywords": ["x"]}, "run": {"show_browser": "yes"}},
        ]
        for raw in bad:
            with self.assertRaises(ConfigError, msg=raw):
                parse_config(raw)

    def test_decimal_experience_rounds_down(self):
        c = parse_config({"search": {"keywords": ["x"], "experience_years": 3.5}})
        self.assertEqual(c.search.experience_years, 3)
        self.assertIn("experience=3&", build_search_url(c, "x") + "&")

    def test_bundled_config_is_valid(self):
        from naukri_lelo.config import load_config
        load_config(Path(__file__).resolve().parent.parent / "config.json")


class StorageAndCliTests(unittest.TestCase):
    def test_reports_go_in_daily_folder(self):
        with tempfile.TemporaryDirectory() as d:
            first = write_reports([parse_job(RAW)], Path(d), "x")
            second = write_reports([parse_job(RAW)], Path(d), "x")
            day = Path(d) / datetime.now().strftime("%Y-%m-%d")
            self.assertTrue(all(p.parent == day and p.exists() for p in first + second))
            self.assertEqual(len({p.name for p in first + second}), 4)
            self.assertEqual((Path(d) / "latest.html").read_text(encoding="utf-8"),
                             second[0].read_text(encoding="utf-8"))
            from openpyxl import load_workbook
            ws = load_workbook(first[1]).active
            self.assertEqual(ws.cell(row=1, column=ws.max_column).value, "Status")
            self.assertIn('"Applied,Not interested"', ws.data_validations.dataValidation[0].formula1)
            rules = [r for cf in ws.conditional_formatting for r in cf.rules]
            self.assertEqual(len(rules), 2)
            self.assertTrue(all(r.dxf.fill.bgColor.rgb.endswith(("C6EFCE", "E7E7E7")) for r in rules))
    def test_excel_marks_sync_to_database(self):
        from openpyxl import load_workbook
        other = dict(RAW, jobId="281226500999", title="Qt Developer")
        with tempfile.TemporaryDirectory() as d, JobStore(Path(d) / "jobs.db") as store:
            jobs = [parse_job(RAW), parse_job(other), parse_job(dict(RAW, jobId="281226500777"))]
            store.upsert(jobs)
            xlsx = write_reports(jobs, Path(d), "x")[1]
            wb = load_workbook(xlsx); ws = wb.active; col = ws.max_column
            ws.cell(row=2, column=col, value="Applied")
            ws.cell(row=3, column=col, value="Not interested")
            wb.save(xlsx)

            statuses, skipped = read_excel_statuses(Path(d))
            self.assertEqual(statuses, {"281226500853": "applied", "281226500999": "ignored"})
            self.assertEqual(skipped, [])
            self.assertEqual(store.sync_statuses(statuses), 2)
            self.assertEqual(store.sync_statuses(statuses), 0)
            self.assertEqual(store.statuses(["281226500777"]), {"281226500777": "new"})

    def test_mark_status(self):
        with tempfile.TemporaryDirectory() as d, JobStore(Path(d) / "jobs.db") as store:
            store.upsert([parse_job(RAW)])
            self.assertEqual(store.statuses(["281226500853"]), {"281226500853": "new"})
            self.assertEqual(store.set_status(["281226500853", "999999"], "applied"), (["281226500853"], ["999999"]))
            self.assertEqual(store.list_jobs("applied")[0][0].title, "Senior Python Developer")

    def test_job_ids_from_urls(self):
        self.assertEqual(
            _job_ids(["281226500853", "https://www.naukri.com/job-listings-x-y-3-to-6-years-281226500853?src=a"]),
            ["281226500853", "281226500853"],
        )
        with self.assertRaises(ValueError):
            _job_ids(["hello"])


if __name__ == "__main__":
    unittest.main()
