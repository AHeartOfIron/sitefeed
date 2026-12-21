# Third-party software

sitefeed depends on the packages below. All are under permissive licences. There are no GPL, LGPL or AGPL dependencies.

| Package | Used for | Licence |
|---|---|---|
| httpx | HTTP client | BSD-3-Clause |
| trafilatura | Article text, title, date, author | Apache-2.0 |
| feedgen | Writing Atom files | BSD-2-Clause (dual licensed with LGPL-3.0, used under BSD-2-Clause) |
| PyYAML | Recipe files | MIT |
| lxml | HTML and XML parsing | BSD-3-Clause |
| playwright (optional) | Headless Chromium for discovery and fallback | Apache-2.0 |
| pytest (dev only) | Tests | MIT |

Transitive packages that trafilatura pulls in (htmldate, courlan, justext, dateparser, charset-normalizer, urllib3) are Apache-2.0, BSD or MIT.
Chromium itself, downloaded by Playwright, is under the Chromium BSD-style licences.
Check `pip-licenses` in your own environment before you redistribute.
