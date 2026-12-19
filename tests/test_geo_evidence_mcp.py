import unittest

from backend.pipeline.assessment import Requirement, audit
from backend.pipeline.geo_prefilter import location_barrier


class GeographicReview(unittest.TestCase):
    def test_barriers(self):
        for loc, body in [
            ("Remote Mexico City", "The role is hybrid, for candidates based in Lima, Bogotá, or Mexico City."),
            ("Remote", "Residence in Poland, with a valid work authorization"),
            ("Remote Beijing, China", ""),
            ("Remote - US", ""),
            ("Remote (US/Canada)", ""),
            ("Anywhere in the World", "Work remote within the United States."),
            ("Remote Philippines", "You will be required to commute to the office 3 days per week."),
            ("Remote - New Mexico", ""),
            ("Hybrid", "Available Locations: Austin, Texas"),
        ]:
            self.assertTrue(location_barrier(loc, body), loc)

    def test_uncertain_or_allowed(self):
        for loc, body in [
            ("Remote Brazil", "Location: Remote | LATAM"),
            ("Remote - USA, CAN, MEX", ""),
            ("Remote San Francisco; Mexico", ""),
            ("Remote", "Our team in London works US hours."),
            ("Remote", "You will not be required to work from the office."),
            ("Remote", "Remote within the US, Canada or Mexico."),
            ("Mexico", "We recommend attendance at occasional office events."),
            ("LATAM", "Hybrid search and hybrid cloud"),
            ("Remote US hours", ""),
        ]:
            self.assertFalse(location_barrier(loc, body), loc)


class EvidenceReview(unittest.TestCase):
    def test_bilingual(self):
        for title, quote, proof, expected in [
            ("Evaluación de modelos", "Model evaluation", ["Ran benchmarks with F1 and Recall@3"], True),
            ("Procesamiento de pagos", "Payment processing", ["Integrated Stripe webhooks"], True),
            ("Ingesta asíncrona", "Async ingestion", ["Built an async ingestion pipeline"], True),
            ("Concurrencia", "Concurrency", ["Implemented per-charge locks"], True),
            ("Python y SQL", "Python and SQL", ["Built FastAPI endpoints", "Managed PostgreSQL"], True),
            ("Python", "Python and Rust", ["Built FastAPI endpoints"], False),
            ("Go o Python", "Go or Python", ["Built FastAPI endpoints"], True),
            ("AWS", "AWS", ["Used LocalStack to emulate AWS services"], False),
            ("Java", "Java", ["Implemented JavaScript"], False),
            ("Kubernetes", "Kubernetes", ["Used Docker"], False),
            ("Python", "5 years of Python", ["Built FastAPI endpoints"], False),
            ("RAG", "RAG", ["No experience building RAG applications"], False),
        ]:
            facts = dict(enumerate(proof))
            facts = {str(k): v for k, v in facts.items()}
            req = Requirement(name=title, quote=quote, kind="mandatory", status="met", evidence_ids=list(facts), explanation="test")
            with self.subTest(title=title, quote=quote):
                self.assertEqual(audit([req], [quote], facts)[0]["status"] == "met", expected)
