"""Tests for find_jobs.py's VueJobs source: python3 -m unittest test_find_jobs (in this folder).
Every employer, title and link here is invented. Nothing is fetched."""
import unittest

import find_jobs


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
        xml = feed(item("Senior Engineer (PHP &amp;amp; Vue)", "Larkspur Labs", "Remote", "x"))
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


class Fetch(unittest.TestCase):
    def setUp(self):
        self._get, find_jobs.FAILED_FEEDS[:] = find_jobs.get, []

    def tearDown(self):
        find_jobs.get = self._get
        find_jobs.FAILED_FEEDS[:] = []

    def test_unreachable_feed_is_reported(self):
        def boom(url):
            raise OSError("down")
        find_jobs.get = boom
        self.assertEqual(find_jobs.from_vuejobs(), [])
        self.assertEqual(find_jobs.FAILED_FEEDS, [("VueJobs", "feed", "OSError")])

    def test_bad_xml_is_reported(self):
        find_jobs.get = lambda url: "<html>not a feed"
        self.assertEqual(find_jobs.from_vuejobs(), [])
        self.assertEqual(find_jobs.FAILED_FEEDS[0][:2], ("VueJobs", "feed"))


if __name__ == "__main__":
    unittest.main()
