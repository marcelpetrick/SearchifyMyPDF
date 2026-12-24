# Signing key for the self-update

For the project owner. The app installs an update by itself only if `SHA256SUMS` of that
release is signed with a key whose public half is built into the installed version
([ADR 0019](adr/0019-self-update.md)). Without a key everything works as before: releases are
published unsigned and *Check for updates* opens the download page.

## Create the key (once)

On a trusted computer, outside the repository, with OpenSSL 3:

```bash
umask 077
openssl genpkey -algorithm ED25519 -out update-signing.pem
openssl pkey -in update-signing.pem -pubout -outform DER | tail -c 32 | base64   # public key
```

1. Keep `update-signing.pem` in a password manager or on an encrypted offline medium, with a
   second copy elsewhere. If it is lost, users must install the next version by hand.
2. Put the public key (44 characters ending in `=`) into
   `src/searchify_pdf/updater/keys.py`:
   `TRUSTED_KEYS: tuple[str, ...] = ("<public key>",)`.
3. Store the private key as repository secret:
   `gh secret set UPDATE_SIGNING_KEY < update-signing.pem`.
4. Release a plain version tag. The workflow writes `SHA256SUMS.sig` and stops if the
   secret does not match a built-in public key. Pre-releases and drafts from a branch are
   never signed.
5. The self-update works **from** that version on, so for the first time to the release
   after it. Try it on each platform before announcing it.

Never commit the private key, paste it into an issue or pass it as a command argument.

### Protect it

Everyone who may push a version tag or change `release.yml` can have something signed.
Restrict `v*` tags with a ruleset, require two-factor authentication, and consider moving
the secret to a GitHub *environment* with a required reviewer.

**Stricter alternative without a secret:** leave the secret unset and sign on your own
computer, after checking the published release:

```bash
gh release download v1.2.3 --dir release
(cd release && sha256sum -c SHA256SUMS)
UPDATE_SIGNING_KEY="$(cat update-signing.pem)" scripts/sign_release.sh release v1.2.3
gh release upload v1.2.3 release/SHA256SUMS.sig
```

A compromised GitHub account can then not sign anything. Until the upload, a self-update
fails harmlessly with a download error.

## Check a release

`scripts/verify_update_signature.sh RELEASE_DIR` uses the same built-in keys as the app.

## Rotate the key (planned)

1. Create a new key and add its public half **after** the old one in `TRUSTED_KEYS`.
2. Release that version, still signed with the **old** key, so installed versions accept it.
3. Replace the secret with the new private key. Later releases are signed with it.
4. Remove the old public key in a later version and destroy the old private key.

Whoever skips the version from step 2 gets "signature is not valid" and can use the
download page.

## Revoke the key (stolen or possibly exposed)

Installed versions keep trusting the old key until they are replaced; nothing can revoke it
remotely. An attacker also needs to change a release on GitHub, so act on both:

1. Delete the secret (`gh secret delete UPDATE_SIGNING_KEY`), and check tags, releases,
   workflow runs and account access. Remove releases you did not make.
2. Create a new key and **replace** the old public key in `TRUSTED_KEYS`.
3. Publish a version signed with the **new** key. Existing installations reject it and show
   the download page, which is intended.
4. Publish a security advisory asking everyone to install that version by hand.
