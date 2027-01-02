# Code signing policy

Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org).

*Status: applying to the SignPath Foundation open-source program. Until the project is accepted, Windows releases are not yet signed.*

## What gets signed

The Windows folder release, `RotationTracker-windows.zip`, specifically the `RotationTracker.exe` inside it. It is built by GitHub Actions ([`.github/workflows/release.yml`](.github/workflows/release.yml)) from the code in this repository, on GitHub's own build machines, every time `APP_VERSION` in `rotation_tracker.py` changes on `main`. Nothing is built or signed on anyone's personal computer.

Third-party components inside the folder (Python, Tcl/Tk, pywebview, pythonnet and other open-source libraries) keep their own publishers' signatures or are left unsigned; only Rotation Tracker's own program is signed with this project's certificate.

## Team roles

| Role | Member |
| --- | --- |
| Committers and reviewers | [Xion0014](https://github.com/Xion0014) |
| Approvers | [Xion0014](https://github.com/Xion0014) |

Every signing request is approved by an approver. All members use multi-factor authentication on GitHub and SignPath.

## Privacy policy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. In detail:

- **Update checks:** when the app starts it asks GitHub (`api.github.com`) whether a newer version exists, and downloads it from GitHub if you choose to update. You can turn the check off in **Settings → Updates**. The request contains nothing about you or your rotations.
- **Tools tab:** when you open a tool, the app loads that page from LufelNet (`lufel.net`) or Koduck's Rotation Maker (`p5x-rotations.com`), like a web browser would. That site's own privacy policy applies to its page.
- Rotations, settings and saved files stay on your computer.

## Setting it up (for maintainers)

1. Apply at <https://signpath.org/apply>. The project is open source under the MIT license (see [LICENSE](LICENSE)) and releases are built by GitHub Actions.
2. Once accepted, create the project in SignPath with the slug `RotationTracker`, a signing policy `release-signing`, and an artifact configuration `windows-folder` using [`.signpath/artifact-configuration.xml`](.signpath/artifact-configuration.xml).
3. In this repository's GitHub settings, add the secret `SIGNPATH_API_TOKEN` and the variable `SIGNPATH_ORGANIZATION_ID`. The release build signs the Windows folder release automatically from then on.
