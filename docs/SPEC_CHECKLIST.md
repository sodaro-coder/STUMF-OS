# STUMF OS: every line of the spec

Written by `spec/build.py` from `spec/items.txt` and `spec/status.json`. Don't edit this file.

223 lines: open 223, partly 0, done 0, blocked 0, needs the beelink 0.

## Automatic STUMF V3 synchronization and updates

| | Line | State | Proof or reason |
|---|---|---|---|
| A0.1 | STUMF OS stays synchronized automatically with the latest stable STUMF V3 in sodaro-coder/STUMF.v2 (core architectural requirement) | Open |  |
| A1.1 | Monitor the authoritative STUMF V3 release and deployment source | Open |  |
| A1.2 | Detect new stable releases and relevant production updates | Open |  |
| A1.3 | Automatically download and deploy compatible updates | Open |  |
| A1.4 | Update the frontend, backend, agents, memory systems, voice systems, APIs, integrations and other STUMF components as appropriate | Open |  |
| A1.5 | Preserve user data, configuration, credentials, memory and existing settings | Open |  |
| A1.6 | No operating-system reinstallation for ordinary STUMF updates | Open |  |
| A2.0 | A dedicated STUMF Update Manager | Open |  |
| A2.1 | Detect new commits, releases and production changes | Open |  |
| A2.2 | Distinguish stable releases from experimental development changes | Open |  |
| A2.3 | Validate compatibility with the installed OS version | Open |  |
| A2.4 | Run automated tests before deployment | Open |  |
| A2.5 | Back up relevant application state before updates | Open |  |
| A2.6 | Deploy updates safely | Open |  |
| A2.7 | Verify successful startup and health checks | Open |  |
| A2.8 | Automatically roll back failed deployments | Open |  |
| A2.9 | Maintain an update history and logs | Open |  |
| A2.10 | Notify the user about significant changes | Open |  |
| A3.1 | STUMF V3 updates are independent of Fedora OS updates | Open |  |
| A3.2 | Application updates do not unnecessarily trigger a complete OS rebuild | Open |  |
| A3.3 | Fedora system updates are independently managed, tested and recoverable | Open |  |
| A3.4 | A STUMF update that needs a new system dependency, driver, permission or OS component goes through a separate controlled OS update | Open |  |
| A4.1 | When V3 changes its architecture, APIs, frontend, backend or integrations, STUMF OS identifies whether its integration layer needs updating | Open |  |
| A4.2 | The OS integration layer never becomes permanently outdated as V3 evolves | Open |  |
| A4.3 | Version compatibility checks and migration procedures | Open |  |
| A5.1 | Never automatically deploy arbitrary unreviewed code because a GitHub commit appeared | Open |  |
| A5.2 | Authenticated update sources and verified artifacts | Open |  |
| A5.3 | Stable release channels by default | Open |  |
| A5.4 | An optional experimental channel | Open |  |
| A5.5 | Protect secrets and user data | Open |  |
| A5.6 | Preserve a known-good recovery version | Open |  |
| A5.7 | Never perform destructive migrations without appropriate safeguards | Open |  |
| A5.8 | A failed update never leaves the computer unbootable or STUMF inaccessible | Open |  |
| A6.0 | A native STUMF Update Center | Open |  |
| A6.1 | Update Center shows the installed STUMF V3 version | Open |  |
| A6.2 | Update Center shows the latest available stable version | Open |  |
| A6.3 | Update Center shows the current Fedora OS version | Open |  |
| A6.4 | Update Center shows the update status | Open |  |
| A6.5 | Update Center shows the last successful synchronization | Open |  |
| A6.6 | Update Center shows the update history | Open |  |
| A6.7 | Update Center shows pending updates | Open |  |
| A6.8 | Update Center has automatic update settings | Open |  |
| A6.9 | Update Center has rollback and recovery options | Open |  |
| A7.1 | A self-maintaining STUMF OS that evolves alongside V3 without manual reinstallations | Open |  |

## The photo

| | Line | State | Proof or reason |
|---|---|---|---|
| P1.1 | Photo: two independent update pipelines | Open |  |
| P1.2 | Photo: STUMF V3 "Frequent updates": GitHub → Validation → Deployment → Health checks → Rollback | Open |  |
| P1.3 | Photo: Fedora OS "Controlled updates": Fedora repositories → Image build → Validation → Deployment → Rollback | Open |  |
| P1.4 | Photo: the two pipelines share compatibility checks but don't unnecessarily rebuild or replace each other | Open |  |

## Master Prompt 2

| | Line | State | Proof or reason |
|---|---|---|---|
| B0.1 | Hardware target: Beelink U59, Intel Celeron N5095, 16 GB RAM, integrated graphics, 500 GB SSD | Open |  |
| B0.2 | Base OS: Fedora Linux | Open |  |
| B0.3 | Use GitHub, development tools, automation and execution environments proactively | Open |  |
| B1.0 | A persistent development and testing pipeline | Open |  |
| B1.1 | Inspect the repository and understand its architecture | Open |  |
| B1.2 | Identify incomplete implementations, bugs, regressions and missing functionality | Open |  |
| B1.3 | Create development branches for changes | Open |  |
| B1.4 | Implement fixes and improvements | Open |  |
| B1.5 | Run relevant tests after every meaningful change | Open |  |
| B1.6 | Analyze failures and diagnose their underlying causes | Open |  |
| B1.7 | Repair failures and rerun affected tests | Open |  |
| B1.8 | Review your own code before considering work complete | Open |  |
| B1.9 | Create documented commits and pull requests | Open |  |
| B1.10 | Maintain a clear record of completed and outstanding work | Open |  |
| B1.11 | Fix problems whenever possible instead of merely reporting them | Open |  |
| B2.0 | The largest practical automated test suite | Open |  |
| B2.1 | Application tests: frontend components | Open |  |
| B2.2 | Application tests: backend API | Open |  |
| B2.3 | Application tests: database integration | Open |  |
| B2.4 | Application tests: authentication and authorization | Open |  |
| B2.5 | Application tests: memory persistence and retrieval | Open |  |
| B2.6 | Application tests: agent execution | Open |  |
| B2.7 | Application tests: voice subsystem | Open |  |
| B2.8 | Application tests: browser integration | Open |  |
| B2.9 | Application tests: file operations | Open |  |
| B2.10 | Application tests: existing feature regressions | Open |  |
| B2.11 | OS tests: Fedora image build verification | Open |  |
| B2.12 | OS tests: boot and startup | Open |  |
| B2.13 | OS tests: service availability | Open |  |
| B2.14 | OS tests: browser startup | Open |  |
| B2.15 | OS tests: network connectivity | Open |  |
| B2.16 | OS tests: Tailscale integration | Open |  |
| B2.17 | OS tests: system permissions | Open |  |
| B2.18 | OS tests: update and rollback | Open |  |
| B2.19 | OS tests: filesystem and recovery | Open |  |
| B2.20 | Integration tests: STUMF V3 communicating with STUMF OS | Open |  |
| B2.21 | Integration tests: native services communicating with V3 | Open |  |
| B2.22 | Integration tests: application updates without OS replacement | Open |  |
| B2.23 | Integration tests: OS updates without losing STUMF data | Open |  |
| B2.24 | Integration tests: interrupted tasks recover appropriately after reboot | Open |  |
| B2.25 | Integration tests: failure isolation between individual services | Open |  |
| B3.0 | A virtual testing laboratory (QEMU/KVM, Fedora VMs, containers, GitHub Actions, Playwright, pytest, systemd service testing, performance monitoring tools) | Open |  |
| B3.1 | A virtual STUMF OS test machine | Open |  |
| B3.2 | It tests installation images, updates, boot sequences, browser functionality, recovery mechanisms and system integrations before the physical Beelink | Open |  |
| B3.3 | Virtual testing is never presented as proof of physical hardware compatibility; a separate hardware validation checklist | Open |  |
| B4.1 | CI: test on every relevant pull request | Open |  |
| B4.2 | CI: test on changes to STUMF V3 | Open |  |
| B4.3 | CI: build the STUMF OS image when OS-related files change | Open |  |
| B4.4 | CI: validate compatibility between V3 and the OS integration layer | Open |  |
| B4.5 | CI: scheduled regression tests | Open |  |
| B4.6 | CI: dependency and security checks | Open |  |
| B4.7 | CI: generate build artifacts | Open |  |
| B4.8 | CI: automated test reports | Open |  |
| B4.9 | CI: detect failed builds and notify the development workflow | Open |  |
| B4.10 | CI: intelligent test selection, no expensive tests on every tiny change | Open |  |
| B5.0 | A persistent engineering backlog and continuous improvement engine | Open |  |
| B5.1 | Evaluate performance bottlenecks | Open |  |
| B5.2 | Evaluate memory consumption | Open |  |
| B5.3 | Evaluate CPU utilization | Open |  |
| B5.4 | Evaluate boot time | Open |  |
| B5.5 | Evaluate service reliability | Open |  |
| B5.6 | Evaluate browser performance | Open |  |
| B5.7 | Evaluate security vulnerabilities | Open |  |
| B5.8 | Evaluate dependency problems | Open |  |
| B5.9 | Evaluate technical debt | Open |  |
| B5.10 | Evaluate user experience issues | Open |  |
| B5.11 | Evaluate missing integrations | Open |  |
| B5.12 | Evaluate opportunities to simplify architecture | Open |  |
| B5.13 | Rank improvements by impact, severity, risk and implementation effort | Open |  |
| B5.14 | Implement safe, high-value improvements automatically | Open |  |
| B5.15 | No rewrites of working components without a measurable technical reason | Open |  |
| B6.0 | Optimize for the Intel N5095 and 16 GB RAM | Open |  |
| B6.1 | Benchmark: cold boot time | Open |  |
| B6.2 | Benchmark: idle RAM consumption | Open |  |
| B6.3 | Benchmark: idle CPU utilization | Open |  |
| B6.4 | Benchmark: STUMF startup time | Open |  |
| B6.5 | Benchmark: Chrome startup time | Open |  |
| B6.6 | Benchmark: browser responsiveness | Open |  |
| B6.7 | Benchmark: background agent overhead | Open |  |
| B6.8 | Benchmark: voice processing overhead | Open |  |
| B6.9 | Benchmark: network performance | Open |  |
| B6.10 | Benchmark: CPU temperature and thermal throttling | Open |  |
| B6.11 | Realistic performance targets after baseline measurements | Open |  |
| B6.12 | Avoid unnecessary background processes, heavyweight dependencies, excessive polling and resource-intensive local AI models | Open |  |
| B6.13 | No essential functionality sacrificed for arbitrary benchmark improvements | Open |  |
| B7.1 | On a V3 change: detect it | Open |  |
| B7.2 | On a V3 change: identify affected interfaces and dependencies | Open |  |
| B7.3 | On a V3 change: run relevant integration tests | Open |  |
| B7.4 | On a V3 change: identify breaking changes | Open |  |
| B7.5 | On a V3 change: update the OS integration layer when necessary | Open |  |
| B7.6 | On a V3 change: rebuild affected components | Open |  |
| B7.7 | On a V3 change: verify the new version in the virtual test environment | Open |  |
| B7.8 | On a V3 change: publish a test report | Open |  |
| B7.9 | On a V3 change: deploy only after required checks pass | Open |  |
| B7.10 | Maintain compatibility with the latest stable V3 release; never blindly deploy every development commit | Open |  |
| B8.1 | If a service crashes, investigate and restart it when safe | Open |  |
| B8.2 | If an update fails, roll back | Open |  |
| B8.3 | If an API becomes unavailable, use appropriate retry and fallback mechanisms | Open |  |
| B8.4 | If a browser integration breaks, isolate the failure | Open |  |
| B8.5 | If a scheduled test fails, preserve logs and investigate | Open |  |
| B8.6 | If storage approaches capacity, identify safe cleanup opportunities | Open |  |
| B8.7 | If an agent gets stuck, detect the stalled task and recover without creating duplicate work | Open |  |
| B8.8 | Never repeatedly restart a permanently failing process without diagnosing it | Open |  |
| B9.0 | A native STUMF Engineering Center | Open |  |
| B9.1 | Engineering Center: current OS build | Open |  |
| B9.2 | Engineering Center: current STUMF V3 version | Open |  |
| B9.3 | Engineering Center: latest successful test run | Open |  |
| B9.4 | Engineering Center: overall test pass/failure status | Open |  |
| B9.5 | Engineering Center: build history | Open |  |
| B9.6 | Engineering Center: open bugs | Open |  |
| B9.7 | Engineering Center: active development tasks | Open |  |
| B9.8 | Engineering Center: failed services | Open |  |
| B9.9 | Engineering Center: CPU and RAM usage | Open |  |
| B9.10 | Engineering Center: temperature | Open |  |
| B9.11 | Engineering Center: pending updates | Open |  |
| B9.12 | Engineering Center: security audit status | Open |  |
| B9.13 | Engineering Center: recovery status | Open |  |
| B9.14 | Engineering Center: recent automated changes | Open |  |
| B9.15 | Engineering Center: detailed logs and explanations for failures | Open |  |
| B10.1 | Continuous: run CI on relevant code changes | Open |  |
| B10.2 | Daily: review test results, failures, dependencies and security alerts | Open |  |
| B10.3 | Weekly: broader regression and performance analysis | Open |  |
| B10.4 | On every stable STUMF V3 release: compatibility testing | Open |  |
| B10.5 | On every OS release: validate image builds, upgrades and rollback | Open |  |
| B10.6 | After significant changes: the appropriate expanded test suite | Open |  |
| B10.7 | Automations are configured, not merely described, where permissions and integrations permit | Open |  |
| B10.8 | No duplicate scheduled tasks and no unnecessary repeated builds | Open |  |
| B11.1 | Never erase the existing Fedora installation | Open |  |
| B11.2 | Never format or repartition the physical Beelink SSD without explicit approval | Open |  |
| B11.3 | Never overwrite existing STUMF user data | Open |  |
| B11.4 | Never expose credentials or secrets in GitHub | Open |  |
| B11.5 | Never deploy untested changes to the primary environment | Open |  |
| B11.6 | Never disable security protections simply to make a test pass | Open |  |
| B11.7 | Never report a test as passing unless it actually ran and passed | Open |  |
| B11.8 | Never claim physical hardware validation based solely on a virtual machine | Open |  |
| B11.9 | Preserve known-good builds and recovery paths | Open |  |
| B11.10 | Require approval for destructive operations and production migrations | Open |  |
| B11.11 | Separate development, testing and stable release environments | Open |  |
| B12.1 | Deliverable: fully documented STUMF OS development architecture | Open |  |
| B12.2 | Deliverable: automated testing framework | Open |  |
| B12.3 | Deliverable: GitHub Actions workflows | Open |  |
| B12.4 | Deliverable: virtual testing environment | Open |  |
| B12.5 | Deliverable: hardware validation suite | Open |  |
| B12.6 | Deliverable: automated compatibility checks for STUMF V3 | Open |  |
| B12.7 | Deliverable: autonomous engineering backlog | Open |  |
| B12.8 | Deliverable: performance benchmarking system | Open |  |
| B12.9 | Deliverable: native engineering dashboard | Open |  |
| B12.10 | Deliverable: documented recovery and rollback system | Open |  |
| B12.11 | Deliverable: release process | Open |  |
| B12.12 | Deliverable: installation-ready Fedora-based STUMF OS image | Open |  |
| B13.1 | Done means: successful image generation | Open |  |
| B13.2 | Done means: successful virtual installation and boot | Open |  |
| B13.3 | Done means: verified STUMF V3 integration | Open |  |
| B13.4 | Done means: verified browser functionality | Open |  |
| B13.5 | Done means: verified background services | Open |  |
| B13.6 | Done means: passing critical automated tests | Open |  |
| B13.7 | Done means: successful update and rollback testing | Open |  |
| B13.8 | Done means: documented physical hardware testing | Open |  |
| B13.9 | Done means: no unresolved critical security vulnerabilities | Open |  |
| B13.10 | Done means: complete installation and recovery instructions | Open |  |
| B13.11 | Incomplete physical tests are reported honestly | Open |  |
| B13.12 | Exact blockers documented when a requirement can't be completed, everything else continued | Open |  |
| B14.1 | A persistent engineering organization: a prioritized backlog and measurable progress in every session | Open |  |
| B14.2 | Never fabricate progress, never conceal failures, never sacrifice stability for the appearance of progress | Open |  |

## His answers

| | Line | State | Proof or reason |
|---|---|---|---|
| Q2.1 | Goes on the drive he has, beside his other Fedora versions, picked at startup | Open |  |
| Q2.2 | Super light | Open |  |
| Q3.1 | STUMF is the desktop | Open |  |
| Q3.2 | Apps are built into the Holosphere and picked there, not pinned to a static desktop | Open |  |
| Q3.3 | STUMF is interactive on the desktop | Open |  |
| Q4.1 | STUMF does everything on the PC without asking, except money and passwords (destructive operations keep an approval, B11.10) | Open |  |
| Q5.1 | A separate public repository for the OS parts while testing, made private when finished | Open |  |

## Around the prompts

| | Line | State | Proof or reason |
|---|---|---|---|
| X1.1 | A Linux distro with STUMF built in in every possible way, as the PC's AI assistant | Open |  |
| X1.2 | No feature lost, many gained | Open |  |
| X1.3 | Only Opus 5.6 for all of it | Open |  |
| X1.4 | handoff.md is updated at every push so work resumes from it at once after a limit | Open |  |
