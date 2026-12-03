"""Provider registry: the ONLY place stages get providers from.

A company provider is a module (or class) with:
    NAME, PAID, KEY                      # name used in config, whether it costs money, env key it needs
    company(domain, record) -> dict      # any of: name, industry, employees, hq_city, hq_state,
                                         #   hq_country, linkedin_url, description, phone
A person provider additionally has:
    person(p) -> dict                    # p = {first_name, last_name, name, domain, linkedin_url}
                                         # returns any of: email, title, linkedin_url, phone

Return only what you actually got back; leave out (or None) anything you didn't. To add a
provider (Hunter, Clearbit, your own database...), write a module with that shape in this folder
and add it to COMPANY / PERSON below. Its NAME is what goes in the config's `providers:` lists.
"""
from __future__ import annotations

from ..common import demo_mode
from . import apollo, prospeo, verify as _verify, website

if demo_mode():
    from . import demo as _demo
    website_impl, prospeo_impl, apollo_impl = _demo.Website, _demo.Prospeo, _demo.Apollo
    mx_hosts, verify = _demo.mx_hosts, _demo.verify
    fetch_pages = _demo.Website.pages
else:
    website_impl, prospeo_impl, apollo_impl = website, prospeo, apollo
    mx_hosts, verify = _verify.mx_hosts, _verify.verify
    fetch_pages = website.pages

COMPANY = {p.NAME: p for p in (website_impl, prospeo_impl, apollo_impl)}
PERSON = {p.NAME: p for p in (prospeo_impl, apollo_impl)}
VERIFIERS = list(_verify.VERIFIERS)
VERIFIER_KEYS = _verify.KEYS
classify_esp = _verify.classify_esp
