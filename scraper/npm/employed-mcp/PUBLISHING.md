# Publishing `employed-mcp` to npm via a GitHub Release

Publishing is triggered by creating a GitHub Release, not by pushing to `main` - a
release is a deliberate, versioned act, and this repo's own CI already auto-deploys the
web app on every push (see `docs/deployment/edge_node.md`); a second thing firing on
every push would make an unrelated scraper/UI commit accidentally publish a new npm
version. The workflow that does the actual `npm publish` is
`.github/workflows/npm-publish-employed-mcp.yml`.

## One-time setup

1. **Reserve the package name** (if this is the very first publish): someone with an npm
   account runs `npm publish --access public` once from
   `scraper/npm/employed-mcp/` locally, signed in as whichever npm user/org will own it.
   After that, every subsequent release goes through CI, not a local publish.
2. **Create an npm access token**: <https://www.npmjs.com/> → avatar → *Access Tokens* →
   *Generate New Token* → **Automation** type (works in CI without 2FA prompts, and can be
   scoped to publish-only).
3. **Add it as a GitHub secret**: repo → *Settings* → *Secrets and variables* → *Actions*
   → *New repository secret* → name it `NPM_TOKEN`, paste the token.

That's the whole one-time setup. From here on, publishing is:

## Every release after that

1. **Bump the version** in `scraper/npm/employed-mcp/package.json` (semver - the Python
   client and this wrapper share one version number here since the wrapper has no
   independent features of its own; bump on any change to either).
2. **Commit and push** that version bump to `main` as a normal commit (this does NOT
   publish anything by itself - only a GitHub Release does).
3. **Tag and create a GitHub Release** matching the new version, e.g.:
   ```bash
   git tag employed-mcp-v1.0.1
   git push origin employed-mcp-v1.0.1
   ```
   Then on GitHub: *Releases* → *Draft a new release* → pick the `employed-mcp-v1.0.1` tag →
   write release notes → *Publish release`. (The `employed-mcp-v` tag prefix, not a bare
   `v`, is what scopes this workflow to this one package - the monorepo has other
   things that might want their own release tags later without triggering this one.)
4. **CI takes it from there**: the release event fires
   `.github/workflows/npm-publish-employed-mcp.yml`, which checks out the repo, runs
   `npm run sync` (regenerates `py/` from the canonical `scraper/guaq_*.py`), and
   `npm publish` using `NPM_TOKEN`. Watch the Actions tab for it to go green.
5. **Verify**: `npx employed-mcp@latest --help` (or check
   <https://www.npmjs.com/package/employed-mcp>) shows the new version.

## If a publish fails

- **"You cannot publish over the previously published version"** - the version in
  `package.json` wasn't bumped before tagging. Bump it, delete the tag/release, redo
  step 3.
- **403 / auth error** - `NPM_TOKEN` is missing, expired, or was pasted as the wrong
  token type (needs *Automation*, not *Publish* restricted-to-2FA). Regenerate and
  reset the secret.
- **The Action didn't fire at all** - check the release's tag actually starts with
  `employed-mcp-v`; the workflow's `if:` condition on the tag name is what scopes it.
