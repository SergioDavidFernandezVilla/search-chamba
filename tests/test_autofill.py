import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from playwright.async_api import async_playwright
from pypdf import PdfWriter

from backend.autofill.runner import Mapping, Mappings, fill, trusted
from backend.profile import load_profile


class Autofill(unittest.IsolatedAsyncioTestCase):
    async def test_visible(self):
        profile = load_profile()
        profile.personal.update(first_name="Ana", last_name="Gil", email="a@b.co", phone="123", location="MX")
        profile.links.update(linkedin="li", github="gh", portfolio="web")
        profile.answers.update(languages="English", availability="Now")
        with tempfile.TemporaryDirectory() as temp:
            pdf = Path(temp) / "test.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.write(pdf)
            async with async_playwright() as pw:
                args = ["--headless=new"] if os.getenv("CI") else []
                browser = await pw.chromium.launch_persistent_context(temp, headless=False, args=args, offline=True)
                for ats, names in [
                    ("greenhouse", '<input id="first_name"><input id="last_name">'),
                    ("lever", '<input name="name">'),
                    ("ashby", '<input name="_systemfield_name">'),
                ]:
                    with self.subTest(ats=ats):
                        page = await browser.new_page()
                        await page.set_content(f"""
                        <form onsubmit="window.sent=true;return false">
                        {names}<label>Email<input type=email></label>
                        <label>Phone<input type=tel></label><label>Location<input></label>
                        <label>LinkedIn URL<input></label><label>GitHub<input></label>
                        <label>Portfolio<input></label>
                        <input type=file name="{"_systemfield_resume" if ats == "ashby" else "resume"}"><label>Cover letter<input type=file></label>
                        <label>Visa sponsorship<input></label>
                        <label>Work authorization<input></label>
                        <label>Salario esperado<input></label>
                        <label>Gender<select><option value="">Choose</option></select></label>
                        <label>Language<select><option value="">Choose</option><option>English</option></select></label>
                        <fieldset><legend>Availability</legend>
                        <label><input type=radio name=start>Now</label>
                        <label><input type=radio name=start>Later</label></fieldset>
                        <label>Notes<textarea>keep</textarea></label>
                        <button type=submit onclick="window.clicked=true">Submit</button></form>""")

                        async def mapping(client, schema, prompt, job, p, data):
                            return Mappings(
                                mappings=[
                                    Mapping(ref=q["ref"], answer_key={"Language": "languages", "Availability": "availability"}[q["label"]])
                                    for q in data["questions"]
                                ]
                            )

                        with patch("backend.autofill.runner.ask", new=AsyncMock(side_effect=mapping)):
                            count, blocked = await fill(page, ats, profile, pdf, object())
                        self.assertEqual(blocked, 4)
                        self.assertEqual(count, 11 if ats == "greenhouse" else 10)
                        self.assertEqual(await page.locator("input[type=file]").evaluate_all("els=>els.map(e=>e.files.length)"), [1, 0])
                        self.assertEqual(await page.get_by_label("Language").input_value(), "English")
                        self.assertTrue(await page.get_by_label("Now").is_checked())
                        self.assertEqual(await page.get_by_label("Notes").input_value(), "keep")
                        self.assertFalse(await page.evaluate("!!(window.clicked||window.sent)"))
                        await page.evaluate("""document.body.insertAdjacentHTML('beforeend',
                            '<label>EEO<input></label>')""")
                        self.assertEqual(await page.get_by_text("REVISAR MANUALMENTE").count(), 5)
                        self.assertTrue(
                            await page.locator("[data-review-required]").evaluate_all(
                                "els=>els.every(e=>!e.value && e.style.border==='3px solid rgb(239, 68, 68)')"
                            )
                        )
                        await page.close()
                await browser.close()

    def test_hosts(self):
        self.assertFalse(trusted("https://jobs.lever.co.example.org", "lever"))
        self.assertFalse(trusted("http://jobs.lever.co", "lever"))
        self.assertTrue(trusted("https://jobs.ashbyhq.com/a", "ashby"))
