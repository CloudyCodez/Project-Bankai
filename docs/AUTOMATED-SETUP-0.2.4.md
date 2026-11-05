# Automated setup validation — 0.2.4

Hub first launch prepares client installation, then downloads 15 pinned ZIP parts into its private cache. It passes verified parts to the separately installed game through a bounded ContentProvider. The game rechecks SHA-256, restricts extraction paths and expanded sizes, and records receipts inside its own storage. The Hub queries those receipts before skipping a part. Completed downloads are removed after installation; partial HTTP downloads remain resumable.

Validation performed on the connected SM_A376U: upgraded APKs installed; untrusted shell provider calls were denied; an authorized Hub test wrote an archive, rejected an incorrect hash, extracted a fixed test file and read its persisted receipt. The temporary test receiver was removed and the final Hub rebuilt. Final APK verification confirms the receiver is absent and the embedded client hash matches the built client.

All 15 local archives passed SHA-256, ZIP CRC, allowed-path, no-duplicate-path and expanded-size checks: 3,074 files, 2,525,237,781 expanded bytes. No account records or il2cpp metadata cache were included.

A clean-device download-to-gameplay run, Android unknown-source installation UI, interrupted network transfer on mobile, and new-unit gameplay remain unverified. Android installation approval is mandatory. Setup should stay in the foreground; failed/interrupted setup resumes through Start server. The private native executable is still based on the older supported game client.