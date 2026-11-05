# Project: Bankai

Cloud's local test server for BLEACH Mirrors High. The Android Hub runs the server on your phone and manages vanilla and custom profiles.

## Current build: Hub 0.2.3

- Persistent story sessions, scenarios, battles, map progress and rewards. Recovered data covers 10 chapters, 30 maps, 490 nodes and 630 battle definitions.
- Summons, duplicate Souls, leveling, grade promotion, Arts rerolls, bonds, reconnaissance, shops, exchanges and My Room handlers.
- Separate vanilla/custom saves, renewable custom supplies, and unlocked customization.
- Updated mobile 1.0.4 master data. Gin Ichimaru and the new Shinji variant grant in all four rarities at maximum native Soul rank, once per save.
- Matching-attribute EXP bonuses, universal shard compatibility and renewable shard balances corrected.

93 server tests pass. Gameplay parity is incomplete. The private executable is based on the earlier client; full native 1.0.4 compatibility and new unit gameplay remain unverified. See docs/UPDATE-1.0.4.md.

## Phone setup

A complete tester installation requires Bankai-Hub.apk, Project-Bankai-Phone.apk and matching recovered assets. APKs alone are insufficient. Download both APKs from [GitHub Releases](https://github.com/CloudyCodez/Project-Bankai/releases/latest). This release does not include the full downloaded game cache or an automated asset installer. New tester installations still require matching recovered assets.

Install both APKs, open Hub, select a profile, press Start server, wait for Ready, then Launch game. Stop server shuts down the local service. Install updates over existing apps to preserve saves. The private game package is com.cloud.projectbankai; Hub is com.cloud.bankaihub.

## Source

server/ contains Python gameplay and protocol handlers. AndroidHub/ contains the Android service and profile manager. Official APKs, recovered assets, master catalogs, player saves, account captures and signing keys are excluded.

The source needs prepared local assets/recovered-master and research/master-table-catalog.json inputs. Tests run in the prepared owner workspace with:

    python -m unittest discover -s server -p 'test_*.py'

## Credits

Cloud leads Project: Bankai, its client integration, server restoration and tester distribution. REA, Borer, Cpp2IL and other analysis tools helped recover client contracts. BLEACH Mirrors High and original content belong to their respective owners. This is an independent testing project.