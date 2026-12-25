# Owner decisions before a wider distribution (#12)

Decision paper, 2026-12-24. Web sources were accessed on that day; "excerpt"
marks those seen only as a search result, not opened. Prices
are list prices and can change. **Nothing here is legal advice**, and no account, certificate
or key was created.

| # | Decision | Recommendation |
| --- | --- | --- |
| 1 | Name | Choose a more distinctive name before anything is signed |
| 2 | Publisher | Publish as a natural person, "Marcel Petrick" |
| 3a | Windows signing | Apply to SignPath Foundation; fallback Certum Open Source (49 EUR) |
| 3b | macOS signing | Join the Apple Developer Program (99 USD a year) once Mac testers confirm the app |
| 4 | Update signing key | A separate key made offline by the owner, with a spare key |
| 5 | Linux distributions | Claim Ubuntu 22.04 and 24.04 as supported, list the rest as expected |
| 6 | Intel Macs | Keep the build as an extra without promise, drop it when it first costs real effort |

Order: 1 → 2 → 3, because name and publisher end up in certificates, in the macOS bundle
identifier and in store entries. Decisions 4 to 6 do not depend on the others.

## 1. Name and trademark

**Searched:** web search for "Searchify", "Searchify PDF" and "Searchify trademark"; the
domains below; PyPI; GitHub repository names.

**Not searched, because the registers could not be read automatically:** EUIPO eSearch,
TMview, the German DPMA register and the current status at the US office (TSDR). **A person
must still do these four searches.** They are free.

| Found | Details | Source |
| --- | --- | --- |
| US trademark SEARCHIFY, reg. 4289053 | Class 42, site-specific search engine services; owner Searchify LLC, Austin; registered 2013. One database says "registered and renewed" (2022), another shows the 2018 declaration as the last step. Whether it is alive today is **unknown** | [Trademarkia](https://www.trademarkia.com/searchify-85666665), [Justia](https://trademark.justia.com/856/66/searchify-85666665.html) (excerpts) |
| searchify.com | Active: "Hosted cloud search as a service", Searchify Inc. | [site](https://www.searchify.com/) |
| searchify.io | Active: being found on Google and in AI answers; claims SEARCHIFY™, Searchify Inc. | [site](https://searchify.io/) |
| searchify.app, searchify.de | Redirect to domain sale pages | direct request |
| searchifypdf.com | No registration found | [Verisign RDAP](https://rdap.verisign.com/com/v1/domain/searchifypdf.com) |
| PyPI `searchify` | Taken by another project; `searchify-pdf` is free | [PyPI](https://pypi.org/project/searchify/) |
| GitHub | 256 repositories with "searchify" in the name, one of them `PDF-Searchify` | [search](https://github.com/search?q=searchify+in%3Aname&type=repositories) |
| A product named "Searchify PDF" | None found | web search |

**Assessment, not legal advice:** the word is used by at least two active companies for
software that searches, one with a US registration at least in the past. "PDF" only describes
the product. The risk of a complaint is real, and a mark of one's own would be weak.

**Recommendation:** rename before the first signed release. Pick three candidates, check them
in the four registers, take the clearest one. If the name should stay, ask a trademark lawyer
first. A rename touches the repository, the asset names, the updater, the bundle identifier,
the settings file name and the container image, so it gets more expensive with every release.

## 2. Publisher identity

Certificates show a verified legal name. The licence headers already name Marcel Petrick as
the copyright holder, and no organisation exists.

| Option | Consequence |
| --- | --- |
| Natural person | Real name visible in certificates; no company needed |
| Foundation as signer (SignPath) | Windows shows "SignPath Foundation"; the owner stays the author |
| Own organisation | Opens Azure signing in the EU and an Apple organisation account; costs and duties of a company |

**Recommendation:** natural person, "Marcel Petrick", everywhere. The macOS bundle identifier
is set to `it.marcelpetrick.searchify-pdf`, from the domain of the project's contact address.
**Please confirm that you control that domain:** the identifier should not change after
people have installed the app.

## 3. Code signing

Current state: Windows files are unsigned. macOS files have only a local ("ad-hoc")
signature. Both systems warn at the first start. Certificates issued since 2026-03-01 are
valid for at most 460 days
([CA/Browser Forum ballot CSC-31](https://cabforum.org/2025/11/17/ballot-csc-31-maximum-validity-reduction), excerpt),
so every paid option comes back about once a year.

### 3a. Windows

| Option | Price | Conditions that matter here |
| --- | --- | --- |
| [SignPath Foundation](https://signpath.org/terms.html) | Free | OSI licence without commercial dual-licensing, no proprietary parts, maintained, already released. Certificate is issued to **SignPath Foundation**. Multi-factor login, a code-signing policy on the home page, manual approval of each release, a "verifiable reputation". No right to be accepted |
| [Certum Open Source, cloud](https://shop.certum.eu/open-source-code-signing.html) | 49 EUR (set with card and reader: 69 EUR) | For individuals who publish free software. The name is prefixed with "Open Source Developer". Validity is not stated on the page |
| [Azure Artifact Signing](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart) (was Trusted Signing) | 9.99 USD a month according to a [Microsoft page](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation); the price page showed no numbers | **Not available:** individuals must be in the United States or Canada; in the EU only organisations |
| [SSL.com IV](https://www.ssl.com/products/software-integrity/code-signing/iv/) (person) or [OV](https://www.ssl.com/products/software-integrity/code-signing/ov/) (organisation) | 129 USD a year, plus 379 USD for a hardware key or a cloud signing subscription (price not shown) | Identity document; OV needs a registered business |
| [Microsoft Store](https://learn.microsoft.com/en-us/windows/apps/publish/partner-center/open-a-developer-account) | No registration fee | Microsoft signs; no SmartScreen warning. Needs an MSIX package, which clashes with settings beside the program |

No certificate removes the SmartScreen warning at once. Reputation grows with downloads, and
since EV certificates [no longer bypass SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation),
their extra price is not worth it.

**Recommendation:** apply to SignPath Foundation. It costs nothing, and the build already
runs on GitHub from public source. Ask two things in the application: whether one person can
fill all roles, and whether a one-file program that contains third-party libraries
(Tesseract, Qt) is accepted. If they decline, take the Certum cloud certificate.

### 3b. macOS

| Option | Price | Conditions |
| --- | --- | --- |
| [Apple Developer Program](https://developer.apple.com/programs/) | 99 USD a year | Individuals may join. [No fee waiver](https://developer.apple.com/help/account/membership/fee-waivers/) for individuals. Needed for a Developer ID and notarization |
| Stay with the ad-hoc signature | Free | Users must allow the app in *Privacy & Security* |

**Recommendation:** wait until testers have confirmed the app on real Macs
([manual test script](manual-test-script.md), part E), then join.

The build is prepared: `scripts/package_macos_app.sh` signs and notarizes when these secrets
exist in the GitHub repository, and does nothing without them. It was only ever run without
them, so expect to adjust it at the first real use. Then also change the download notes in
`scripts/prepare_release.sh`, which say that the builds are not signed or notarized.

| Secret | Content |
| --- | --- |
| `MACOS_CERTIFICATE`, `MACOS_CERTIFICATE_PASSWORD` | Developer ID Application certificate as base64 `.p12`, and its password |
| `MACOS_SIGN_IDENTITY` | `Developer ID Application: NAME (TEAMID)` |
| `MACOS_NOTARY_KEY`, `MACOS_NOTARY_KEY_ID`, `MACOS_NOTARY_ISSUER` | App Store Connect API key as base64 `.p8`, its ID and issuer |

## 4. Update signing key

The self-update (#2, [ADR 0014](adr/0014-user-triggered-update-check.md)) needs a signature
that the app checks against a built-in public key. This is independent of the certificates
above: it proves that an update comes from this project, on all systems, and costs nothing.

| Where the private key lives | Consequence |
| --- | --- |
| GitHub secret in a protected environment that needs the owner's approval | Releases stay automatic. Whoever takes over the GitHub account can sign |
| Only offline with the owner | Strongest. The owner signs each release by hand |

**Recommendation:** the owner creates the key on their own computer and stores it as a secret
in a protected GitHub environment. Keep a backup offline. Create a **second key at the same
time**, keep it only offline, and build both public keys into the app: if the first is lost or
stolen, installed copies can still be moved to a new one. Never reuse this key elsewhere.

## 5. Supported Linux distributions

The executable is built on Ubuntu 22.04 and needs glibc 2.35 or newer on x86-64.
Versions and dates: [endoflife.date](https://endoflife.date/),
[Ubuntu](https://packages.ubuntu.com/search?keywords=libc6&searchon=names&exact=1) and
[Debian](https://packages.debian.org/search?keywords=libc6&searchon=names&exact=1) packages,
[Fedora packages](https://packages.fedoraproject.org/pkgs/glibc/glibc/),
[Repology](https://repology.org/project/glibc/versions).

| Distribution | glibc | Supported until | What is really tested |
| --- | --- | --- | --- |
| Ubuntu 22.04 LTS | 2.35 | 2027-06 | **Yes:** the executable, end to end, in containers |
| Ubuntu 24.04 LTS | 2.39 | 2029-05 | **Partly:** full test suite from source; the released executable starts |
| Manjaro | 2.44 | rolling | **Partly:** developer machine, not in CI |
| Ubuntu 26.04 LTS, 26.10 | 2.43, 2.44 | 2031-05, 2027-07 | No |
| Debian 12, 13 | 2.36, 2.41 | 2028-06, 2030-06 | No |
| Fedora 44, 45 | 2.43, 2.44 | 2027-06, 2027-12 | No |
| openSUSE Tumbleweed, Arch | 2.44 | rolling | No |
| RHEL 10 | 2.39 ([Red Hat tracker](https://issues.redhat.com/browse/RHEL-109536), excerpt) | 2035-05 | No |
| Linux Mint, openSUSE Leap 16 | not confirmed | — | No |
| Debian 11, AlmaLinux and Rocky 9 | 2.31, 2.34 | — | **Too old, does not start** (by version, not tried) |

**Recommendation:** say "Supported: Ubuntu 22.04 and 24.04 LTS. Expected to work, not tested:
other x86-64 distributions with glibc 2.35 or newer, such as Debian 12, Fedora 44 and Arch."
The README and the release notes currently name Debian and Fedora without that difference.
To move a distribution up, run the packaged tests in its container: `SEARCHIFY_E2E_IMAGE`
already selects the image. Ubuntu 22.04 reaches the end of standard support in 2027-06; plan
the next build baseline before that.

## 6. Intel Macs

[`VISION.md`](VISION.md) asks for an Intel build. Since then the ground has shifted:

- GitHub offers `macos-15-intel` and `macos-26-intel`; Intel is announced
  [until August 2027](https://github.com/actions/runner-images/issues/13045).
- Homebrew [no longer builds Intel packages](https://docs.brew.sh/Support-Tiers) and expects to
  end Intel support in or after September 2027.
- pikepdf [dropped Intel wheels](https://pikepdf.readthedocs.io/en/latest/releasenotes/version10.html)
  in 10.14.0 and no longer tests there. cryptography
  [removed Intel macOS support](https://cryptography.io/en/latest/changelog/) in 49.0.0.

The workflow therefore compiles Tesseract, qpdf, OpenSSL and these two Python packages itself.
That is slow and can break with any dependency update, so the job is optional: if it fails, the
release appears without Intel files.

**Recommendation:** keep it as an extra without a promise of support, and remove it when it
first needs real repair work, at the latest in August 2027.
