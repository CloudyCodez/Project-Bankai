# Project: Bankai

Cloud's local test server for BLEACH Mirrors High. The Android Hub runs the server on your phone and manages vanilla and custom profiles.

## Current build: Hub 0.2.4

- Persistent story sessions, scenarios, battles, map progress and rewards. Recovered data covers 10 chapters, 30 maps, 490 nodes and 630 battle definitions.
- Summons, duplicate Souls, leveling, grade promotion, Arts rerolls, bonds, reconnaissance, shops, exchanges and My Room handlers.
- Separate vanilla/custom saves, renewable custom supplies, and unlocked customization.
- Updated mobile 1.0.4 master data. Gin Ichimaru and the new Shinji variant grant in all four rarities at maximum native Soul rank, once per save.
- Matching-attribute EXP bonuses, universal shard compatibility and renewable shard balances corrected.

93 server tests pass. Gameplay parity is incomplete. The private executable is based on the earlier client; full native 1.0.4 compatibility and new unit gameplay remain unverified. See docs/UPDATE-1.0.4.md.

## Phone setup

Download and install **Bankai-Hub.apk** from the latest GitHub release. On first launch Hub downloads the matching client and opens Android's installation approval. If prompted, allow Bankai Hub to install apps, then approve the client installation.

Hub then downloads, verifies and installs all 15 game asset parts automatically. Setup displays the current part and percentage. Interrupted downloads resume; successfully installed parts are retained. Once setup completes the local server starts and Launch game becomes available. The download is approximately 2.9 GB including the client; allow at least 4 GB of free phone storage for setup and extraction.

No ADB connection or manual Android/data copying is required. Android's client-install confirmation is mandatory. Keep Hub open during setup; after cancellation or failure, press Start server to retry and resume. Close the game before running setup repairs. Existing profiles remain separate from the downloaded assets.

## Source

server/ contains Python gameplay and protocol handlers. AndroidHub/ contains the Android service and profile manager. Official APKs, recovered assets, master catalogs, player saves, account captures and signing keys are excluded.

The source needs prepared local assets/recovered-master and research/master-table-catalog.json inputs. Tests run in the prepared owner workspace with:

    python -m unittest discover -s server -p 'test_*.py'

## Credits

Cloud leads Project: Bankai, its client integration, server restoration and tester distribution. REA, Borer, Cpp2IL and other analysis tools helped recover client contracts. BLEACH Mirrors High and original content belong to their respective owners. This is an independent testing project.