"""Known-provisions registries → NEW/KNOWN tagging.

Confirms the populated `data/known_provisions/<C>.yaml` files make the distinction
real: a provision in the Round 1 Database tags KNOWN, anything beyond it tags NEW.
"""

from __future__ import annotations

from functools import lru_cache

import pytest
import yaml

from ardea.config import load_known_provisions
from ardea.config.loaders import find_repo_root
from ardea.domain.discovery import KnownProvisionIndex
from ardea.domain.models import DiscoveryTag


@lru_cache(maxsize=8)
def mirror_index(cc: str) -> KnownProvisionIndex:
    """A KnownProvisionIndex built ONLY from the bundled YAML mirror — the
    bare-clone reuse path. Unlike ``load_known_provisions`` it never consults the
    organisers' Round-1 CSV, so URL-reuse assertions are deterministic whether or
    not the untracked ``Database/`` files happen to be present on this machine."""
    raw = yaml.safe_load(
        (find_repo_root() / "data" / "known_provisions" / f"{cc}.yaml").read_text()
    )
    known_laws = [{"country": cc, "law": k["law"], "url": k["url"]} for k in raw["known_laws"]]
    return KnownProvisionIndex(raw.get("provisions"), known_laws=known_laws)


def test_url_reuse_is_law_level_and_does_not_change_tagging() -> None:
    """The Round 1 inventory supplies official URLs for reuse, but NEVER promotes a
    new article of a surveyed law to KNOWN (tagging stays article-level)."""
    idx = KnownProvisionIndex(
        entries=[{"country": "SG", "law": "Personal Data Protection Act 2012", "article": "26"}],
        known_laws=[
            {
                "country": "SG",
                "law": "Personal Data Protection Act 2012",
                "url": "https://sso.agc.gov.sg/Act/PDPA2012",
            }
        ],
    )
    # URL reuse matches the law tolerantly...
    assert idx.urls_for("SG", "Personal Data Protection Act 2012") == [
        "https://sso.agc.gov.sg/Act/PDPA2012"
    ]
    # ...but a NON-surveyed article of that same known law is still NEW.
    assert idx.classify("SG", "Personal Data Protection Act 2012", "Section 13") is DiscoveryTag.NEW
    # ...and an unknown law has no reusable URL.
    assert idx.urls_for("SG", "Some Other Act 1999") == []


def test_sg_registry_is_populated() -> None:
    assert len(load_known_provisions("SG")) >= 1


def test_known_provision_tags_known() -> None:
    idx = load_known_provisions("SG")
    # PDPA s26 (cross-border transfer) is in the Round 1 DB; match is tolerant of
    # "Section 26" / "s. 26" / "Art 26" forms.
    assert (
        idx.classify("SG", "Personal Data Protection Act 2012", "Section 26") is DiscoveryTag.KNOWN
    )
    assert idx.classify("SG", "Personal Data Protection Act 2012", "s. 26") is DiscoveryTag.KNOWN


def test_unlisted_provision_tags_new() -> None:
    idx = load_known_provisions("SG")
    # A PDPA section not in the database, and the reference-chased Transfer Regs,
    # are genuinely beyond the sample kit -> NEW.
    assert idx.classify("SG", "Personal Data Protection Act 2012", "Section 13") is DiscoveryTag.NEW
    assert (
        idx.classify("SG", "Personal Data Protection (Transfer) Regulations 2021", "Section 9")
        is DiscoveryTag.NEW
    )


# One representative KNOWN section per distinct law, so a name-normalization
# regression in any law is caught (not just the first one).
_AU_KNOWN = [
    ("My Health Records Act 2012", "Section 77"),
    ("Privacy Act 1988", "Section 33D(1)"),
    ("Data Availability and Transparency Act 2022", "Section 104"),
    ("Telecommunications (Interception and Access) Act 1979", "Section 187C"),
    ("Australian Security Intelligence Organisation Act 1979", "Section 25A"),
]
_MY_KNOWN = [
    ("Personal Data Protection Act 2010", "Section 129"),
    # 12A/12B are deliberately kept: the DB cites them (lowercase "12a"/"12b",
    # Ind 7.1/7.4) as 2024-amendment PDPA sections; live docs cite them as PDPA.
    ("Personal Data Protection Act 2010", "Section 12A"),
    ("Personal Data Protection Act 2010", "Section 12B"),
    ("Income Tax Act 1967", "Section 82"),
    ("Services Tax Act 2018", "Section 24"),
    ("Cyber Security Act 2024", "Section 46"),
    ("Security Offences (Special Measures) Act 2012", "Section 6(3)"),
    ("Criminal Procedure Code 2018", "Section 116B"),
]


@pytest.mark.parametrize(("law", "article"), _AU_KNOWN)
def test_au_known(law: str, article: str) -> None:
    assert load_known_provisions("AU").classify("AU", law, article) is DiscoveryTag.KNOWN


@pytest.mark.parametrize(("law", "article"), _MY_KNOWN)
def test_my_known(law: str, article: str) -> None:
    assert load_known_provisions("MY").classify("MY", law, article) is DiscoveryTag.KNOWN


# Round-1 URL REUSE from the bundled `known_laws:` block — offline, with NO
# organiser Database/ CSV present. Regression guard for #41: the loader used to
# read only `provisions:` and ignore YAML URLs, so `urls_for` was a live-but-empty
# no-op on a bare clone. One representative law per economy + URL scheme.
_REUSE_URLS = [
    ("SG", "Personal Data Protection Act 2012", "https://sso.agc.gov.sg/Act/PDPA2012"),
    ("SG", "Companies Act 1967", "https://sso.agc.gov.sg/Act/CoA1967"),
    ("AU", "Privacy Act 1988", "https://www.legislation.gov.au/C2004A03712/latest"),
    (
        "AU",
        "Data Availability and Transparency Act 2022",
        "https://www.legislation.gov.au/C2022A00011/latest",
    ),
    ("MY", "Personal Data Protection Act 2010", "https://lom.agc.gov.my/akta/Act709"),
    ("MY", "Criminal Procedure Code 2018", "https://lom.agc.gov.my/akta/Act593"),
]


@pytest.mark.parametrize(("cc", "law", "url"), _REUSE_URLS)
def test_bundled_known_laws_supply_reuse_urls_offline(cc: str, law: str, url: str) -> None:
    assert url in mirror_index(cc).urls_for(cc, law)


# Laws the mirror gained when it was reconciled to the full Round-1 baseline
# (#41, reconciliation half): P6/P7 statutes the DB surveys that were previously
# absent from the hand-picked `known_laws:` subset. Asserted against the BUNDLED
# YAML directly (not `load_known_provisions`, which prefers the organiser CSV when
# it is present) so this is deterministic on any machine — it is the mirror, i.e.
# the bare-clone reuse path, that must carry these.
_MIRROR_RECONCILED = [
    ("SG", "Cybersecurity Act 2018", "https://sso.agc.gov.sg/Acts-Supp/9-2018/"),
    ("SG", "Telecommunications Act 1999", "https://sso.agc.gov.sg/Act/TA1999"),
    ("SG", "Banking Act 1970", "https://sso.agc.gov.sg/Act/BA1970"),
    (
        "AU",
        "Security of Critical Infrastructure Act 2018",
        "https://www.legislation.gov.au/C2018A00029/latest",
    ),
    ("AU", "Criminal Code Act 1995", "https://www.legislation.gov.au/C2004A04868/latest"),
    ("AU", "Telecommunications Act 1997", "https://www.legislation.gov.au/C2004A05145/latest"),
    ("MY", "Computer Crimes Act 1997", "https://lom.agc.gov.my/akta/Act563"),
]


@pytest.mark.parametrize(("cc", "law", "url"), _MIRROR_RECONCILED)
def test_reconciled_mirror_supplies_reuse_url(cc: str, law: str, url: str) -> None:
    assert url in mirror_index(cc).urls_for(cc, law)


def test_reuse_url_matches_law_tolerantly_without_year() -> None:
    # A live document titling the act without its year ("...Act") still reuses the URL.
    idx = mirror_index("SG")
    assert idx.urls_for("SG", "Personal Data Protection Act") == [
        "https://sso.agc.gov.sg/Act/PDPA2012"
    ]


def test_bundled_url_reuse_does_not_change_tagging() -> None:
    # URL reuse is law-level; a non-surveyed article of a known law is still NEW.
    idx = mirror_index("MY")
    assert idx.urls_for("MY", "Personal Data Protection Act 2010")  # carries a reuse URL
    assert (
        idx.classify("MY", "Personal Data Protection Act 2010", "Section 999") is DiscoveryTag.NEW
    )


def test_misattributed_provisions_are_not_known() -> None:
    # Regression: sections that the DB attributes to a DIFFERENT act, or that were
    # decimal-code mis-harvests, must NOT be tagged KNOWN under the wrong law.
    au = load_known_provisions("AU")
    assert (
        au.classify("AU", "Telecommunications (Interception and Access) Act 1979", "Section 317ZH")
        is DiscoveryTag.NEW  # 317ZH belongs to the Assistance and Access Act 2018
    )
    assert (
        au.classify("AU", "Australian Security Intelligence Organisation Act 1979", "Section 6")
        is DiscoveryTag.NEW  # s6 belongs to the Identify and Disrupt Act 2021
    )
    my = load_known_provisions("MY")
    # s1/s3 were decimal Code-of-Practice refs (1.1, 3.1) mis-harvested as PDPA sections.
    assert my.classify("MY", "Personal Data Protection Act 2010", "Section 1") is DiscoveryTag.NEW
    assert my.classify("MY", "Personal Data Protection Act 2010", "Section 3") is DiscoveryTag.NEW
