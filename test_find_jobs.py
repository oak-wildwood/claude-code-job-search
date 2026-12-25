"""Tests for find_jobs.py and prefilter.py: python3 -m unittest test_find_jobs (in this folder).
Every employer, title and link here is invented. Nothing is fetched."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import find_jobs
import prefilter


def item(title, employer, location, slug, intro="We build tools for teams.", date="Wed, 16 Dec 2026 14:40:42 +0000"):
    return f"""<item>
<title><![CDATA[ {title} ]]></title>
<link>https://vuejobs.com/jobs/{slug}?utm_source=rssfeed</link>
<description><![CDATA[ <p><strong>Employer:</strong> {employer}</p> <p><strong>Location:</strong> {location}</p> <p>{intro}</p> ]]></description>
<guid>https://vuejobs.com/jobs/{slug}</guid>
<pubDate>{date}</pubDate>
</item>"""


def feed(*items):
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
            "<title><![CDATA[ VueJobs posts feed ]]></title>" + "".join(items) + "</channel></rss>")


class ParseDescription(unittest.TestCase):
    def test_fields_and_snippet(self):
        employer, locations, snippet = find_jobs.parse_vuejobs_description(
            "<p><strong>Employer:</strong> Quill &amp; Fern</p> <p><strong>Location:</strong> US | Austin, TX, US</p>"
            "<p>Quill &amp; Fern makes ledgers...</p>")
        self.assertEqual(employer, "Quill & Fern")
        self.assertEqual(locations, ["US", "Austin, TX, US"])
        self.assertEqual(snippet, "Quill & Fern makes ledgers...")

    def test_missing_fields(self):
        self.assertEqual(find_jobs.parse_vuejobs_description(""), ("", [], ""))


class UsOrRemote(unittest.TestCase):
    def test_us_locations(self):
        self.assertTrue(find_jobs.vuejobs_us_or_remote(["Springfield, IL, US"]))
        self.assertTrue(find_jobs.vuejobs_us_or_remote(["US"]))
        self.assertTrue(find_jobs.vuejobs_us_or_remote(["Lyon, FR", "Denver, CO, US"]))

    def test_remote_is_kept(self):
        self.assertTrue(find_jobs.vuejobs_us_or_remote(["Remote"]))

    def test_other_countries(self):
        self.assertFalse(find_jobs.vuejobs_us_or_remote(["Lyon, FR"]))
        self.assertFalse(find_jobs.vuejobs_us_or_remote(["Busan, KR", "Kalmar, SE"]))
        # "US" inside another word or state code is not the country
        self.assertFalse(find_jobs.vuejobs_us_or_remote(["Usti nad Labem, CZ"]))
        self.assertFalse(find_jobs.vuejobs_us_or_remote([]))


class Jobs(unittest.TestCase):
    XML = feed(
        item("Senior Frontend Engineer", "Quill &amp; Fern", "Austin, TX, US", "quill-fern-senior-frontend-engineer"),
        item("Senior Software Engineer", "Larkspur Labs", "Remote", "larkspur-labs-senior-software-engineer-2"),
        item("Senior Fullstack Developer", "Maple Tern", "Lyon, FR", "maple-tern-senior-fullstack-developer"),
        item("Junior Developer", "Copper Wren", "Boise, ID, US", "copper-wren-junior-developer"),
        item("Senior Product Designer", "Copper Wren", "Boise, ID, US", "copper-wren-senior-product-designer"),
    )

    def test_keeps_us_and_remote_coarse_matches(self):
        jobs = find_jobs.vuejobs_jobs(self.XML)
        self.assertEqual([(j["company"], j["title"]) for j in jobs],
                         [("Quill & Fern", "Senior Frontend Engineer"), ("Larkspur Labs", "Senior Software Engineer")])

    def test_record_fields(self):
        j = find_jobs.vuejobs_jobs(self.XML)[0]
        self.assertEqual(j["url"], "https://vuejobs.com/jobs/quill-fern-senior-frontend-engineer")
        self.assertEqual(j["source"], "VueJobs")
        self.assertEqual(j["location"], "Austin, TX, US")
        self.assertEqual(j["posted"], "2026-12-16")
        self.assertEqual(j["snippet"], "We build tools for teams.")
        self.assertEqual(j["stack"][0], "vue")

    def test_title_entities_decoded(self):
        xml = feed(item("Senior Engineer (PHP &amp; Vue)", "Larkspur Labs", "Remote", "x"))
        self.assertEqual(find_jobs.vuejobs_jobs(xml)[0]["title"], "Senior Engineer (PHP & Vue)")

    def test_stack_not_doubled(self):
        xml = feed(item("Senior Engineer", "Larkspur Labs", "Remote", "x", intro="Our app is Vue 3 and Nuxt."))
        self.assertEqual(find_jobs.vuejobs_jobs(xml)[0]["stack"].count("vue"), 1)

    def test_contract_mode(self):
        xml = feed(item("Frontend Developer (Contract)", "Larkspur Labs", "Denver, CO, US", "x"),
                   item("Senior Frontend Developer", "Larkspur Labs", "Denver, CO, US", "y"))
        self.assertEqual([j["title"] for j in find_jobs.vuejobs_jobs(xml, "contract")], ["Frontend Developer (Contract)"])

    def test_item_without_employer_is_skipped(self):
        xml = feed("<item><title>Senior Engineer</title><guid>https://vuejobs.com/jobs/z</guid>"
                   "<description>no fields</description></item>")
        self.assertEqual(find_jobs.vuejobs_jobs(xml), [])


def page(apply_href="https://job-boards.greenhouse.io/larkspurlabs/jobs/4001?utm_source=vuejobs.com&amp;ref=vuejobs.com",
         location_type="TELECOMMUTE", countries=("US",), salary=None, description="<p>We build Vue 3 apps in TypeScript.</p>",
         date="2026-12-04T13:55:36.000000Z"):
    posting = {"@type": "JobPosting", "title": "Senior Frontend Engineer", "datePosted": date, "description": description,
               "hiringOrganization": {"@type": "Organization", "name": "Larkspur Labs"},
               "applicantLocationRequirements": [{"@type": "Country", "name": c} for c in countries]}
    if location_type:
        posting["jobLocationType"] = location_type
    if salary:
        posting["baseSalary"] = salary
    ld = json.dumps({"@context": "https://schema.org", "@graph": [{"@type": "WebSite", "name": "Vue.js Jobs"}, posting]})
    link = (f'<a href="{apply_href}" rel="noopener noreferrer" target="_blank" class="btn"><!--[--><!--[--> Apply Now '
            '<span class="iconify"></span><!--]--></a>') if apply_href else ""
    return f'<html><head><script type="application/ld+json">{ld}</script></head><body><h1>Senior Frontend Engineer</h1>{link}</body></html>'


def usd(lo, hi, unit="YEAR", currency="USD"):
    return {"@type": "MonetaryValue", "currency": currency,
            "value": {"@type": "QuantitativeValue", "minValue": lo, "maxValue": hi, "unitText": unit}}


class ParsePage(unittest.TestCase):
    def test_fields(self):
        p = find_jobs.parse_vuejobs_page(page(salary=usd(150000, 185000)))
        self.assertEqual(p["apply_url"], "https://job-boards.greenhouse.io/larkspurlabs/jobs/4001")
        self.assertTrue(p["remote"])
        self.assertTrue(p["us_eligible"])
        self.assertEqual(p["posted"], "2026-12-04T13:55:36.000000Z")
        self.assertEqual(p["salary_text"], "$150000 - $185000")
        self.assertIn("Vue 3", p["description"])

    def test_not_remote(self):
        self.assertFalse(find_jobs.parse_vuejobs_page(page(location_type=None))["remote"])

    def test_us_eligibility(self):
        self.assertFalse(find_jobs.parse_vuejobs_page(page(countries=("PT",)))["us_eligible"])
        self.assertTrue(find_jobs.parse_vuejobs_page(page(countries=("PT", "US")))["us_eligible"])
        self.assertTrue(find_jobs.parse_vuejobs_page(page(countries=()))["us_eligible"])  # unstated: judge decides

    def test_us_eligible_spellings(self):
        for name in ("US", "USA", "U.S.", "United States", "United States of America"):
            self.assertTrue(find_jobs.us_eligible([{"@type": "Country", "name": name}]), name)
        self.assertFalse(find_jobs.us_eligible([{"name": "PT"}, {"name": "ESP"}]))
        self.assertTrue(find_jobs.us_eligible([{"name": "Estados Unidos"}]))  # unknown name: judge decides
        self.assertTrue(find_jobs.us_eligible(None))

    def test_hourly_and_other_pay(self):
        self.assertEqual(find_jobs.parse_vuejobs_page(page(salary=usd(45.45, 49.24, "HOUR")))["salary_text"], "$45.45/hr - $49.24/hr")
        self.assertEqual(find_jobs.parse_vuejobs_page(page(salary=usd(9400, 9400, "MONTH")))["salary_text"], "")
        self.assertEqual(find_jobs.parse_vuejobs_page(page(salary=usd(2_000_000, 3_000_000, currency="INR")))["salary_text"], "")

    def test_no_apply_link(self):
        self.assertEqual(find_jobs.parse_vuejobs_page(page(apply_href=None))["apply_url"], "")

    def test_no_job_posting(self):
        self.assertIsNone(find_jobs.parse_vuejobs_page("# Senior Frontend Engineer\n\n[Apply Now](https://x.test/)"))
        self.assertIsNone(find_jobs.parse_vuejobs_page('<script type="application/ld+json">{not json</script>'))


class CleanApplyUrl(unittest.TestCase):
    def test_drops_vuejobs_tracking_only(self):
        self.assertEqual(find_jobs.clean_apply_url("https://careers.example.test/job?gh_jid=12&amp;ref=vuejobs.com&amp;utm_source=vuejobs.com"),
                         "https://careers.example.test/job?gh_jid=12")

    def test_no_shell_characters_survive(self):
        url = find_jobs.clean_apply_url("https://careers.example.test/job/it&#39;s here;rm -rf ~?x=a&#39;b")
        self.assertEqual(url, "https://careers.example.test/job/it%27s%20here;rm%20-rf%20~?x=a%27b")
        self.assertFalse(set(url) & set("'\" `<>\\"))
        self.assertEqual(find_jobs.clean_apply_url("https://user:pw@careers.example.test/job"), "")

    def test_refuses_other_schemes_and_vuejobs(self):
        self.assertEqual(find_jobs.clean_apply_url("javascript:alert(1)"), "")
        self.assertEqual(find_jobs.clean_apply_url("mailto:jobs@example.test"), "")
        self.assertEqual(find_jobs.clean_apply_url("https://vuejobs.com/employer/post-a-job"), "")
        self.assertEqual(find_jobs.clean_apply_url(""), "")


class Boards(unittest.TestCase):
    def test_ats_board(self):
        self.assertEqual(find_jobs.ats_board("https://job-boards.greenhouse.io/larkspurlabs/jobs/4001"), ("greenhouse", "larkspurlabs"))
        self.assertEqual(find_jobs.ats_board("https://boards.greenhouse.io/larkspurlabs/jobs/4001"), ("greenhouse", "larkspurlabs"))
        self.assertEqual(find_jobs.ats_board("https://job-boards.eu.greenhouse.io/mapletern/jobs/5001"), ("greenhouse-eu", "mapletern"))
        self.assertEqual(find_jobs.ats_board("https://jobs.ashbyhq.com/Copper%20Wren/abc-123"), ("ashby", "Copper Wren"))
        self.assertEqual(find_jobs.ats_board("https://jobs.lever.co/quillfern/abc-123"), ("lever", "quillfern"))
        self.assertIsNone(find_jobs.ats_board("https://quillfern.wd5.myworkdayjobs.com/External/job/123"))
        self.assertIsNone(find_jobs.ats_board("https://jobs.ashbyhq.com/quillfern"))

    def test_unsearched_boards(self):
        known = find_jobs.GREENHOUSE[0]
        self.assertEqual(find_jobs.unsearched_boards([
            f"https://job-boards.greenhouse.io/{known}/jobs/1",
            "https://job-boards.greenhouse.io/larkspurlabs/jobs/2",
            "https://job-boards.greenhouse.io/larkspurlabs/jobs/3",
            "https://job-boards.eu.greenhouse.io/mapletern/jobs/4",
            "https://example.test/careers",
        ]), [("greenhouse", "larkspurlabs"), ("greenhouse-eu", "mapletern")])


class Level(unittest.TestCase):
    def match(self, title, text="We use Vue and TypeScript."):
        return find_jobs.coarse_match(title, text)

    def test_unleveled_title_needs_vue_or_angular(self):
        self.assertTrue(self.match("Software Engineer"))
        self.assertTrue(self.match("Web Developer", "Angular and C#"))
        self.assertFalse(self.match("Software Engineer", "We use React and TypeScript."))
        self.assertTrue(self.match("Senior Software Engineer", "We use React and TypeScript."))

    def test_under_level_titles_are_dropped(self):
        for title in ("Junior Developer", "Jr. Web Developer", "Software Engineer I", "Software Engineer II, Fullstack",
                      "Software Engineer (L2)", "Software Engineer 1", "Entry-Level Developer", "Software Engineering Intern",
                      "New Grad Software Engineer", "Associate Software Engineer", "Mid-Level Frontend Engineer", "Mid Frontend Engineer"):
            self.assertFalse(self.match(title), title)

    def test_senior_levels_are_kept(self):
        for title in ("Senior Software Engineer II", "Software Engineer III", "AI Software Engineer"):
            self.assertTrue(self.match(title), title)


class AshbyRemote(unittest.TestCase):
    def test_workplace_type_wins_over_is_remote(self):
        self.assertTrue(find_jobs.ashby_remote({"isRemote": True, "workplaceType": "Remote", "location": "US"}))
        self.assertFalse(find_jobs.ashby_remote({"isRemote": True, "workplaceType": "Hybrid", "location": "Denver"}))
        self.assertFalse(find_jobs.ashby_remote({"isRemote": True, "workplaceType": "OnSite", "location": None}))

    def test_missing_workplace_type_falls_back(self):
        self.assertTrue(find_jobs.ashby_remote({"isRemote": True, "workplaceType": None, "location": "Denver"}))
        self.assertFalse(find_jobs.ashby_remote({"location": "Denver"}))

    def test_location_that_says_remote_is_kept(self):
        self.assertTrue(find_jobs.ashby_remote({"workplaceType": "Hybrid", "location": "Remote - US"}))
        self.assertTrue(find_jobs.ashby_remote(
            {"workplaceType": "Hybrid", "location": "Denver", "secondaryLocations": [{"location": "Remote (US)"}]}))


class Sources(unittest.TestCase):
    """Fetchers with find_jobs.get replaced."""

    def setUp(self):
        self.urls = []
        find_jobs.FAILED_FEEDS[:] = []
        self.addCleanup(find_jobs.FAILED_FEEDS.clear)

    def serve(self, data):
        def get(url, accept=None):
            self.urls.append(url)
            return json.dumps(data)
        patch = mock.patch.object(find_jobs, "get", get)
        patch.start()
        self.addCleanup(patch.stop)

    def himalayas(self, **over):
        return {"title": "Senior Frontend Engineer", "companyName": "Larkspur Labs", "description": "<p>Vue and TypeScript</p>",
                "minSalary": 120000, "maxSalary": 150000, "salaryPeriod": "annual", "currency": "USD", "pubDate": 1797000000,
                "applicationLink": "https://himalayas.app/companies/larkspur-labs/jobs/senior-frontend-engineer",
                "guid": "larkspur-1", **over}

    def test_lever_reads_lists_and_workplace_type(self):
        job = {"text": "Senior Software Engineer", "categories": {"location": "Denver, CO"}, "workplaceType": "remote",
               "descriptionPlain": "We make ledgers.", "hostedUrl": "https://jobs.lever.co/quillfern/1",
               "lists": [{"text": "You bring", "content": "<li>Angular</li>"}]}
        self.serve([job, {**job, "workplaceType": "onsite"}])
        out = find_jobs.from_lever("quillfern")
        self.assertEqual([j["stack"] for j in out], [["angular"]])

    def test_ashby_record_names_every_location(self):
        self.serve({"jobs": [{"title": "Senior Frontend Engineer", "descriptionPlain": "Vue", "workplaceType": "Hybrid",
                              "location": "Denver", "secondaryLocations": [{"location": "Remote (US)"}]}]})
        self.assertEqual([j["location"] for j in find_jobs.from_ashby("quillfern")], ["Denver | Remote (US)"])

    def test_himalayas_fulltime(self):
        self.serve({"jobs": [self.himalayas(), self.himalayas(guid="larkspur-2", title="Senior Product Designer")]})
        out = find_jobs.from_himalayas("fulltime")
        self.assertEqual([(j["company"], j["salary"], j["source"]) for j in out], [("Larkspur Labs", 150000, "Himalayas")])
        self.assertEqual(len(self.urls), len(find_jobs.HIMALAYAS_FULLTIME_QUERIES))
        self.assertTrue(all("employment_type=Full+Time" in u and "country=US" in u for u in self.urls))

    def test_himalayas_contract(self):
        self.serve({"jobs": []})
        find_jobs.from_himalayas("contract")
        self.assertEqual(len(self.urls), len(find_jobs.HIMALAYAS_QUERIES))
        self.assertTrue(all("employment_type=Contractor" in u for u in self.urls))

    def test_himalayas_pay_in_other_units_is_undisclosed(self):
        self.serve({"jobs": [self.himalayas(currency="EUR"), self.himalayas(guid="b", salaryPeriod="monthly"),
                             self.himalayas(guid="c", salaryPeriod="hourly", minSalary=60, maxSalary=75)]})
        self.assertEqual([(j["salary"], j["rate_hourly"]) for j in find_jobs.from_himalayas()],
                         [(None, None), (None, None), (156000, 75)])


class SalaryFloor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def path(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return path

    def test_config_value_or_default(self):
        self.assertEqual(prefilter.salary_floor(os.path.join(self.dir, "none.json")), 100_000)
        self.assertEqual(prefilter.salary_floor(self.path("a.json", {"requirements": {"min_salary": 175000}})), 100_000)
        self.assertEqual(prefilter.salary_floor(self.path("b.json", {"requirements": {"salary_floor": 130000}})), 130_000)
        self.assertEqual(prefilter.salary_floor(self.path("c.json", {"requirements": {"salary_floor": None}})), 100_000)

    def run_prefilter(self, *args):
        jobs = [{"title": f"Senior Engineer {pay}", "company": "Maple Tern", "salary": pay, "stack": ["vue"]}
                for pay in (90000, 140000, None)]
        out = os.path.join(self.dir, "out.json")
        argv = ["prefilter.py", self.path("in.json", jobs), out, *args]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(prefilter, "salary_floor", lambda path: 100_000):
            prefilter.main()
        with open(out, encoding="utf-8") as fh:
            return [j["salary"] for j in json.load(fh)]

    def test_floor_applied(self):
        self.assertEqual(self.run_prefilter(), [140000, None])
        self.assertEqual(self.run_prefilter("--min-salary", "150000"), [None])


class Fetch(unittest.TestCase):
    def setUp(self):
        self._get, find_jobs.FAILED_FEEDS[:] = find_jobs.get, []

    def tearDown(self):
        find_jobs.get = self._get
        find_jobs.FAILED_FEEDS[:] = []

    def test_unreachable_feed_is_reported(self):
        def boom(url, accept=None):
            raise OSError("down")
        find_jobs.get = boom
        self.assertEqual(find_jobs.from_vuejobs(), [])
        self.assertEqual(find_jobs.FAILED_FEEDS, [("VueJobs", "feed", "OSError")])

    def fake(self, pages):
        feed_xml = feed(
            item("Senior Frontend Engineer", "Larkspur Labs", "Denver, CO, US", "larkspur-labs-senior-frontend-engineer"),
            item("Senior Software Engineer", "Copper Wren", "Boise, ID, US", "copper-wren-senior-software-engineer"),
            item("Senior Vue Developer", "Quill &amp; Fern", "Remote", "quill-fern-senior-vue-developer"))

        def get(url, accept=None):
            if url == find_jobs.VUEJOBS_FEED:
                return feed_xml
            self.assertEqual(accept, "text/html")
            if url not in pages:
                raise OSError("down")
            return pages[url]
        find_jobs.get = get
        find_jobs.VUEJOBS_APPLY_URLS[:] = []

    def test_pages_enrich_and_drop_on_site(self):
        self.fake({
            "https://vuejobs.com/jobs/larkspur-labs-senior-frontend-engineer": page(salary=usd(160000, 190000)),
            "https://vuejobs.com/jobs/copper-wren-senior-software-engineer":
                page(apply_href="https://jobs.lever.co/copperwren/abc", location_type=None),
        })
        jobs = find_jobs.from_vuejobs()
        self.assertEqual([j["company"] for j in jobs], ["Larkspur Labs"])
        lark = jobs[0]
        self.assertEqual(lark["url"], "https://job-boards.greenhouse.io/larkspurlabs/jobs/4001")
        self.assertEqual(lark["via"], "https://vuejobs.com/jobs/larkspur-labs-senior-frontend-engineer")
        self.assertEqual(lark["salary"], 190000)
        self.assertEqual(lark["posted"], "2026-12-04")
        self.assertIn("typescript", lark["stack"])
        self.assertEqual(lark["snippet"], "We build Vue 3 apps in TypeScript.")
        # an unreadable page's post is skipped, and reported
        self.assertEqual(find_jobs.FAILED_FEEDS, [("VueJobs", "job pages", "1 of 3 unreadable, skipped")])
        # the on-site post's board is still listed for the ATS lists
        self.assertIn("https://jobs.lever.co/copperwren/abc", find_jobs.VUEJOBS_APPLY_URLS)

    def test_bad_page_date_falls_back_to_feed(self):
        self.fake({"https://vuejobs.com/jobs/larkspur-labs-senior-frontend-engineer": page(date="soon")})
        self.assertEqual(find_jobs.from_vuejobs()[0]["posted"], "2026-12-16")

    def test_remote_only_can_be_turned_off(self):
        self.fake({"https://vuejobs.com/jobs/copper-wren-senior-software-engineer": page(location_type=None)})
        find_jobs.VUEJOBS_REMOTE_ONLY = False
        try:
            self.assertIn("Copper Wren", [j["company"] for j in find_jobs.from_vuejobs()])
        finally:
            find_jobs.VUEJOBS_REMOTE_ONLY = True

    def test_not_us_eligible_is_dropped(self):
        self.fake({"https://vuejobs.com/jobs/larkspur-labs-senior-frontend-engineer": page(countries=("PT",))})
        self.assertNotIn("Larkspur Labs", [j["company"] for j in find_jobs.from_vuejobs()])

    def test_bad_xml_is_reported(self):
        find_jobs.get = lambda url, accept=None: "<html>not a feed"
        self.assertEqual(find_jobs.from_vuejobs(), [])
        self.assertEqual(find_jobs.FAILED_FEEDS[0][:2], ("VueJobs", "feed"))


if __name__ == "__main__":
    unittest.main()
