# Releasing Qlick

The Marketplace installs a release, so every version users get is a GitHub release.

## Once, when the repository is created

1. Make the repository **public**, with a description, issues enabled and topics (for example `home-assistant`, `hacs`, `home-assistant-integration`).
2. Replace `OWNER` with your GitHub username in `custom_components/qlick/manifest.json` (`codeowners` keeps its `@`). Check nothing is left: `grep -rn OWNER .`
3. Add a `LICENSE` file. A repository with no licence gives others no right to reuse the code, and the default catalog only accepts a licence GitHub recognises and the OSI approves.
4. Push, and wait for the four checks in `.github/workflows/validate.yml` (HACS, Hassfest, Tests, Panel) to pass.

## Each version

1. Change the version in `custom_components/qlick/manifest.json`. It is the only place the version is written; Qlick asks Home Assistant for it when it starts, and a test fails if a version number is written into the code.
2. Commit and push. Wait for all the checks (HACS, Hassfest, Tests and Panel) to pass.
3. Create a **GitHub release** (a tag alone is not enough), not marked as a pre-release, with the tag equal to the version, for example `0.2.8`. `hacs.json` must exist at the tagged commit.
4. In Home Assistant, update from the Marketplace, restart, and reload the browser tab.

## Notes

- Only one integration per repository, under `custom_components/qlick/`.
- The Marketplace offers stable releases only by default.
- The tag-equals-version rule is a common convention, not something the HACS documentation states.
