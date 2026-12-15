"""BL-06: résumé links other than docs.google.com/document/d/ (Drive files, the /u/0/ form,
Dropbox, LinkedIn) answered 400 "doesn't look like a Google Docs document link". These pin
which links are read, what the person is told for the ones that cannot be, and that the
fetch never leaves Google's or Dropbox's hosts (the server must not fetch arbitrary URLs)."""
import io
import os
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import resume_parser as rp  # noqa: E402


class _Resp:
    def __init__(self, data, ctype="application/octet-stream", status=200):
        self.status, self._data = status, data
        self.headers = {"Content-Type": ctype}

    def read(self, n=-1):
        return self._data if n < 0 else self._data[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _opener_returning(resp, seen):
    class _O:
        def open(self, req, timeout=None):
            seen.append(req.full_url)
            return resp
    return _O()


def _docx_bytes(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml",
                   '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>")
    return buf.getvalue()


class LinkKinds(unittest.TestCase):
    def test_kinds(self):
        cases = {
            "https://docs.google.com/document/d/abcDEF123/edit": "gdoc",
            "https://docs.google.com/document/u/0/d/abcDEF123/edit": "gdoc",
            "https://drive.google.com/file/d/1abcdefghijk/view?usp=sharing": "gdrive",
            "https://drive.google.com/open?id=1abcdefghijk": "gdrive",
            "https://www.dropbox.com/scl/fi/xyz/cv.pdf?rlkey=k&dl=0": "dropbox",
            "https://www.linkedin.com/in/someone/": "linkedin",
            "http://169.254.169.254/latest/meta-data": "other",
            "https://docs.google.com.evil.example/document/d/x": "other",
        }
        for url, kind in cases.items():
            self.assertEqual(rp.link_kind(url), kind, url)


class Fetches(unittest.TestCase):
    def _run(self, url, resp):
        seen = []
        with mock.patch.object(rp, "build_opener", return_value=_opener_returning(resp, seen)):
            return rp.fetch_resume_link_text(url), seen

    def test_google_doc_in_the_signed_in_u0_form_is_exported(self):
        text, seen = self._run("https://docs.google.com/document/u/0/d/abcDEF123/edit",
                               _Resp(b"Jane Doe\nPython engineer", "text/plain"))
        self.assertIn("Python engineer", text)
        self.assertEqual(seen, ["https://docs.google.com/document/d/abcDEF123/export?format=txt"])

    def test_google_doc_that_is_not_shared_says_how_to_share_it(self):
        with self.assertRaises(ValueError) as cm:
            self._run("https://docs.google.com/document/d/abcDEF123/edit",
                      _Resp(b"<!DOCTYPE html><html>Sign in", "text/html"))
        self.assertIn("Anyone with the link", str(cm.exception))

    def test_drive_pdf_link_is_downloaded_and_read(self):
        with mock.patch.object(rp, "extract_text", return_value="parsed pdf") as ex:
            text, seen = self._run("https://drive.google.com/file/d/1abcdefghijk/view?usp=sharing",
                                   _Resp(b"%PDF-1.7 ...", "application/pdf"))
        self.assertEqual(text, "parsed pdf")
        self.assertEqual(ex.call_args[0][1], "resume.pdf")
        self.assertEqual(seen, ["https://drive.google.com/uc?export=download&id=1abcdefghijk"])

    def test_drive_docx_link_is_read(self):
        text, _ = self._run("https://drive.google.com/open?id=1abcdefghijk",
                            _Resp(_docx_bytes("Kubernetes SRE"), "application/vnd.openxmlformats"))
        self.assertIn("Kubernetes SRE", text)

    def test_drive_html_page_means_not_shared(self):
        with self.assertRaises(ValueError) as cm:
            self._run("https://drive.google.com/file/d/1abcdefghijk/view",
                      _Resp(b"<html>Google Drive - Sign in</html>", "text/html"))
        self.assertIn("Anyone with the link", str(cm.exception))

    def test_drive_folder_link_is_refused_with_instructions(self):
        with self.assertRaises(ValueError) as cm:
            rp.fetch_resume_link_text("https://drive.google.com/drive/folders/")
        self.assertIn("Copy link", str(cm.exception))

    def test_dropbox_link_is_forced_to_download(self):
        with mock.patch.object(rp, "extract_text", return_value="parsed") :
            _, seen = self._run("https://www.dropbox.com/scl/fi/xyz/cv.pdf?rlkey=k&dl=0",
                                _Resp(b"%PDF-1.4", "application/pdf"))
        self.assertTrue(seen[0].startswith("https://www.dropbox.com/scl/fi/xyz/cv.pdf?"))
        self.assertIn("dl=1", seen[0])
        self.assertNotIn("dl=0", seen[0])

    def test_linkedin_gets_save_to_pdf_instructions_without_a_fetch(self):
        with mock.patch.object(rp, "build_opener") as bo:
            with self.assertRaises(ValueError) as cm:
                rp.fetch_resume_link_text("https://www.linkedin.com/in/someone")
        bo.assert_not_called()
        self.assertIn("Save to PDF", str(cm.exception))

    def test_other_hosts_are_never_fetched(self):
        for url in ("http://169.254.169.254/latest/meta-data", "https://example.com/cv.pdf",
                    "file:///etc/passwd", "https://docs.google.com.evil.example/document/d/x"):
            with mock.patch.object(rp, "build_opener") as bo:
                with self.assertRaises(ValueError):
                    rp.fetch_resume_link_text(url)
            bo.assert_not_called()

    def test_oversized_file_is_refused(self):
        big = b"%PDF" + b"0" * (rp._MAX_UPLOAD_BYTES + 10)
        with self.assertRaises(ValueError) as cm:
            self._run("https://drive.google.com/file/d/1abcdefghijk/view", _Resp(big))
        self.assertIn("too large", str(cm.exception))


class Redirects(unittest.TestCase):
    def _redirect(self, newurl):
        h = rp._AllowlistRedirects()
        req = rp.Request("https://drive.google.com/uc?export=download&id=1abcdefghijk")
        return h.redirect_request(req, None, 302, "Found", {}, newurl)

    def test_google_content_hosts_are_followed(self):
        self.assertIsNotNone(self._redirect("https://doc-0s-a8-docs.googleusercontent.com/docs/x"))
        self.assertIsNotNone(self._redirect("https://uc12.dl.dropboxusercontent.com/cd/0/x"))

    def test_redirect_off_the_allowlist_is_refused(self):
        for bad in ("http://127.0.0.1:5432/", "https://attacker.example/x",
                    "http://doc.googleusercontent.com/x", "https://googleusercontent.com.evil.io/"):
            with self.assertRaises(ValueError, msg=bad):
                self._redirect(bad)


if __name__ == "__main__":
    unittest.main()
